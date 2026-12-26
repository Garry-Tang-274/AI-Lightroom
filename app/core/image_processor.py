from __future__ import annotations

import cv2
import numpy as np

from app.core import photographic_detail, photographic_tone as photo
from app.core.editor_state import (
    DetailAdjustments,
    EditorState,
    EffectsAdjustments,
    HSLColor,
    LocalAdjustments,
    OpticsAdjustments,
    ToneCurve,
    TransformSettings,
)
from app.core.masks import generate_mask
from app.core.watermarks import composite_watermarks


_HSL_CENTERS = {
    HSLColor.RED: 0.0,
    HSLColor.ORANGE: 28.0,
    HSLColor.YELLOW: 58.0,
    HSLColor.GREEN: 120.0,
    HSLColor.AQUA: 180.0,
    HSLColor.BLUE: 225.0,
    HSLColor.PURPLE: 275.0,
    HSLColor.MAGENTA: 325.0,
}
_LUMINANCE_WEIGHTS = np.array([[0.2126, 0.7152, 0.0722]], dtype=np.float32)


def _continue() -> None:
    """Exports and AI transactions always finish their render."""


def render_image(source: np.ndarray, state: EditorState, *, checkpoint=_continue) -> np.ndarray:
    """Render an RGB uint8 source deterministically from a complete edit state."""
    if source.dtype != np.uint8 or source.ndim != 3 or source.shape[2] != 3:
        raise ValueError("source must be an RGB uint8 image")
    if not source.shape[0] or not source.shape[1]:
        raise ValueError("source must not be empty")
    if state.is_pristine():
        return source.copy()

    # Mask positions are normalized in the current, geometrically transformed
    # canvas. Analyze that same ungraded canvas for both masks and overlays.
    mask_source = prepare_mask_source(source, state)
    checkpoint()
    basic = state.basic
    # The two-dimensional coefficient table applies only before any
    # floating-point colour work. Strong lifts need sub-code shadow precision.
    use_table = (not state.classic and not basic.temperature and not basic.tint
                 and state.calibration == type(state.calibration)()
                 and -1.5 <= basic.exposure <= 1.5 and basic.shadows <= 65
                 and any((basic.exposure, basic.contrast, basic.highlights, basic.shadows, basic.whites, basic.blacks)))
    if use_table:
        only_tone = state == EditorState(basic=basic, transform=state.transform) and not any((
            basic.saturation, basic.vibrance, basic.clarity, basic.texture, basic.dehaze,
            basic.sharpen, basic.vignette,
        ))
        image = photo.tone_from_rgb8(mask_source, basic, final=only_tone, checkpoint=checkpoint)
        if only_tone:
            return image
    else:
        image = _calibrate_primaries(mask_source.astype(np.float32) / 255.0, state)
    if state.classic:
        image = _classic_develop(image, state)
    else:
        image = _develop(image, basic, state, toned=use_table, checkpoint=checkpoint)
        checkpoint()
        image = _reduce_noise(image, state.detail)
        checkpoint()
        image = photographic_detail.local_contrast(image, basic.clarity, basic.texture, basic.dehaze)
        checkpoint()
        image = photographic_detail.sharpen(image, basic.sharpen, state.detail)
    checkpoint()
    image = _defringe(image, state.optics)
    image = _vignette(image, basic.vignette, state.effects, classic=state.classic)
    image = _grain(image, state.effects)
    for layer in state.masks:
        if not layer.enabled or layer.opacity <= 0:
            continue
        if not any(layer.adjustments.model_dump().values()):
            continue
        checkpoint()
        mask = generate_mask(mask_source, layer, legacy=state.classic)[..., None]
        if not np.any(mask):
            continue
        checkpoint()
        adjusted = _apply_local_adjustments(image, layer.adjustments, classic=state.classic, checkpoint=checkpoint)
        image = image * (1.0 - mask) + adjusted * mask
    # Reuse the private working buffer at export resolution.
    np.multiply(image, 255.0, out=image)
    np.rint(image, out=image)
    np.clip(image, 0, 255, out=image)
    return composite_watermarks(image.astype(np.uint8), state.watermarks)


def _develop(image, basic, state: EditorState | None = None, *, toned: bool = False,
             checkpoint=_continue) -> np.ndarray:
    # Only point operations are striped. Geometry, masks and neighbourhood
    # filters always see the full frame, so there are no edge seams.
    output = image if state is not None else np.empty_like(image)
    rows = max(1, 384_000 // image.shape[1])
    for start in range(0, len(image), rows):
        checkpoint()
        strip = image[start:start+rows]
        if not toned:
            strip = photo.white_balance(strip, basic.temperature, basic.tint)
            strip = photo.tone(strip, basic)
        strip = photo.saturation(strip, basic.saturation, basic.vibrance)
        if state is not None:
            strip = photo.hsl(strip, state.hsl)
            strip = photo.color_grading(strip, state.color_grading)
            strip = photo.curve_values(strip, state.curves.rgb)
            for channel, curve in enumerate((state.curves.red, state.curves.green, state.curves.blue)):
                if not _curve_is_identity(curve):
                    strip[..., channel] = photo.curve_values(strip[..., channel], curve)
            strip = photo.saturation(strip, state.effects.curve_refine_saturation, 0.0)
        output[start:start+rows] = strip
    return output


def _classic_develop(image: np.ndarray, state: EditorState) -> np.ndarray:
    """Preserve the rendering order and equations of pre-1.3 edits."""
    basic = state.basic
    image = _white_balance(image, basic.temperature, basic.tint)
    image = _exposure(image, basic.exposure)
    image = _tone(
        image,
        basic.contrast,
        basic.highlights,
        basic.shadows,
        basic.whites,
        basic.blacks,
    )
    image = _saturation(image, basic.saturation, basic.vibrance)
    image = _hsl(image, state)
    image = _color_grading(image, state)
    image = _curve(image, state.curves.rgb)
    for channel, curve in enumerate((state.curves.red, state.curves.green, state.curves.blue)):
        image[..., channel] = _curve_values(image[..., channel], curve)
    image = _saturation(image, state.effects.curve_refine_saturation, 0.0)
    image = _local_contrast(image, basic.clarity, basic.texture, basic.dehaze)
    image = _reduce_noise(image, state.detail)
    return _sharpen(image, basic.sharpen, state.detail)


def prepare_mask_source(source: np.ndarray, state: EditorState) -> np.ndarray:
    """Return the ungraded canvas used by mask analysis and UI overlays.

    Geometric controls change the canvas before masks; brush/gradient
    coordinates therefore match the visible photograph, including after a
    rotation or perspective correction. The original source is never edited.
    """
    return _transform_geometry(source, state.transform)


def sample_neutral(source: np.ndarray, state: EditorState, x: float, y: float) -> tuple[float, float]:
    """Solve for absolute WB sliders at a normalized, pre-grade gray sample.

    Use the same transformed canvas and primary calibration as the renderer.
    Sampling twice must not stack a second correction on the first one.
    """
    if not (0 <= x <= 1 and 0 <= y <= 1):
        raise ValueError("请在照片内选择中性灰。")
    pixels = prepare_mask_source(source, state)
    height, width = pixels.shape[:2]
    col, row = round(x * (width - 1)), round(y * (height - 1))
    radius = max(2, round(min(height, width) * .004))
    patch = pixels[max(0, row-radius):row+radius+1, max(0, col-radius):col+radius+1]
    rgb = _calibrate_primaries(patch.astype(np.float32) / 255, state)
    r, g, b = np.median(rgb, axis=(0, 1)).astype(float)
    if min(r, g, b) < .08 or max(r, g, b) > .96 or .2126*r + .7152*g + .0722*b > .82:
        raise ValueError("取样太暗或太亮，请改选有细节的中性灰。")
    if state.classic:
        t, m = np.linalg.solve([[.16*r, .05*r+.09*g], [-.16*b, .05*b+.09*g]], [g-r, g-b])
    else:
        t = np.log(b / r) / .43
        m = (np.log(g / r) - .19*t) / .175
    if max(abs(t), abs(m)) > 1:
        raise ValueError("该处颜色太浓，请改选白墙、灰卡等中性区域。")
    return round(t * 100), round(m * 100)


def _apply_local_adjustments(image: np.ndarray, local: LocalAdjustments, *, classic: bool = False,
                             checkpoint=_continue) -> np.ndarray:
    if not classic:
        adjusted = _develop(image, local, checkpoint=checkpoint)
        adjusted = photographic_detail.local_contrast(adjusted, local.clarity, local.texture, local.dehaze)
        return photographic_detail.sharpen(adjusted, local.sharpen)
    adjusted = _white_balance(image, local.temperature, local.tint)
    adjusted = _exposure(adjusted, local.exposure)
    adjusted = _tone(
        adjusted,
        local.contrast,
        local.highlights,
        local.shadows,
        local.whites,
        local.blacks,
    )
    adjusted = _saturation(adjusted, local.saturation, local.vibrance)
    adjusted = _local_contrast(adjusted, local.clarity, local.texture, local.dehaze)
    adjusted = _sharpen(adjusted, local.sharpen)
    return adjusted


def _srgb_to_linear(image: np.ndarray) -> np.ndarray:
    return np.where(image <= 0.04045, image / 12.92, ((image + 0.055) / 1.055) ** 2.4)


def _linear_to_srgb(image: np.ndarray) -> np.ndarray:
    image = np.clip(image, 0.0, 1.0)
    return np.where(image <= 0.0031308, image * 12.92, 1.055 * image ** (1 / 2.4) - 0.055)


def _luminance(image: np.ndarray) -> np.ndarray:
    # A single native pass avoids three strided channel temporaries. This is
    # the same float32 weighted sum, not an 8-bit color conversion.
    return cv2.transform(image, _LUMINANCE_WEIGHTS)


def _white_balance(image: np.ndarray, temperature: float, tint: float) -> np.ndarray:
    if temperature == 0 and tint == 0:
        return image
    temp = temperature / 100.0
    tint_value = tint / 100.0
    gains = np.array(
        [1.0 + 0.16 * temp + 0.05 * tint_value, 1.0 - 0.09 * tint_value, 1.0 - 0.16 * temp + 0.05 * tint_value],
        dtype=np.float32,
    )
    balanced = image * gains
    old_luma = _luminance(image)[..., None]
    new_luma = np.maximum(_luminance(balanced)[..., None], 1e-5)
    return np.clip(balanced * (old_luma / new_luma), 0.0, 1.0)


def _exposure(image: np.ndarray, exposure: float) -> np.ndarray:
    if exposure == 0:
        return image
    factor = 2.0**exposure
    # In the power-law region, sRGB decode -> multiply -> encode simplifies
    # exactly to an affine expression. Evaluate powers only for dark pixels
    # crossing the linear toe, rather than twice over the entire photograph.
    output = (image + 0.055) * factor ** (1.0 / 2.4) - 0.055
    if factor >= 1.0:
        toe = image <= 0.04045
        values = image[toe] * factor
        output[toe] = np.where(
            values <= 0.0031308 * 12.92,
            values,
            1.055 * (values / 12.92) ** (1.0 / 2.4) - 0.055,
        )
    else:
        threshold = 1.055 * (0.0031308 / factor) ** (1.0 / 2.4) - 0.055
        toe = image <= threshold
        values = image[toe]
        output[toe] = np.where(
            values <= 0.04045,
            values * factor,
            ((values + 0.055) / 1.055) ** 2.4 * factor * 12.92,
        )
    return np.clip(output, 0.0, 1.0)


def _tone(
    image: np.ndarray,
    contrast: float,
    highlights: float,
    shadows: float,
    whites: float,
    blacks: float,
) -> np.ndarray:
    if not any((contrast, highlights, shadows, whites, blacks)):
        return image
    if contrast:
        strength = contrast / 100.0
        slope = 2.0 ** (strength * 1.35)
        image = 0.5 + (image - 0.5) * slope

    if not any((highlights, shadows, whites, blacks)):
        return np.clip(image, 0.0, 1.0)

    luma = _luminance(np.clip(image, 0, 1))
    delta = np.zeros_like(luma)
    if highlights:
        weight = _smoothstep(0.42, 1.0, luma)
        direction_room = (1.0 - luma) if highlights > 0 else luma
        delta += (highlights / 100.0) * 0.42 * weight * direction_room
    if shadows:
        weight = 1.0 - _smoothstep(0.0, 0.58, luma)
        direction_room = (1.0 - luma) if shadows > 0 else luma
        delta += (shadows / 100.0) * 0.52 * weight * direction_room
    if whites:
        weight = _smoothstep(0.68, 1.0, luma)
        direction_room = (1.0 - luma) if whites > 0 else luma
        delta += (whites / 100.0) * 0.35 * weight * direction_room
    if blacks:
        weight = 1.0 - _smoothstep(0.0, 0.32, luma)
        direction_room = (1.0 - luma) if blacks > 0 else luma
        delta += (blacks / 100.0) * 0.35 * weight * direction_room

    if np.any(delta):
        ratio = (luma + delta) / np.maximum(luma, 1e-4)
        image = image * ratio[..., None]
        near_black = luma < 1e-4
        if np.any(near_black):
            image[near_black] = np.maximum(delta[near_black, None], 0)
    return np.clip(image, 0.0, 1.0)


def _smoothstep(edge0: float, edge1: float, values: np.ndarray) -> np.ndarray:
    x = np.subtract(values, edge0)
    np.divide(x, max(edge1 - edge0, 1e-6), out=x)
    np.clip(x, 0.0, 1.0, out=x)
    factor = 3.0 - 2.0 * x
    np.square(x, out=x)
    np.multiply(x, factor, out=x)
    return x


def _saturation(image: np.ndarray, saturation: float, vibrance: float) -> np.ndarray:
    if saturation == 0 and vibrance == 0:
        return image
    hsv = cv2.cvtColor(np.clip(image, 0, 1), cv2.COLOR_RGB2HSV)
    current = hsv[..., 1]
    if saturation:
        # HSV assigns an arbitrary hue (red) to gray pixels. Increasing
        # saturation must strengthen existing chroma, not invent red chroma.
        current *= 1.0 + saturation / 100.0
        current = np.clip(current, 0.0, 1.0)
    if vibrance:
        selective = (1.0 - current) ** 1.5
        if vibrance >= 0:
            current += current * (1.0 - current) * selective * (vibrance / 100.0) * 1.7
        else:
            current *= 1.0 + (vibrance / 100.0) * selective * 0.75
    hsv[..., 1] = np.clip(current, 0.0, 1.0)
    return cv2.cvtColor(hsv, cv2.COLOR_HSV2RGB)


def _hsl(image: np.ndarray, state: EditorState) -> np.ndarray:
    if all(values.hue == values.saturation == values.luminance == 0 for values in state.hsl.values()):
        return image
    # Contiguous planes avoid repeated strided writes while adjusting multiple
    # color ranges. Keep the original hue for all range-selection weights.
    hue, saturation, value = cv2.split(cv2.cvtColor(np.clip(image, 0, 1), cv2.COLOR_RGB2HSV))
    hue_original = hue.copy()
    chroma_weight = _smoothstep(0.01, 0.12, saturation)
    for color, adjustment in state.hsl.items():
        if adjustment.hue == adjustment.saturation == adjustment.luminance == 0:
            continue
        center = _HSL_CENTERS[color]
        distance = np.abs(hue_original - center)
        np.minimum(distance, 360.0 - distance, out=distance)
        weight = np.clip(1.0 - distance / 48.0, 0.0, 1.0)
        weight = weight * weight * (3.0 - 2.0 * weight) * chroma_weight
        if adjustment.hue:
            hue += weight * adjustment.hue * 0.35
            np.remainder(hue, 360.0, out=hue)
        if adjustment.saturation:
            amount = adjustment.saturation / 100.0
            target_delta = (1.0 - saturation) * amount if amount > 0 else saturation * amount
            saturation += weight * target_delta
        if adjustment.luminance:
            amount = adjustment.luminance / 100.0
            room = (1.0 - value) if amount > 0 else value
            value += weight * room * amount * 0.65
    np.clip(saturation, 0.0, 1.0, out=saturation)
    np.clip(value, 0.0, 1.0, out=value)
    return cv2.cvtColor(cv2.merge((hue, saturation, value)), cv2.COLOR_HSV2RGB)


def _color_grading(image: np.ndarray, state: EditorState) -> np.ndarray:
    grading = state.color_grading
    if all(wheel.saturation == 0 and wheel.luminance == 0 for wheel in (grading.shadows, grading.midtones, grading.highlights)):
        return image
    luma = _luminance(image)
    balance = grading.balance / 500.0
    # At the default 50 the original transition is retained. Lower blending
    # separates tonal ranges; higher blending lets the wheels overlap more.
    half_width = 0.215 * (0.5 + grading.blending / 100.0)
    shadow_weight = 1.0 - _smoothstep(0.335 + balance - half_width, 0.335 + balance + half_width, luma)
    highlight_weight = _smoothstep(0.665 + balance - half_width, 0.665 + balance + half_width, luma)
    mid_weight = np.clip(1.0 - shadow_weight - highlight_weight, 0.0, 1.0)
    output = image.copy()
    for wheel, weight in (
        (grading.shadows, shadow_weight),
        (grading.midtones, mid_weight),
        (grading.highlights, highlight_weight),
    ):
        if wheel.saturation:
            hsv_color = np.array([[[wheel.hue, wheel.saturation / 100.0, 1.0]]], dtype=np.float32)
            color = cv2.cvtColor(hsv_color, cv2.COLOR_HSV2RGB)[0, 0]
            output = output * (1.0 - weight[..., None] * wheel.saturation / 500.0) + color * weight[..., None] * wheel.saturation / 500.0
        if wheel.luminance:
            output += weight[..., None] * (wheel.luminance / 100.0) * 0.12
    return np.clip(output, 0.0, 1.0)


def _curve(image: np.ndarray, curve: ToneCurve) -> np.ndarray:
    if _curve_is_identity(curve):
        return image
    return _curve_values(image, curve)


def _curve_values(values: np.ndarray, curve: ToneCurve) -> np.ndarray:
    if _curve_is_identity(curve):
        return values
    xs = np.asarray([point.x for point in curve.points], dtype=np.float32)
    ys = np.asarray([point.y for point in curve.points], dtype=np.float32)
    return np.interp(np.clip(values, 0, 1), xs, ys).astype(np.float32)


def _curve_is_identity(curve: ToneCurve) -> bool:
    return len(curve.points) == 2 and curve.points[0].x == curve.points[0].y == 0 and curve.points[1].x == curve.points[1].y == 1


def _local_contrast(image: np.ndarray, clarity: float, texture: float, dehaze: float) -> np.ndarray:
    if not any((clarity, texture, dehaze)):
        return image
    output = image
    if texture:
        fine = cv2.GaussianBlur(output, (0, 0), 1.0)
        output = output + (output - fine) * (texture / 100.0) * 0.55
    if clarity:
        luma = _luminance(np.clip(output, 0, 1))
        radius = max(3.0, min(output.shape[:2]) / 90.0)
        base = cv2.GaussianBlur(luma, (0, 0), radius)
        detail = (luma - base) * (clarity / 100.0) * 0.9
        weight = 1.0 - np.abs(luma - 0.5) * 1.4
        # A local adjustment may receive the shared, unmodified image. Never
        # mutate it before the mask has been applied.
        output = output + (detail * np.clip(weight, 0.0, 1.0))[..., None]
    if dehaze:
        amount = dehaze / 100.0
        luma = _luminance(np.clip(output, 0, 1))
        low_frequency = cv2.GaussianBlur(luma, (0, 0), max(5.0, min(output.shape[:2]) / 45.0))
        output = (output - low_frequency[..., None] * amount * 0.16) * (1.0 + amount * 0.22)
    return np.clip(output, 0.0, 1.0)


def _sharpen(image: np.ndarray, sharpen: float, detail_settings: DetailAdjustments | None = None) -> np.ndarray:
    if sharpen <= 0:
        return image
    settings = detail_settings or DetailAdjustments()
    blurred = cv2.GaussianBlur(image, (0, 0), settings.sharpen_radius)
    detail = image - blurred
    luma_detail = np.abs(_luminance(detail))
    threshold = 0.010 - settings.sharpen_detail / 100.0 * 0.008
    mask = _smoothstep(threshold, threshold * 4.0, luma_detail)[..., None]
    if settings.sharpen_masking:
        luma = _luminance(image)
        edge = np.abs(luma - cv2.GaussianBlur(luma, (0, 0), 1.2))
        edge_mask = _smoothstep(0.004 + settings.sharpen_masking / 100.0 * 0.030, 0.10, edge)[..., None]
        mask *= edge_mask
    amount = 0.65 + settings.sharpen_detail / 100.0 * 0.95
    return np.clip(image + detail * mask * (sharpen / 100.0) * amount, 0.0, 1.0)


def _vignette(image: np.ndarray, vignette: float, effects: EffectsAdjustments | None = None,
              *, classic: bool = False) -> np.ndarray:
    if vignette == 0:
        return image
    settings = effects or EffectsAdjustments()
    height, width = image.shape[:2]
    y = np.linspace(-1.0, 1.0, height, dtype=np.float32)[:, None]
    x = np.linspace(-1.0, 1.0, width, dtype=np.float32)[None, :]
    # x and y are already normalized independently to their frame edges.
    aspect = width / max(height, 1) if classic else 1.0
    roundness = settings.vignette_roundness / 100.0
    x_scale = 1.0 + roundness * 0.35
    y_scale = 1.0 - roundness * 0.35
    radius = np.sqrt((x / max(x_scale, 0.2)) ** 2 + (y * aspect / max(y_scale, 0.2)) ** 2)
    start = 0.12 + settings.vignette_midpoint / 100.0 * 0.65
    end = start + 0.06 + settings.vignette_feather / 100.0 * 0.75
    if not classic:
        end += 0.40
    edge = _smoothstep(start, end, radius)
    amount = vignette / 100.0
    if amount < 0:
        factor = 1.0 + amount * 0.65 * edge
        style_highlight_protection = 30.0 if settings.vignette_style == 1 else 0.0
        if settings.vignette_highlights or style_highlight_protection:
            highlight_protection = _smoothstep(0.55, 1.0, _luminance(image))
            protection = max(settings.vignette_highlights, style_highlight_protection)
            factor = factor + (1.0 - factor) * highlight_protection * protection / 100.0
        if settings.vignette_style == 2:
            # Color Priority keeps edge saturation from collapsing under a
            # dark vignette, approximating Lightroom's color-priority style.
            hsv = cv2.cvtColor(np.clip(image, 0, 1), cv2.COLOR_RGB2HSV)
            hsv[..., 1] *= 1.0 + edge * 0.08
            image = cv2.cvtColor(hsv, cv2.COLOR_HSV2RGB)
        return np.clip(image * factor[..., None], 0.0, 1.0)
    return np.clip(image + (1.0 - image) * (amount * 0.45 * edge[..., None]), 0.0, 1.0)


def _reduce_noise(image: np.ndarray, settings: DetailAdjustments) -> np.ndarray:
    if settings.luminance_noise_reduction <= 0 and settings.color_noise_reduction <= 0:
        return image
    lab = cv2.cvtColor(np.clip(image, 0, 1), cv2.COLOR_RGB2LAB)
    if settings.color_noise_reduction > 0:
        sigma = 0.5 + settings.color_noise_reduction / 100.0 * 2.0
        blurred_a = cv2.GaussianBlur(lab[..., 1], (0, 0), sigma)
        blurred_b = cv2.GaussianBlur(lab[..., 2], (0, 0), sigma)
        strength = settings.color_noise_reduction / 100.0 * (0.45 + settings.color_noise_reduction_smoothness / 200.0)
        color_detail = np.hypot(lab[..., 1] - blurred_a, lab[..., 2] - blurred_b)
        strength = strength * (1.0 - _smoothstep(2.0, 12.0, color_detail) * settings.color_noise_reduction_detail / 100.0)
        lab[..., 1] = lab[..., 1] * (1.0 - strength) + blurred_a * strength
        lab[..., 2] = lab[..., 2] * (1.0 - strength) + blurred_b * strength
    if settings.luminance_noise_reduction > 0:
        sigma = 0.5 + settings.luminance_noise_reduction / 100.0 * 2.8
        base = cv2.GaussianBlur(lab[..., 0], (0, 0), sigma)
        strength = settings.luminance_noise_reduction / 100.0 * (0.35 + (100.0 - settings.luminance_noise_reduction_detail) / 220.0)
        detail_keep = settings.luminance_noise_reduction_contrast / 100.0 * 0.30
        luma = lab[..., 0]
        smoothed = luma * (1.0 - strength) + base * strength
        lab[..., 0] = smoothed + (luma - base) * detail_keep
    return np.clip(cv2.cvtColor(lab, cv2.COLOR_LAB2RGB), 0.0, 1.0)


def _grain(image: np.ndarray, effects: EffectsAdjustments) -> np.ndarray:
    if effects.grain_amount <= 0:
        return image
    height, width = image.shape[:2]
    seed = int(width * 1000003 + height * 9176 + effects.grain_amount * 31 + effects.grain_size * 7 + effects.grain_roughness)
    noise = np.random.default_rng(seed).normal(0.0, 1.0, (height, width)).astype(np.float32)
    sigma = max(0.15, effects.grain_size / 100.0 * 1.5)
    noise = cv2.GaussianBlur(noise, (0, 0), sigma)
    noise /= max(float(np.std(noise)), 1e-5)
    rough = 0.35 + effects.grain_roughness / 100.0 * 0.65
    luma = _luminance(image)
    tonal_weight = 0.55 + (1.0 - luma) * 0.45
    amount = effects.grain_amount / 100.0 * 0.075 * rough
    return np.clip(image + noise[..., None] * tonal_weight[..., None] * amount, 0.0, 1.0)


def _defringe(image: np.ndarray, optics: OpticsAdjustments) -> np.ndarray:
    if (
        not optics.remove_chromatic_aberration
        and optics.defringe_purple_amount <= 0
        and optics.defringe_green_amount <= 0
    ):
        return image
    hsv = cv2.cvtColor(np.clip(image, 0, 1), cv2.COLOR_RGB2HSV)

    brightness = hsv[..., 2]
    edge = np.abs(brightness - cv2.GaussianBlur(brightness, (0, 0), 1.0))
    edge_weight = _smoothstep(0.008, 0.080, edge)

    def desaturate_range(amount: float, low_hue: float, high_hue: float) -> None:
        if amount <= 0:
            return
        hue = hsv[..., 0]
        if low_hue <= high_hue:
            hue_mask = (hue >= low_hue) & (hue <= high_hue)
        else:
            hue_mask = (hue >= low_hue) | (hue <= high_hue)
        factor = 1.0 - amount / 100.0 * (0.65 if optics.remove_chromatic_aberration else 0.45)
        hsv[..., 1][hue_mask] *= 1.0 - (1.0 - factor) * edge_weight[hue_mask]

    # The controls are normalized ranges *within* purple / green, not whole
    # hue-wheel degrees. Automatic CA is a conservative edge-fringe reduction.
    auto_amount = 25.0 if optics.remove_chromatic_aberration else 0.0
    desaturate_range(max(auto_amount, optics.defringe_purple_amount),
                     (240 + optics.defringe_purple_hue_low * 1.2) % 360,
                     (240 + optics.defringe_purple_hue_high * 1.2) % 360)
    desaturate_range(max(auto_amount, optics.defringe_green_amount),
                     40 + optics.defringe_green_hue_low * 1.2,
                     40 + optics.defringe_green_hue_high * 1.2)
    return cv2.cvtColor(hsv, cv2.COLOR_HSV2RGB)


def _transform_geometry(image: np.ndarray, transform: TransformSettings) -> np.ndarray:
    if transform == TransformSettings():
        return image
    height, width = image.shape[:2]
    horizontal = transform.horizontal / 100.0 * width * 0.18
    vertical = transform.vertical / 100.0 * height * 0.18
    src = np.float32([[0, 0], [width - 1, 0], [width - 1, height - 1], [0, height - 1]])
    dst = np.float32([
        [horizontal, vertical], [width - 1 - horizontal, -vertical],
        [width - 1 + horizontal, height - 1 + vertical], [-horizontal, height - 1 - vertical],
    ])
    matrix = cv2.getPerspectiveTransform(src, dst)
    center = ((width - 1) / 2.0, (height - 1) / 2.0)
    rotation = cv2.getRotationMatrix2D(center, transform.rotate, transform.scale / 100.0)
    rotation[0, 0] *= 1.0 + transform.aspect / 100.0 * 0.18
    rotation[0, 1] *= 1.0 + transform.aspect / 100.0 * 0.18
    rotation[0, 2] = center[0] - rotation[0, 0] * center[0] - rotation[0, 1] * center[1]
    rotation[0, 2] += transform.offset_x / 100.0 * width * 0.20
    rotation[1, 2] += transform.offset_y / 100.0 * height * 0.20
    # Compose the transforms, so detail is resampled once rather than twice.
    combined = np.vstack((rotation, [0.0, 0.0, 1.0])) @ matrix
    return cv2.warpPerspective(image, combined, (width, height), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)


def _calibrate_primaries(image: np.ndarray, state: EditorState) -> np.ndarray:
    calibration = state.calibration
    if calibration == type(calibration)():
        return image
    hsv = cv2.cvtColor(np.clip(image, 0, 1), cv2.COLOR_RGB2HSV)
    chroma_weight = _smoothstep(0.01, 0.12, hsv[..., 1])
    for center, hue_adjustment, saturation_adjustment in (
        (0.0, calibration.red_primary_hue, calibration.red_primary_saturation),
        (120.0, calibration.green_primary_hue, calibration.green_primary_saturation),
        (240.0, calibration.blue_primary_hue, calibration.blue_primary_saturation),
    ):
        distance = np.abs((hsv[..., 0] - center + 180.0) % 360.0 - 180.0)
        weight = np.clip(1.0 - distance / 70.0, 0.0, 1.0)
        weight = weight * weight * (3.0 - 2.0 * weight) * chroma_weight
        hsv[..., 0] = (hsv[..., 0] + weight * hue_adjustment * 0.22) % 360.0
        if saturation_adjustment:
            current = hsv[..., 1]
            delta = (1.0 - current) * (saturation_adjustment / 100.0) if saturation_adjustment > 0 else current * (saturation_adjustment / 100.0)
            hsv[..., 1] += weight * delta
    hsv[..., 1] = np.clip(hsv[..., 1], 0.0, 1.0)
    return cv2.cvtColor(hsv, cv2.COLOR_HSV2RGB)
