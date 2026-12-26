from __future__ import annotations

from dataclasses import dataclass
from math import copysign, expm1, log1p

from app.ai.jarvisart.schemas import JarvisArtNativePlan
from app.ai.jarvisart.support_matrix import PREFERRED_PREVIEW_KEYS, operation_support
from app.ai.schemas import (
    CurveAdjustmentPlan, EditingPlan, GlobalAdjustment, HSLAdjustmentPlan,
    LocalAdjustmentPlan, LocalAdjustmentValues, MaskParameters, MaskRequest,
)
from app.core.editor_state import CurvePoint, EditorState, HSLColor


_MASK_TOOL = {
    "sky": "create_sky_mask", "subject": "create_subject_mask", "semantic": "create_semantic_mask",
    "linear_gradient": "create_linear_gradient", "radial_gradient": "create_radial_gradient",
    "luminance_range": "create_luminance_mask", "color_range": "create_color_range_mask",
}
_CURVE_TOOL = {"rgb": "set_rgb_curve", "red": "set_red_curve", "green": "set_green_curve", "blue": "set_blue_curve"}
_LOCAL_MAP = {
    "LocalExposure2012": "exposure", "LocalContrast2012": "contrast", "LocalHighlights2012": "highlights",
    "LocalShadows2012": "shadows", "LocalWhites2012": "whites", "LocalBlacks2012": "blacks",
    "LocalTemperature": "temperature", "LocalTint": "tint", "LocalSaturation": "saturation",
    "LocalClarity2012": "clarity", "LocalTexture": "texture", "LocalDehaze": "dehaze",
}


@dataclass(frozen=True, slots=True)
class JarvisArtAdaptResult:
    plan: EditingPlan
    unsupported_operations: tuple[str, ...]


class NativeUnitError(ValueError):
    """Safe, user-facing explanation of a mismatched native unit."""


class JarvisArtAdapter:
    def adapt(self, native: JarvisArtNativePlan, *, preview_state: EditorState | None = None) -> JarvisArtAdaptResult:
        """Map the local bridge's rendered JPEG, or a standalone native preset.

        Standalone callers retain the original daylight-based import convention.
        A bridge response targets the supplied preview, including existing edits.
        """
        unsupported = [f"{item.operation}: {item.reason}" for item in native.unsupported_operations]
        globals_: list[GlobalAdjustment] = []
        supplied = {item.parameter for item in native.global_adjustments}
        for item in native.global_adjustments:
            support = operation_support(item.parameter)
            if not support.supported:
                unsupported.append(f"{item.parameter}: {support.reason}")
                continue
            if support.target is None:
                continue
            if PREFERRED_PREVIEW_KEYS.get(item.parameter) in supplied:
                continue
            value = _adapt_native_value(item.parameter, item.value, rendered_preview=preview_state is not None)
            globals_.append(GlobalAdjustment(tool=support.target, value=value))
        hsl: list[HSLAdjustmentPlan] = []
        for item in native.hsl_adjustments:
            # The bridge returns independent keys, whereas adjust_hsl replaces
            # a complete triplet. Only an explicit zero should reset a slider.
            color = HSLColor(item.color)
            values = preview_state.hsl[color].model_dump() if preview_state is not None else {}
            values.update(item.model_dump(exclude={"color"}, exclude_unset=True))
            hsl.append(HSLAdjustmentPlan(color=color, **values))
        curves = [CurveAdjustmentPlan(tool=_CURVE_TOOL[item.channel], points=[CurvePoint(x=point.x / 255, y=point.y / 255) for point in item.points]) for item in native.curves]
        masks: list[MaskRequest] = []
        locals_: list[LocalAdjustmentPlan] = []
        for region in native.local_regions:
            mask = region.mask
            masks.append(MaskRequest(
                tool=_MASK_TOOL[mask.type], ref=mask.ref, name=mask.name,
                semantic_label=mask.semantic_label,
                parameters=MaskParameters.model_validate(mask.parameters), feather=mask.feather, inverted=mask.inverted,
            ))
            values: dict[str, float] = {}
            for item in region.adjustments:
                target = _LOCAL_MAP.get(item.parameter)
                if target is None:
                    unsupported.append(f"{item.parameter}: local Lightroom operation is not supported")
                    continue
                values[target] = item.value
            if values:
                locals_.append(LocalAdjustmentPlan(mask_ref=mask.ref, adjustments=LocalAdjustmentValues.model_validate(values)))
        return JarvisArtAdaptResult(
            EditingPlan(
                summary=native.summary, reasoning_summary=native.reasoning_summary,
                global_adjustments=globals_, hsl_adjustments=hsl, curve_adjustments=curves,
                requested_masks=masks, local_adjustments=locals_, confidence=native.confidence,
                needs_reinspection=False,
            ),
            tuple(dict.fromkeys(unsupported)),
        )


def _adapt_native_value(parameter: str, value: float, *, rendered_preview: bool) -> float:
    """Convert native Lightroom units only where the application uses another unit."""
    # Smooth fits to JarvisArt's relative/absolute unit convention (see
    # lrc_scripts/clients/agent_to_lightroom/utils/lua2lrt.py), independent of
    # the camera. Explicit Incremental* targets already use JPEG slider units.
    if rendered_preview and parameter == "Temperature":
        if not 2000 <= value <= 50000:
            raise NativeUnitError("Temperature 应为 2000–50000 K；相对色温请使用 IncrementalTemperature。")
        # Reciprocal-temperature response centred at 5000 K. The correction
        # keeps the warm end usable instead of clipping everything at 8000 K.
        x = (value - 5000.0) / (value + 1000.0)
        return round(100 * (x + 0.043 * (x * (1.0 + x)) ** 2))
    if rendered_preview and parameter == "Tint":
        if not -150 <= value <= 150:
            raise NativeUnitError("Tint 应在 -150 到 150 之间；相对色调请使用 IncrementalTint。")
        # Asymmetric log response through relative zero near native Tint 9.
        delta = value - 9.0
        extent, bend = (159.0, 1.15) if delta < 0 else (141.0, 0.88)
        position = log1p(abs(delta) / extent * expm1(bend)) / bend
        return round(copysign(100 * position, delta))
    if parameter == "Temperature":
        # Lightroom supplies Kelvin while the editor's established manual
        # control is a relative -100..100 temperature shift around daylight.
        return max(-100.0, min(100.0, (value - 5500.0) / 25.0))
    if parameter == "Tint":
        return max(-100.0, min(100.0, value))
    return value
