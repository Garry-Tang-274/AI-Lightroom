from __future__ import annotations

import numpy as np
from PIL import Image

from app.ui.main_window import MainWindow
from app.utils.io_utils import load_image, make_preview
from app.utils.config import RuntimeSettings
from app.ai.usage import BudgetStatus


def test_load_image_and_preview(tmp_path):
    source = tmp_path / "中文 测试.png"
    Image.new("RGB", (2400, 1200), (12, 34, 56)).save(source)
    loaded = load_image(source)
    preview = make_preview(loaded.pixels, 800)
    assert loaded.width == 2400
    assert loaded.height == 1200
    assert preview.shape == (400, 800, 3)
    assert preview.dtype == np.uint8


def test_main_window_starts(qtbot):
    window = MainWindow()
    qtbot.addWidget(window)
    assert window.windowTitle() == "AI Lightroom"
    assert not window.export_action.isEnabled()


def test_manual_slider_updates_the_shared_editor_state(qtbot, tmp_path):
    source = tmp_path / "sample.jpg"
    Image.new("RGB", (320, 200), (80, 100, 120)).save(source)
    window = MainWindow()
    qtbot.addWidget(window)
    window.open_image(str(source))
    window.adjustments.controls["exposure"].slider.setValue(35)
    assert window.state.basic.exposure == 0.35
    assert window.preview_source.shape == (200, 320, 3)
    window._flush_history()
    window.undo()
    assert window.state.basic.exposure == 0
    window.redo()
    assert window.state.basic.exposure == 0.35


def test_mask_layer_ui_and_state_stay_synchronized(qtbot, tmp_path):
    source = tmp_path / "mask-source.png"
    # A sky selection needs a boundary; a single flat blue swatch has none.
    photo = Image.new("RGB", (300, 180), (90, 140, 200))
    photo.paste((108, 92, 74), (0, 90, 300, 180))
    photo.save(source)
    window = MainWindow()
    qtbot.addWidget(window)
    window.open_image(str(source))
    window._create_mask("sky")
    assert len(window.state.masks) == 1
    layer = window.state.masks[0]
    assert window.mask_panel.selected_mask_id == layer.id
    window._set_local_adjustment(layer.id, "exposure", -0.4)
    assert window.state.masks[0].adjustments.exposure == -0.4


def test_uniform_blue_does_not_invent_a_horizon_but_classic_remains_compatible(qtbot, tmp_path):
    source = tmp_path / "flat.png"
    Image.new("RGB", (300, 180), (90, 140, 200)).save(source)
    window = MainWindow()
    qtbot.addWidget(window)
    window.open_image(str(source))
    window._create_mask("sky")
    assert not window.state.masks and not window.history.can_undo
    assert "未能可靠识别" in window.statusBar().currentMessage()
    window._set_process("classic")
    window._create_mask("sky")
    assert len(window.state.masks) == 1
    assert window.mask_panel.selected_mask_id == window.state.masks[0].id


def test_offline_mock_is_blocked_before_it_can_update_visible_state(qtbot, tmp_path, monkeypatch):
    source = tmp_path / "ai-source.jpg"
    pixels = np.zeros((180, 300, 3), dtype=np.uint8)
    pixels[:90] = (80, 145, 220)
    pixels[90:] = (95, 85, 60)
    Image.fromarray(pixels).save(source)
    window = MainWindow()
    qtbot.addWidget(window)
    window.open_image(str(source))
    monkeypatch.setattr(window.settings_manager, "runtime", lambda: RuntimeSettings(provider="mock"))
    called: list[bool] = []
    monkeypatch.setattr(window, "_show_offline_mock_notice", lambda: called.append(True))
    window._run_ai_edit("做出轻微电影感，天空压一点，但不要把地面搞暗")
    assert called == [True]
    assert window._ai_worker is None
    assert window.state.is_pristine()
    assert len(window.history.entries) == 1


def test_budget_limit_blocks_cloud_worker_without_sending(qtbot, tmp_path, monkeypatch):
    source = tmp_path / "budget.jpg"
    Image.new("RGB", (100, 80), (80, 100, 120)).save(source)
    window = MainWindow()
    qtbot.addWidget(window)
    window.open_image(str(source))
    monkeypatch.setattr(window.settings_manager, "runtime", lambda: RuntimeSettings(provider="gemini"))
    monkeypatch.setattr(window.settings_manager, "provider_api_key", lambda _provider_id: "configured")
    monkeypatch.setattr(window.usage_manager, "status", lambda: BudgetStatus("free", 20, 20, 20))
    window._run_ai_edit("轻微调整")
    assert window._ai_worker is None
    assert "每日云端调用上限" in window.ai_panel.transcript.toPlainText()


def test_copy_paste_adjustments_and_before_after(qtbot, tmp_path):
    first = tmp_path / "first.jpg"
    second = tmp_path / "second.jpg"
    Image.new("RGB", (100, 80), (80, 100, 120)).save(first)
    Image.new("RGB", (100, 80), (120, 90, 80)).save(second)
    window = MainWindow()
    qtbot.addWidget(window)
    window.open_image(str(first))
    window._set_basic_adjustment("contrast", 12)
    window.copy_adjustments()
    window.open_image(str(second))
    window.paste_adjustments()
    assert window.state.basic.contrast == 12
    window._show_before()
    assert window._showing_before
    window._show_after()
    assert not window._showing_before
