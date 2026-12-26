from __future__ import annotations

from time import monotonic, sleep
from threading import Event

import numpy as np
import pytest
from PIL import Image
from PySide6.QtCore import QRunnable, Qt
from PySide6.QtWidgets import QApplication

from app.core.editor_state import EditorState
from app.core.image_processor import render_image, sample_neutral
from app.core.history import HistoryManager
from app.core.looks import look_previews, mix_adjustments
from app.ui.main_window import MainWindow
from app.ui.render_worker import PreviewRenderWorker, interaction_edge
from app.utils.config import RuntimeSettings
from app.utils.io_utils import make_preview


def opened(qtbot, tmp_path, width=400):
    path = tmp_path / "photo.png"
    src = np.empty((width // 2, width, 3), np.uint8)
    src[:] = (134, 122, 114)
    src[:, :width//4] = (240, 255, 220)
    src[:, -width//4:] = 0
    Image.fromarray(src).save(path)
    window = MainWindow()
    qtbot.addWidget(window)
    window.open_image(str(path))
    return window


def settle(condition, seconds=15):
    # Yield the GIL between Qt event passes so the Python render workers
    # also make progress on headless Windows test hosts.
    deadline = monotonic() + seconds
    while not condition():
        assert monotonic() < deadline, "worker timeout"
        QApplication.processEvents()
        sleep(.006)


@pytest.mark.parametrize("version", ["classic", "photo"])
def test_white_balance_picker_uses_the_actual_process_and_robust_patch(version):
    image = np.full((120, 180, 3), (139, 130, 116), np.uint8)
    image[60, 90] = (0, 255, 0)
    state = EditorState(process_version=version)
    temp, tint = sample_neutral(image, state, .5, .5)
    assert temp < -10
    state.basic.temperature, state.basic.tint = temp, tint
    assert np.ptp(render_image(image, state)[40, 20]) <= 1
    assert sample_neutral(image, state, .5, .5) == (temp, tint)


@pytest.mark.parametrize("rgb", [(7, 7, 7), (242, 245, 247), (151, 45, 86)])
def test_invalid_sample_rejected(rgb):
    with pytest.raises(ValueError):
        sample_neutral(np.full((20, 30, 3), rgb, np.uint8), EditorState(), .5, .5)


def test_picker_is_one_undo_and_failed_pick_can_be_cancelled(qtbot, tmp_path):
    w = opened(qtbot, tmp_path)
    w.show()
    w.split_action.setChecked(True)
    w.histogram.balance.click()
    assert not w.split_action.isChecked() and w.image_view._picker
    w._sample_gray(.93, .5)
    assert w.state.is_pristine() and w.image_view._picker
    qtbot.keyClick(w.image_view, Qt.Key.Key_Escape)
    assert not w.image_view._picker
    w.histogram.balance.click()
    qtbot.mouseClick(w.image_view.viewport(), Qt.MouseButton.LeftButton,
                     pos=w.image_view.mapFromScene(200, 100))
    assert not w.balance_action.isChecked() and w.state.basic.temperature < 0
    assert len(w.history.entries) == 2
    w.undo()
    assert w.state.is_pristine()


def test_guide_layer_is_not_baked_into_comparison_mask_or_source(qtbot, tmp_path):
    w = opened(qtbot, tmp_path)
    original = w.preview_source.copy()
    w.histogram.clipping.click()
    item = w.image_view._clipping_item
    guide = item.pixmap().toImage()
    assert guide.pixelColor(10, 5).red() > 225
    assert guide.pixelColor(202, 5).alpha() == 0
    assert guide.pixelColor(360, 5).blue() > 225
    w._show_before()
    assert item.pixmap().isNull()
    w._show_after()
    assert not item.pixmap().isNull()
    w._create_mask("linear_gradient")
    w.mask_panel.preview_button.setChecked(True)
    assert not item.isVisible()
    w.mask_panel.preview_button.setChecked(False)
    assert item.isVisible()
    np.testing.assert_array_equal(w.preview_source, original)
    np.testing.assert_array_equal(w.current_preview, original)


def test_fractional_edit_can_be_seen_and_reset_even_at_zero_tick(qtbot, tmp_path):
    w = opened(qtbot, tmp_path)
    target = w.state.snapshot()
    target.basic.contrast = 1
    w._apply_look("portrait", w.state.snapshot(), target)
    w.strength.slider.setValue(30)
    control = w.adjustments.controls["contrast"]
    assert control.slider.value() == 0 and control.value_label.value() == .3
    assert control.is_modified() and control.reset_button.isEnabled()
    control.reset_button.click()
    assert w.state.basic.contrast == 0 and not control.is_modified()


def test_switching_looks_uses_same_anchor_and_drag_is_a_single_history_step(qtbot, tmp_path):
    w = opened(qtbot, tmp_path)
    settle(lambda: bool(w.look_panel._options))
    base = w.state.snapshot()
    w.look_panel.buttons["documentary"].click()
    target = w.state.snapshot()
    assert target != base
    slider = w.strength.slider
    slider.sliderPressed.emit()
    for amount in (111, 34, 0, 147, 65):
        slider.setValue(amount)
    assert w.state == mix_adjustments(base, target, 65)
    assert len(w.history.entries) == 2
    slider.sliderReleased.emit()
    assert len(w.history.entries) == 3
    w.look_panel.buttons["portrait"].click()
    expected = look_previews(make_preview(w.preview_source, 384), base)["portrait"][0]
    assert w.state == expected
    w.undo()
    assert w.state == mix_adjustments(base, target, 65)
    w.undo()
    assert w.state == target
    w.redo()
    assert w.state == mix_adjustments(base, target, 65)


def test_new_photo_and_preview_mode_discard_stale_thumbnails(qtbot, tmp_path):
    w = opened(qtbot, tmp_path, width=900)
    w.runtime_settings = RuntimeSettings(preview_quality="low", preview_size=650)
    w._rebuild_visible_preview_source()
    assert w.look_panel._source is w.preview_source and w.preview_source.shape[1] == 650
    other = tmp_path / "new.png"
    Image.new("RGB", (70, 60), (131, 102, 64)).save(other)
    w.open_image(str(other))
    settle(lambda: bool(w.look_panel._options))
    assert not w.strength.isVisible() and not any(b.isEnabled() for b in w.look_panel.buttons.values())
    assert all(p.shape == (60, 70, 3) for _, p in w.look_panel._options.values())


def test_process_change_round_trips_with_undo_redo_and_reset(qtbot, tmp_path):
    w = opened(qtbot, tmp_path)
    w._set_process("classic")
    w._set_basic_adjustment("contrast", 30)
    w._flush_history()
    classic = w.state.snapshot()
    w.classic_button.click()
    assert not w.state.classic and w.state.basic == classic.basic
    w.undo()
    assert w.state == classic
    saved = w.session_store.load(w.loaded_image.path)
    history = HistoryManager()
    restored = w.session_store.restore(saved, history)
    assert restored == classic and saved["version"] == 3
    upgraded = history.redo()
    assert not upgraded.classic and upgraded.basic == classic.basic
    w.reset_edits()
    assert w.state.is_pristine() and w.state.classic
    w.undo()
    assert w.state == classic


def test_proxies_never_replace_the_settled_preview(qtbot, tmp_path):
    w = opened(qtbot, tmp_path, width=960)
    w._set_basic_adjustment("contrast", 22)
    w._set_basic_adjustment("texture", 15)
    w._set_basic_adjustment("temperature", 8)
    w._set_basic_adjustment("vibrance", 9)
    assert interaction_edge(w.state, 1280) < 600
    frames = []
    old = w.image_view.set_image

    def record(image, size=None):
        frames.append(image.shape)
        old(image, size)

    w.image_view.set_image = record
    settle(lambda: not w._render_in_flight and not w._render_timer.isActive())
    assert frames[0][1] < frames[-1][1] == 960
    np.testing.assert_array_equal(w.current_preview, render_image(w.preview_source, w.state))


def test_cancelled_fine_pass_only_signals_completion_and_never_publishes_pixels():
    w = PreviewRenderWorker(np.full((45, 54, 3), 50, np.uint8), EditorState(), 22)
    completed = []
    w.signals.finished.connect(lambda data, generation: completed.append((data, generation)))
    w.obsolete.set()
    w.run()
    assert completed == [(None, 22)]


@pytest.mark.parametrize("method", ["close", "finish_background_work"])
def test_exit_drains_local_checks_and_stops_deferred_thumbnails(qtbot, tmp_path, method):
    window = opened(qtbot, tmp_path)
    started, finished = Event(), Event()

    class DelayedCheck(QRunnable):
        def run(self):
            started.set()
            sleep(.12)
            finished.set()

    window._task_pool.start(DelayedCheck())
    assert started.wait(3)
    getattr(window, method)()
    assert finished.is_set()
    assert not window.look_panel._timer.isActive()
    assert window._task_pool.activeThreadCount() == window._render_pool.activeThreadCount() == 0
