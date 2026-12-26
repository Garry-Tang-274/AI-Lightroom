"""Regression cases for the *rendered JPEG* JarvisArt bridge, without a model."""
from __future__ import annotations

from io import BytesIO
import json
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from app.ai.errors import AIRequestError
from app.ai.executor import apply_editing_plan
from app.ai.jarvisart.adapter import JarvisArtAdapter
from app.ai.jarvisart.preview_context import preview_instruction
from app.ai.jarvisart.provider import JarvisArtProvider
from app.ai.jarvisart.runtime import LocalJarvisArtRuntime, parse_jarvisart_lua
from app.ai.jarvisart.service import JarvisArtServiceStatus
from app.ai.orchestrator import AIOrchestrator
from app.ai.provider_registry import provider_registry
from app.core.editor_state import (
    BrushPoint, BrushStroke, CurvePoint, EditorState, HSLAdjustment, HSLColor,
    MaskLayer, MaskType, WatermarkLayer,
)
from app.core.image_processor import render_image


def for_preview(lua: str, state: EditorState):
    return JarvisArtAdapter().adapt(parse_jarvisart_lua(lua), preview_state=state).plan


def test_jarvis_absolute_white_balance_uses_rendered_preview_units():
    # A pair present in the local road benchmark. The old daylight shortcut
    # converted it to -28, +10, giving an excessive blue/magenta cast.
    state = EditorState()
    plan = for_preview("return {Temperature=4800, Tint=10, Exposure2012=-0.1, Contrast2012=20}", state)
    actual = apply_editing_plan(state, plan).state.basic
    assert actual.temperature == pytest.approx(-3.6, abs=1)
    assert actual.tint == 1
    assert (actual.exposure, actual.contrast) == (-0.1, 20)
    assert state.is_pristine()


@pytest.mark.parametrize(("key", "anchors"), [
    ("Temperature", [(2000, -100), (4000, -20), (5000, 0), (6500, 20), (10000, 47), (50000, 100)]),
    ("Tint", [(-150, -100), (-50, -51), (10, 1), (50, 39), (150, 100)]),
])
def test_jarvis_white_balance_calibration_is_monotone_and_bounded(key, anchors):
    state = EditorState()

    def convert(value):
        return for_preview(f"return {{{key}={value}}}", state).global_adjustments[0].value

    for absolute, target in anchors:
        assert convert(absolute) == pytest.approx(target, abs=1)
    samples = [convert(value) for value in np.linspace(anchors[0][0], anchors[-1][0], 81)]
    assert samples == sorted(samples)
    assert (min(samples), max(samples)) == (-100, 100)


@pytest.mark.parametrize("reverse", [False, True])
def test_native_aliases_have_one_order_independent_target_and_never_add_twice(reverse):
    state = EditorState()
    state.basic.temperature = -25
    state.basic.tint = -5
    keys = ["IncrementalTemperature=12", "Temperature=4800", "Tint=10", "IncrementalTint=0",
            "ColorGradeShadowSat=18", "SplitToningShadowSaturation=21"]
    plan = for_preview("return {" + ",".join(keys[::-1] if reverse else keys) + "}", state)
    assert len(plan.global_adjustments) == 3
    after = apply_editing_plan(state, plan).state
    assert (after.basic.temperature, after.basic.tint, after.color_grading.shadows.saturation) == (12, 0, 18)


def test_followup_preserves_unspecified_hsl_uses_absolute_values_and_leaves_selected_mask_alone(monkeypatch):
    captured = []
    state = EditorState()
    state.basic.exposure = 0.65
    state.basic.temperature = -8
    state.hsl[HSLColor.BLUE] = HSLAdjustment(hue=9, saturation=12, luminance=-14)
    state.curves.red.points.insert(1, CurvePoint(x=0.4, y=0.6))
    brush = MaskLayer(name="private-label", type=MaskType.BRUSH,
                      strokes=[BrushStroke(points=[BrushPoint(x=0.01, y=0.05)])])
    brush.adjustments.exposure = -0.4
    state.masks.append(brush)
    before = state.snapshot()
    source = np.full((20, 32, 3), (46, 72, 161), np.uint8)

    def post(request, timeout):
        payload = json.loads(request.data)
        assert set(payload) == {"prompt", "photo_path"}
        assert Path(payload["photo_path"]).read_bytes().startswith(b"\xff\xd8")
        captured.append(payload)
        return BytesIO(b"return {Exposure2012=0.4, SaturationAdjustmentBlue=17}")

    monkeypatch.setattr("app.ai.jarvisart.runtime.urlopen", post)
    manager = SimpleNamespace(endpoint="http://127.0.0.1:8765", status=lambda: JarvisArtServiceStatus("Ready", "ok"))
    provider = JarvisArtProvider(provider_registry.make_config("jarvisart_local"),
                                 runtime=LocalJarvisArtRuntime(manager=manager))
    command = "曝光退一点，再增加蓝色饱和度。"
    result = AIOrchestrator(provider).process(command, source, state, ["private-history"], brush.id)
    assert len(captured) == result.vision_calls == 1
    prompt = captured[0]["prompt"]
    assert prompt.startswith(command)
    assert "private-" not in prompt and brush.id not in prompt and "strokes" not in prompt
    assert not Path(captured[0]["photo_path"]).exists()
    context = json.loads(prompt[prompt.index("{"):])
    assert context["Exposure2012"] == 0.65 and context["IncrementalTemperature"] == -8
    assert context["ToneCurvePV2012Red"] == [0, 0, 102, 153, 255, 255]
    assert context["LuminanceAdjustmentBlue"] == -14
    assert result.state.hsl[HSLColor.BLUE] == HSLAdjustment(hue=9, saturation=17, luminance=-14)
    assert result.state.basic.exposure == 0.4
    assert result.state.masks == state.masks and result.state.curves == state.curves
    assert result.state.basic.temperature == -8 and state == before
    assert np.array_equal(result.preview_pixels, render_image(source, result.state))
    assert not np.array_equal(result.preview_pixels, render_image(source, before))


def test_preview_context_does_not_send_private_watermark_or_unbounded_curve_data():
    state = EditorState()
    state.watermarks.append(WatermarkLayer(asset_id="private-id", name="private-label"))
    state.curves.rgb.points = [CurvePoint(x=x / 255, y=(x / 255)**2) for x in range(256)]
    prompt = preview_instruction("微调", state)
    assert "private" not in prompt and len(prompt) < 600
    assert "ToneCurvePV2012" in prompt and "custom manual curve" in prompt


def test_explicit_zero_resets_just_one_component():
    state = EditorState()
    state.hsl[HSLColor.RED] = HSLAdjustment(hue=8, saturation=-5, luminance=4)
    plan = for_preview("return {HueAdjustmentRed=0}", state)
    assert apply_editing_plan(state, plan).state.hsl[HSLColor.RED] == HSLAdjustment(saturation=-5, luminance=4)


@pytest.mark.parametrize("bad", ["Temperature=-8", "Tint=151", "HueAdjustmentBlue=true", "SaturationAdjustmentRed='bad'"])
def test_invalid_native_controls_do_not_apply_partial_grades(bad):
    state = EditorState()
    with pytest.raises((ValueError, AIRequestError)):
        for_preview(f"return {{Contrast2012=12, {bad}}}", state)
    assert state.is_pristine()


def test_mislabeled_kelvin_error_names_the_field_without_echoing_raw_output(monkeypatch):
    manager = SimpleNamespace(endpoint="http://127.0.0.1:8765", status=lambda: JarvisArtServiceStatus("Ready", "ok"))
    monkeypatch.setattr("app.ai.jarvisart.runtime.urlopen",
                        lambda *args, **kwargs: BytesIO(b'return {Temperature=-8, Note="private-details"}'))
    provider = JarvisArtProvider(provider_registry.make_config("jarvisart_local"),
                                 runtime=LocalJarvisArtRuntime(manager=manager))
    with pytest.raises(AIRequestError, match="IncrementalTemperature") as exc:
        AIOrchestrator(provider).process("微调", np.zeros((3, 5, 3), np.uint8), EditorState(), [])
    assert "private-details" not in exc.value.details()
