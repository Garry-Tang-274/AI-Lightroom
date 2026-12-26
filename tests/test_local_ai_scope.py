from __future__ import annotations

from io import BytesIO

import numpy as np
import pytest
from PIL import Image

from app.ai.errors import AIRequestError
from app.ai.orchestrator import AIOrchestrator
from app.ai.provider import AIProvider
from app.ai.schemas import EditingPlan
from app.core.editor_state import EditorState, MaskLayer
from app.core.image_processor import render_image
from app.ui.main_window import MainWindow


class RecordedProvider(AIProvider):
    def __init__(self, *responses):
        self.requests = []
        self.responses = responses

    def plan(self, request):
        self.requests.append(request)
        return EditingPlan(summary="测试", reasoning_summary="受控返回", confidence=1,
                           **self.responses[len(self.requests)-1])


def photo():
    scene = np.full((180, 300, 3), (60, 70, 90), np.uint8)
    scene[:90] = (115, 155, 185)
    return scene


def test_local_only_prevents_global_edits_duplicate_names_and_other_masks():
    target = MaskLayer(name="天空", type="linear_gradient", parameters={"end_y": .5})
    other = MaskLayer(name=target.id, type="radial_gradient")
    state = EditorState(basic={"contrast": 9}, masks=[other, target])
    original = state.snapshot()
    provider = RecordedProvider({
        "global_adjustments": [{"tool": "set_exposure", "value": -.4}, {"tool": "set_vignette", "value": -5}],
        "hsl_adjustments": [{"color": "blue", "saturation": 66}],
        "curve_adjustments": [{"tool": "set_red_curve", "points": [{"x": 0, "y": .1}, {"x": 1, "y": .8}]}],
        "requested_masks": [{"tool": "create_sky_mask", "name": "重复", "ref": "another"}],
        "local_adjustments": [{"mask_ref": "selected", "adjustments": {"exposure": -.7, "clarity": 10}},
                              {"mask_ref": other.id, "adjustments": {"exposure": 3}}],
    })
    result = AIOrchestrator(provider).process("压暗天空", photo(), state, [], target.id, only_selected=True)
    expected = original.snapshot()
    expected.masks[1].adjustments.exposure = -.7
    expected.masks[1].adjustments.clarity = 10
    assert state == original and result.state == expected and result.has_changes
    assert not result.created_masks and len(result.unsupported_operations) == 5
    assert len(provider.requests) == 1 and "平均 RGB" in provider.requests[0].instruction
    prior = render_image(photo(), original)
    np.testing.assert_array_equal(prior[90:], result.preview_pixels[90:])
    assert result.preview_pixels[:30].mean() < prior[:30].mean() - 15


@pytest.mark.parametrize("mode", ["missing", "disabled", "transparent", "empty"])
def test_invalid_scope_never_calls_model(mode):
    layer = MaskLayer(name="选区", type="brush" if mode == "empty" else "linear_gradient",
                      enabled=mode != "disabled", opacity=0 if mode == "transparent" else 1)
    state = EditorState(masks=[] if mode == "missing" else [layer])
    provider = RecordedProvider()
    with pytest.raises(AIRequestError, match="蒙版|选区"):
        AIOrchestrator(provider).process("局部", photo(), state, [], layer.id, only_selected=True)
    assert not provider.requests


def test_scope_holds_across_explicit_reinspection_and_never_includes_logo(monkeypatch):
    def logo(image, layers):
        if layers:
            image[-10:] = 255
        return image

    monkeypatch.setattr("app.core.image_processor.composite_watermarks", logo)
    state = EditorState(masks=[{"name": "区域", "type": "linear_gradient"}],
                        watermarks=[{"name": "标志", "asset_id": "test"}])
    provider = RecordedProvider(
        {"global_adjustments": [{"tool": "set_exposure", "value": -.4}], "needs_reinspection": True},
        {"global_adjustments": [{"tool": "set_shadows", "value": 4}], "needs_reinspection": True},
    )
    result = AIOrchestrator(provider, reinspection_enabled=True).process(
        "调整", photo(), state, [], state.masks[0].id, only_selected=True)
    assert len(provider.requests) == result.vision_calls == 2
    for request in provider.requests:
        assert "仅调整当前选区" in request.instruction
        with Image.open(BytesIO(request.preview_jpeg)) as preview:
            assert np.asarray(preview)[-5:].mean() < 100
    assert (result.preview_pixels[-10:] == 255).all()
    assert result.state.basic == state.basic
    assert result.state.masks[0].adjustments.exposure == -.4
    assert result.state.masks[0].adjustments.shadows == 4


def test_no_effect_does_not_masquerade_as_a_visible_change():
    provider = RecordedProvider({"global_adjustments": [{"tool": "set_contrast", "value": 10}]})
    result = AIOrchestrator(provider).process("调整", np.zeros_like(photo()), EditorState(), [])
    assert result.has_changes and any("没有可见像素差异" in w for w in result.warnings)


def test_clipping_warns_without_overriding_intent_or_buying_a_second_request():
    source = photo()
    source[:40] = 241
    source[-40:] = 12
    provider = RecordedProvider({"global_adjustments": [{"tool": "set_whites", "value": 90},
                                                        {"tool": "set_blacks", "value": -90}]})
    result = AIOrchestrator(provider).process("拉开黑白场", source, EditorState(), [])
    assert any("高光通道溢出" in w for w in result.warnings)
    assert any("纯黑" in w for w in result.warnings)
    assert len(provider.requests) == 1 and result.state.basic.whites == 90
    np.testing.assert_array_equal(render_image(source, result.state), result.preview_pixels)


def test_retry_never_silently_converts_a_failed_mask_to_global(qtbot, tmp_path, monkeypatch):
    path = tmp_path / "test.png"
    Image.fromarray(photo()).save(path)
    w = MainWindow()
    qtbot.addWidget(w)
    w.open_image(str(path))
    w._create_mask("linear_gradient")
    w.ai_panel.scope.setChecked(True)
    w._last_ai_scope, w._last_ai_prompt = w.mask_panel.selected_mask_id, "调冷一点"
    submitted = []
    monkeypatch.setattr(w, "_run_ai_edit", submitted.append)
    w._retry_ai_request()
    assert submitted == ["调冷一点"]
    w._remove_mask(w._last_ai_scope)
    w._retry_ai_request()
    assert len(submitted) == 1 and "未重试" in w.ai_panel.transcript.toPlainText()
    assert w.ai_panel.input.toPlainText() == "调冷一点"
