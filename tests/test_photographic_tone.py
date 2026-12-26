from __future__ import annotations

from itertools import product

import cv2
import numpy as np
import pytest
from PIL import Image

from app.core import photographic_tone as photo
from app.core.editor_state import BasicAdjustments, EditorState, HSLAdjustment, HSLColor, ToneCurve
from app.core.exporter import export_image
from app.core.history import HistoryManager
from app.core.image_processor import render_image
from app.core.session_store import SessionStore


def ramp():
    return np.broadcast_to(np.arange(256, dtype=np.uint8)[None, :, None], (8, 256, 3)).copy()


def level(**kwargs):
    return render_image(ramp(), EditorState(basic=kwargs))[0, :, 0].astype(int)


def test_exposure_is_linear_light_in_midtones_with_a_highlight_shoulder():
    lifted = level(exposure=1)
    assert 174 <= lifted[128] <= 177
    protected = level(exposure=1, highlights=-60)
    assert len(np.unique(protected[190:])) >= 45
    assert protected[192] < lifted[192] and protected[-1] == 255
    assert np.all(np.diff(protected) >= 0)
    assert level(exposure=-1)[255] == 188


def test_lifting_shadows_does_not_invert_dark_values():
    shadows = level(shadows=80, blacks=25)
    assert 0 < shadows[0] < shadows[20] < shadows[50]
    assert (np.diff(shadows) >= 0).all()
    assert shadows[170] == 170


def test_tonal_extremes_are_finite_and_monotone():
    for ev, *controls in product((-5, 0, 5), *[(-100, 0, 100)] * 5):
        table = photo.tone_table(ev, *controls)
        assert 0 <= table[0] <= table[-1] <= 1
        assert np.all(np.diff(table) >= 0), (ev, controls)


def test_desaturation_does_not_turn_all_primaries_white():
    primaries = np.eye(3, dtype=np.uint8)[None] * 255
    gray = render_image(primaries, EditorState(basic={"saturation": -100, "vibrance": 75}))
    assert np.all(gray[..., 0] == gray[..., 1]) and np.all(gray[..., 1] == gray[..., 2])
    np.testing.assert_allclose(gray[0, :, 0], [118, 216, 69], atol=1)


def test_shadows_do_not_turn_near_black_pixels_into_primary_colours():
    source = np.array([[[1, 0, 0], [2, 1, 0], [0, 1, 3], [3, 4, 6], [0, 0, 0]]], np.uint8)
    result = render_image(source, EditorState(basic={"exposure": 0.52, "contrast": 26,
                          "highlights": -45, "shadows": 38, "vibrance": 22}))
    assert result.max() < 25 and not result[0, -1].any()


def test_white_balance_does_not_colour_black_or_specular_white():
    image = render_image(ramp(), EditorState(basic={"temperature": 80, "tint": 32}))
    assert not image[0, 0].any() and (image[0, -1] == 255).all()
    assert image[0, 110, 0] > image[0, 110, 2]
    assert abs(float(photo.luma(image)[0, 110]) - 110) <= 1


def test_vibrance_preserves_warm_colours_and_neutrals():
    hsv = np.array([[[28, .4, .6], [207, .4, .6], [0, 0, .6]]], np.float32)
    source = cv2.cvtColor(hsv, cv2.COLOR_HSV2RGB)
    result = photo.saturation(source, 0, 70)
    increase = np.ptp(result, axis=2) - np.ptp(source, axis=2)
    assert 0 < increase[0, 0] < increase[0, 1] and increase[0, 2] == 0


def test_cyclic_hsl_is_continuous_and_independent_of_key_order():
    hsv = np.array([[[359.9, .5, .6], [.1, .5, .6], [100, 0, .4]]], np.float32)
    image = cv2.cvtColor(hsv, cv2.COLOR_HSV2RGB)
    values = {HSLColor.RED: HSLAdjustment(hue=36, luminance=18),
              HSLColor.ORANGE: HSLAdjustment(saturation=20)}
    out = photo.hsl(image, values)
    np.testing.assert_allclose(out[0, 0], out[0, 1], atol=.003)
    np.testing.assert_array_equal(out, photo.hsl(image, dict(reversed(values.items()))))
    np.testing.assert_allclose(out[0, 2], image[0, 2], atol=1e-6)


@pytest.mark.parametrize("patch_size", [1, 91])
def test_sparse_hsl_matches_the_same_colour_in_a_full_frame(patch_size):
    # Include one selected pixel (OpenCV can treat very short arrays as scalars).
    values = {HSLColor.BLUE: HSLAdjustment(hue=18, saturation=36, luminance=-31)}
    image = np.full((9, 61, 3), [.84, .53, .31], dtype=np.float32)
    blue = np.array([.22, .33, .67], np.float32)
    image.reshape(-1, 3)[:patch_size] = blue
    expected = photo.hsl(np.full_like(image, blue), values)
    actual = photo.hsl(image, values)
    np.testing.assert_allclose(actual.reshape(-1, 3)[:patch_size], expected.reshape(-1, 3)[:patch_size], atol=2e-6)
    np.testing.assert_array_equal(actual.reshape(-1, 3)[patch_size:], image.reshape(-1, 3)[patch_size:])


def test_vibrance_has_no_red_hue_wrap_jump():
    hsv = np.array([[[359.999, .4, .55], [.001, .4, .55]]], np.float32)
    rgb = cv2.cvtColor(hsv, cv2.COLOR_HSV2RGB)
    result = photo.saturation(rgb, 0, 100)
    np.testing.assert_allclose(result[0, 0], result[0, 1], atol=5e-5)


def test_cubic_curve_preserves_stops_and_never_rings():
    xs = [0, .1, .55, .6, .9, 1]
    ys = [0, .2, .2, .8, .6, 1]
    curve = ToneCurve(points=[{"x": x, "y": y} for x, y in zip(xs, ys)])
    for x1, x2, y1, y2 in zip(xs, xs[1:], ys, ys[1:]):
        out = photo.sample_curve(curve, np.linspace(x1, x2, 65))
        np.testing.assert_allclose(out[[0, -1]], [y1, y2], atol=1e-7)
        assert np.all(np.diff(out) * np.sign(y2 - y1) >= -1e-8)
        assert min(y1, y2)-1e-8 <= out.min() <= out.max() <= max(y1, y2)+1e-8


def test_vignette_has_same_falloff_in_portrait_and_landscape():
    source = np.full((201, 701, 3), 155, np.uint8)
    state = EditorState(basic={"vignette": -50})
    out = render_image(source, state)
    assert out[0, 350, 0] == out[100, 0, 0] < 155
    np.testing.assert_array_equal(out.transpose(1, 0, 2), render_image(source.transpose(1, 0, 2), state))


@pytest.mark.parametrize("signed", [-1, 1])
def test_tone_fast_path_tracks_float_at_extreme_interaction_boundary(signed):
    source = np.random.default_rng(252).integers(0, 256, (70, 256, 3), np.uint8)
    basic = BasicAdjustments(exposure=signed * 1.5, shadows=65, contrast=32, highlights=-25, blacks=8)
    exact = photo.tone(source.astype(np.float32) / 255, basic) * 255
    proxy = photo.tone_from_rgb8(source, basic, final=True)
    delta = np.abs(proxy - exact)
    assert delta.mean() < .65
    assert np.percentile(delta, 99.9) < 4


def test_legacy_history_and_upgrade_are_reversible():
    old = EditorState(basic={"exposure": 1, "highlights": -60}).model_dump(exclude={"process_version"})
    history = HistoryManager()
    current = SessionStore.restore({"version": 2, "state": old, "cursor": 1, "history": [
        {"label": "before", "state": {}}, {"label": "after", "state": old},
    ]}, history)
    assert current.classic and all(entry.state.classic for entry in history.entries)
    classic = render_image(ramp(), current)
    assert np.unique(classic[0, 190:, 0]).size == 1
    current.process_version = "photo"
    history.push(current, "升级")
    assert not np.array_equal(render_image(ramp(), current), classic)
    np.testing.assert_array_equal(render_image(ramp(), history.undo()), classic)
    assert history.redo() == current


def test_export_preserves_full_process_and_unmodified_source(tmp_path):
    source = np.random.default_rng(16).integers(0, 256, (677, 864, 3), np.uint8)
    copy = source.copy()
    state = EditorState(basic={"temperature": 7, "contrast": 30, "texture": 9, "clarity": 20},
                        masks=[{"name": "Local", "type": "radial_gradient", "adjustments": {"exposure": -.4}}])
    state.hsl[HSLColor.RED] = HSLAdjustment(luminance=-22)
    expected = render_image(source, state)
    path = export_image(source, state, tmp_path / "成片.png")
    with Image.open(path) as exported:
        np.testing.assert_array_equal(np.asarray(exported), expected)
    np.testing.assert_array_equal(source, copy)
