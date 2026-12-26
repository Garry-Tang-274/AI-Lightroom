"""Selection quality on known boundaries; no network, model or photo fixtures."""

import cv2
import numpy as np
import pytest

from app.core.editor_state import BrushPoint, BrushStroke, MaskLayer, MaskType
from app.core.masks import generate_mask, mask_confidence


def semantic(label):
    return MaskLayer(name=label, type=MaskType.SEMANTIC, semantic_label=label)


@pytest.mark.parametrize("sky", [(80, 145, 220), (185, 190, 193), (20, 38, 62)])
def test_sky_selection_does_not_cross_silhouettes_or_pick_disconnected_reflections(sky):
    scene = np.full((480, 1280, 3), (105, 83, 57), dtype=np.uint8)
    scene[:190] = sky
    scene[48:190, 728:731] = (15, 20, 12)  # foreground branch
    scene[210:347, 120:564] = sky  # a disconnected reflection, bigger than 12% of the sky
    layer = MaskLayer(name="Sky", type=MaskType.SKY)
    selected = generate_mask(scene, layer)
    assert selected[:170, :660].mean() > 0.99
    assert selected[50:180, 728:731].max() < 0.02
    assert selected[190, :660].max() < 0.02
    assert np.all(selected[210:] == 0)
    assert np.array_equal(selected, generate_mask(scene, semantic("sky")))


def test_fractional_horizon_coverage_tracks_edge_colour_without_a_dark_band():
    sky, ground = np.array([85, 145, 224]), np.array([98, 69, 44])
    scene = np.full((160, 320, 3), ground, dtype=np.uint8)
    scene[:90] = sky
    scene[90] = np.rint((sky + ground) / 2)
    selected = generate_mask(scene, semantic("sky"))
    assert selected[89, 100] == 1
    assert selected[90, 100] == pytest.approx(0.5, abs=0.12)
    assert selected[91, 100] == 0


def test_sky_cache_is_versioned_and_failed_selection_cannot_invert_to_full_frame():
    scene = np.full((120, 180, 3), 190, dtype=np.uint8)
    layer = MaskLayer(name="Sky", type=MaskType.SKY)
    original = generate_mask(scene, layer, legacy=True)
    assert original.mean() > 0.5
    assert not np.any(generate_mask(scene, layer))
    assert np.array_equal(generate_mask(scene, layer, legacy=True), original)
    layer.inverted = True
    assert not np.any(generate_mask(scene, layer))
    assert np.array_equal(generate_mask(scene, layer, legacy=True), 1.0 - original)


def test_water_cannot_recolour_blue_sky_above_the_shore():
    scene = np.full((180, 300, 3), (80, 145, 220), dtype=np.uint8)
    scene[82:103] = (95, 80, 55)
    water = generate_mask(scene, semantic("water"))
    assert np.all(water[:82] == 0)
    assert water[115:].mean() > 0.98


def test_plain_parallel_edges_without_lane_markings_do_not_become_a_road():
    scene = np.full((384, 640, 3), (220, 205, 179), np.uint8)
    scene[:, 300:400] = (125, 125, 125)
    assert not np.any(generate_mask(scene, semantic("road")))


@pytest.mark.parametrize("width", [300, 1280])
def test_diagonal_aerial_road_selects_asphalt_and_spares_paint_and_sand(width):
    height = round(width * 0.6)
    y, x = np.ogrid[:height, :width]
    across = x / width + y / height * 0.18
    scene = np.full((height, width, 3), (145, 132, 114), np.uint8)
    scene[(across > 0.48) & (across < 0.6)] = (60, 66, 75)
    paint = (across > 0.535) & (across < 0.545)
    scene[paint] = (226, 190, 59)
    scene[(across > 0.48) & (across < 0.485)] = (220, 220, 218)
    scene[(across > 0.595) & (across < 0.6)] = (220, 220, 218)
    mask = generate_mask(scene, semantic("road"))
    assert mask_confidence(mask, "road") > 0
    assert mask[(across > 0.50) & (across < 0.53)].mean() > 0.95
    assert not np.any(mask[paint])
    assert not np.any(mask[(across < 0.45) | (across > 0.63)])
    assert not np.any(generate_mask(scene, semantic("sky")))


def test_soft_brush_is_bounded_and_erase_applies_once_even_when_path_retraces():
    scene = np.zeros((201, 301, 3), dtype=np.uint8)
    center, other = BrushPoint(x=0.5, y=0.5), BrushPoint(x=0.7, y=0.5)
    layer = MaskLayer(name="Dab", type=MaskType.BRUSH,
                      strokes=[BrushStroke(points=[center], size=0.2, hardness=0.0, opacity=0.8)])
    mask = generate_mask(scene, layer)
    assert mask[100, 150] == pytest.approx(0.8)
    assert mask[100, 160] == pytest.approx(0.4, abs=0.03)
    assert not np.any(mask[100, 171:])
    layer.strokes.append(BrushStroke(points=[center, other, center], erase=True, opacity=0.5, size=0.1))
    assert generate_mask(scene, layer)[100, 150] == pytest.approx(0.4)
    layer.strokes.pop()
    assert np.array_equal(generate_mask(scene, layer), mask)


def test_brush_size_and_opacity_match_across_preview_and_export():
    layer = MaskLayer(
        name="Curve", type=MaskType.BRUSH,
        strokes=[BrushStroke(points=[BrushPoint(x=0.13, y=0.1), BrushPoint(x=0.43, y=0.8),
                                     BrushPoint(x=0.87, y=0.47)], hardness=0.5, size=0.11, opacity=0.65)],
    )
    small = generate_mask(np.zeros((128, 192, 3), np.uint8), layer)
    large = generate_mask(np.zeros((512, 768, 3), np.uint8), layer)
    reduced = cv2.resize(large, (192, 128), interpolation=cv2.INTER_AREA)
    assert np.abs(small - reduced).mean() < 0.005
    assert abs(float(small.sum() / reduced.sum()) - 1.0) < 0.025


def test_increasing_colour_feather_softens_the_boundary_and_zero_is_hard():
    # First two patches are red and orange; the third is a neutral with no hue.
    scene = np.array([[[255, 0, 0], [255, 102, 0], [128, 128, 128]]], dtype=np.uint8)
    layer = MaskLayer(name="Red", type=MaskType.COLOR_RANGE,
                      parameters={"hue": 0.0, "tolerance": 30.0, "min_saturation": 0.0})
    weights = []
    for feather in (0, 0.5, 1):
        layer.feather = feather
        mask = generate_mask(scene, layer)
        assert mask[0, 0] == 1 and mask[0, 2] == 0
        weights.append(mask[0, 1])
    assert 1 == weights[0] > weights[1] > weights[2] > 0


def test_luminance_range_zero_feather_is_a_hard_selection():
    scene = np.broadcast_to(np.array([126, 127, 128, 129], np.uint8)[None, :, None], (1, 4, 3))
    layer = MaskLayer(name="Bright", type=MaskType.LUMINANCE_RANGE, parameters={"min": 0.5}, feather=0)
    np.testing.assert_array_equal(generate_mask(scene, layer), [[0, 0, 1, 1]])


def test_rotated_ellipse_keeps_its_physical_axes_on_a_wide_photo():
    scene = np.zeros((201, 401, 3), np.uint8)
    layer = MaskLayer(name="Oval", type=MaskType.RADIAL_GRADIENT, feather=0,
                      parameters={"radius_x": 0.15, "radius_y": 0.1, "rotation": 90})
    mask = generate_mask(scene, layer)
    # Before rotation, the horizontal and vertical radii are 60 and 20 pixels.
    assert mask[150, 200] == 1 and mask[100, 232] == 0
    assert set(np.unique(mask)) == {0.0, 1.0}
    old = generate_mask(scene, layer, legacy=True)
    assert old[150, 200] == 0 and old[100, 232] == 1


def test_diagonal_gradient_uses_canvas_distance_on_a_wide_photo():
    scene = np.zeros((201, 401, 3), np.uint8)
    layer = MaskLayer(name="Diagonal", type=MaskType.LINEAR_GRADIENT,
                      parameters={"start_x": 0.0, "start_y": 0.0, "end_x": 1.0, "end_y": 1.0})
    mask = generate_mask(scene, layer)
    # Project (400, 0) on a (400, 200) axis: (400² + 0) / (400² + 200²).
    assert mask[0, -1] == pytest.approx(0.2)
    assert mask[-1, 0] == pytest.approx(0.8)
    assert generate_mask(scene, layer, legacy=True)[0, -1] == 0.5
