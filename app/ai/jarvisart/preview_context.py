"""Describe an already graded preview in the bridge's native Lightroom units."""

from __future__ import annotations

import json

from app.ai.executor import GLOBAL_FIELD_MAP
from app.ai.jarvisart.support_matrix import PREFERRED_PREVIEW_KEYS, SUPPORT_MATRIX
from app.core.editor_state import EditorState


def preview_instruction(instruction: str, state: EditorState) -> str:
    """Keep a fresh photograph's request intact; bound follow-up context to edits.

    The local bridge only accepts photo_path and prompt. It never receives a
    session transcript, watermark identifiers, brush samples or file names.
    """
    baseline = EditorState()
    current: dict[str, object] = {}
    for name, entry in SUPPORT_MATRIX.items():
        if not entry.target or name in PREFERRED_PREVIEW_KEYS:
            continue
        actual, default = state, baseline
        for field in GLOBAL_FIELD_MAP[entry.target]:
            actual, default = getattr(actual, field), getattr(default, field)
        if actual != default:
            current[name] = actual
    for color, adjustment in state.hsl.items():
        for field, value in adjustment.model_dump(exclude_defaults=True).items():
            current[f"{field.title()}Adjustment{color.value.title()}"] = value
    for channel in ("rgb", "red", "green", "blue"):
        curve = getattr(state.curves, channel)
        if curve != getattr(baseline.curves, channel):
            name = "ToneCurvePV2012" + ("" if channel == "rgb" else channel.title())
            # Do not turn a densely drawn manual curve into a new model target.
            current[name] = ([round(255 * v) for p in curve.points for v in (p.x, p.y)]
                             if len(curve.points) <= 16 else "custom manual curve")
    if not current and not state.masks and not state.watermarks:
        return instruction
    return (
        f"{instruction}\n\n"
        "This JPEG already shows the current edits. Change only what the user asks for. "
        "Return final target values, not deltas. Omit unchanged controls and preset defaults; "
        "do not recreate local edits globally. For relative JPEG white balance use "
        "IncrementalTemperature and IncrementalTint (-100 to 100, zero = original). "
        "Current non-default global settings: "
        + json.dumps(current, ensure_ascii=False, separators=(",", ":"))
    )
