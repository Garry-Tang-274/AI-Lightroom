from __future__ import annotations

import numpy as np
import pytest

from app.core.editor_state import EditorState, HSLColor, MaskLayer, ToneCurve
from app.core.image_processor import render_image
from app.core.looks import LOOKS, LightReading, look_previews, mix_adjustments


def gray(minimum, maximum):
    ramp = np.linspace(minimum, maximum, 180, dtype=np.uint8)
    return np.tile(ramp[None, :, None], (96, 1, 3))


def test_measured_looks_are_adaptive_not_fixed_presets():
    state = EditorState()
    dark = LightReading.measure(gray(15, 124)).propose(state, "natural")
    bright = LightReading.measure(gray(101, 236)).propose(state, "natural")
    assert dark.basic.exposure > 0 and bright.basic.exposure < 0
    assert abs(LightReading.measure(gray(0, 45)).propose(state, "natural").basic.exposure) <= .29
    assert abs(LightReading.measure(gray(195, 255)).propose(state, "natural").basic.exposure) <= .21
    assert state.is_pristine()


def test_blank_frame_not_changed_and_neutrals_not_tinted():
    blank = gray(151, 151)
    options = look_previews(blank, EditorState())
    assert set(options) == LOOKS.keys()
    for state, image in options.values():
        assert state.is_pristine()
        np.testing.assert_array_equal(image, blank)
    for style in ("natural", "portrait", "landscape"):
        _, preview = look_previews(gray(80, 172), EditorState())[style]
        assert not np.any(np.ptp(preview, axis=2))


def test_look_previews_match_real_engine_and_leave_existing_edits_alone():
    image = gray(95, 178)
    image[:, 40:60, 2] += 15
    original = image.copy()
    state = EditorState(basic={"exposure": -.1}, masks=[{"type": "linear_gradient", "name": "top",
                        "adjustments": {"contrast": 23}}], color_grading={"shadows": {"hue": 40, "saturation": 30}})
    prior = state.snapshot()
    options = look_previews(image, state)
    assert state == prior
    np.testing.assert_array_equal(image, original)
    for target, preview in options.values():
        assert target.masks == state.masks
        assert target.color_grading.shadows == state.color_grading.shadows
        np.testing.assert_array_equal(preview, render_image(image, target))
    film, doc = options["documentary"]
    assert film.basic.saturation < 0 and doc.mean() < image.mean() - 6
    assert options["landscape"][0].basic.texture > options["portrait"][0].basic.texture


def test_mix_is_always_relative_to_anchors_and_detaches_all_nested_fields():
    start = EditorState(basic={"contrast": 23, "exposure": .2},
                        masks=[{"name": "first", "type": "linear_gradient", "adjustments": {"exposure": 1}}])
    target = start.snapshot()
    target.basic.exposure = 1
    target.masks[0].adjustments.exposure = .2
    target.masks.append(MaskLayer(name="second", type="radial_gradient", opacity=.8,
                                  adjustments={"shadows": 44}))
    target.hsl[HSLColor.RED].saturation = -14
    target.curves.rgb = ToneCurve(points=[{"x": 0, "y": 0}, {"x": .5, "y": .8}, {"x": 1, "y": 1}])
    half = mix_adjustments(start, target, 50)
    assert half.basic.contrast == 23 and half.basic.exposure == .6
    assert half.masks[0].adjustments.exposure == .6 and half.masks[1].opacity == .4
    assert half.hsl[HSLColor.RED].saturation == -7 and half.curves.rgb.points[1].y == .65
    assert mix_adjustments(start, target, 0) == start
    assert mix_adjustments(start, target, 100) == target
    half.basic.exposure = 2
    half.masks[0].name = "independent"
    assert target.basic.exposure == 1 and start.masks[0].name == "first"


def test_mix_respects_wraparound_slider_limits_and_nonzero_defaults():
    start = EditorState(color_grading={"shadows": {"hue": 350, "saturation": 21}})
    end = EditorState(basic={"exposure": -4.5, "contrast": 90}, transform={"scale": 55},
                      detail={"sharpen_radius": .3}, color_grading={"shadows": {"hue": 10, "saturation": 36}},
                      masks=[{"name": "subject", "type": "subject", "adjustments": {"sharpen": 90}}])
    assert mix_adjustments(start, end, 50).color_grading.shadows.hue == 0
    boost = mix_adjustments(start, end, 150)
    assert boost.basic.exposure == -5 and boost.basic.contrast == 100
    assert boost.transform.scale == 50 and boost.detail.sharpen_radius == .3
    assert boost.masks[0].adjustments.sharpen == 100
    with pytest.raises(ValueError):
        mix_adjustments(start, end, 151)
    with pytest.raises(ValueError):
        mix_adjustments(start, EditorState(process_version="classic"), 50)
