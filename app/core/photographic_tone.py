"""Photo process: monotonic display-referred tone and hue-safe chroma.

Inputs are rendered sRGB photographs, not scene-linear raw samples. Work on
floating-point planes; quantize once, at the end of the shared renderer.
"""
from __future__ import annotations

from functools import lru_cache

import cv2
import numpy as np

from app.core.editor_state import BasicAdjustments, ColorGrading, HSLColor, LocalAdjustments, ToneCurve


_WEIGHTS = np.array([[0.2126, 0.7152, 0.0722]], np.float32)
_RESOLUTION = 16384
_AXIS = np.linspace(0, 1, _RESOLUTION + 1, dtype=np.float64)


def luma(image: np.ndarray) -> np.ndarray:
    return cv2.transform(image, _WEIGHTS)


def _ramp(start: float, end: float, x: np.ndarray) -> np.ndarray:
    v = np.clip((x - start) / (end - start), 0, 1)
    return v * v * (3 - 2 * v)


def _expose(x: np.ndarray, stops: float) -> np.ndarray:
    if not stops:
        return x
    linear = np.where(x <= 0.04045, x / 12.92, ((x + 0.055) / 1.055) ** 2.4)
    linear *= 2 ** stops
    y = np.where(linear <= 0.0031308, 12.92 * linear, 1.055 * linear ** (1 / 2.4) - 0.055)
    if stops > 0:
        # Linear-light exposure below the knee. A rational shoulder above it
        # matches the incoming slope and maps the brightest input to white.
        # Do NOT clip before Highlights has had a chance to act.
        knee = 0.66 + 0.16 / (1 + 3 * stops)
        over = np.maximum(0, y - knee)
        curvature = (y[-1] - 1) / ((1 - knee) * (y[-1] - knee))
        y = np.minimum(y, knee) + over / (1 + curvature * over)
    return y


def _zone(x: np.ndarray, amount: float, width: float) -> np.ndarray:
    # Each small map is monotone even at +/-100; composing three passes
    # gives a smooth toe, with zero value and slope change at the boundary.
    for _ in range(3):
        distance = np.maximum(1.0 - x / width, 0)
        x = x + (amount / 150.0) * x * distance * distance
    return x


@lru_cache(maxsize=24)
def tone_table(exposure: float, contrast: float, highlights: float, shadows: float,
               whites: float, blacks: float) -> np.ndarray:
    y = _expose(_AXIS, exposure)
    if contrast:
        pivot = 0.46
        slope = 2 ** (contrast / 100 * 1.16)
        # Continuous slope at mid-gray, finite slope at both end stops.
        half = np.where(y < pivot, pivot, 1.0 - pivot)
        distance = np.abs(y - pivot) / half
        y = pivot + (y - pivot) * slope / (1 + (slope - 1) * distance)
    if shadows:
        y = _zone(y, shadows, 0.62)
    if highlights:
        y = 1 - _zone(1 - y, -highlights, 0.61)
    if blacks:
        y = y + (blacks / 100) * 0.115 * (1 - _ramp(0.0, 0.38, y))
    if whites:
        y = y + (whites / 100) * 0.14 * _ramp(0.55, 1.0, y)
    table = np.clip(y, 0.0, 1.0).astype(np.float32)
    table.flags.writeable = False
    return table


def lookup(values: np.ndarray, table: np.ndarray) -> np.ndarray:
    # Nearest on a 14-bit lattice keeps rounding error far below an 8-bit
    # output step without np.interp's full-image float64 copy.
    indices = np.rint(values * _RESOLUTION)
    np.clip(indices, 0, _RESOLUTION, out=indices)
    return table[indices.astype(np.int32)]


def _peak(image: np.ndarray) -> np.ndarray:
    return np.maximum(np.maximum(image[..., 0], image[..., 1]), image[..., 2])


def _fit_chroma(base, target, limit: np.ndarray) -> np.ndarray:
    # Compress only the last part of the available chroma. A hard minimum
    # against the gamut boundary leaves broad flat 255/red or 0/blue areas.
    target = np.asarray(target, dtype=np.float32)
    extra = np.maximum(target - base, 0)
    room = np.maximum(limit - base, 0)
    knee = np.maximum(extra - 0.45 * room, 0)
    return target - knee * (knee / np.maximum(knee + 0.55 * room, 1e-7))


def relight(image: np.ndarray, old: np.ndarray, new: np.ndarray) -> np.ndarray:
    """Move luma without clipping individual channels and changing hue."""
    gain, bias = _coefficients(old, new, _peak(image))
    return cv2.add(cv2.multiply(image, cv2.merge([gain] * 3)), cv2.merge([bias] * 3))


def _coefficients(old, new, peak):
    ratio = new / np.maximum(old, 1e-7)
    # Keep colour relationships in shadows, with gentler chroma growth when
    # opening dark regions. Bright, saturated colours share one gamut limit.
    np.minimum(ratio, 1.0 + 0.68 * (ratio - 1.0), out=ratio)
    upper = (1 - new) / np.maximum(peak - old, 1e-7)
    base = np.minimum(ratio, (1-new) / np.maximum(1-old, 1e-7))
    ratio = _fit_chroma(base, ratio, upper)
    return ratio, new - old * ratio


@lru_cache(maxsize=8)
def _rgb_coefficients(*values: float):
    # A rendered 8-bit photo has only 256 peak values. Tabulate the gamut
    # compression instead of evaluating multiple divisions at every pixel.
    y = np.arange(256, dtype=np.float32)[None, :] / 255
    new = lookup(y, tone_table(*values))
    gain, bias = _coefficients(y, new, y.T)
    gain[:, 0] = gain[:, 1]
    return gain.ravel(), (bias*255).ravel()


def tone_from_rgb8(source: np.ndarray, basic: BasicAdjustments, *, final: bool, checkpoint=None) -> np.ndarray:
    gain, bias = _rgb_coefficients(basic.exposure, basic.contrast, basic.highlights, basic.shadows,
                                   basic.whites, basic.blacks)
    output = np.empty_like(source, dtype=np.uint8 if final else np.float32)
    rows = max(1, 256_000 // source.shape[1])
    for start in range(0, len(source), rows):
        if checkpoint:
            checkpoint()
        strip = source[start:start+rows]
        gray = luma(strip)
        r, g, b = cv2.split(strip)
        peak = cv2.max(cv2.max(r, g), b)
        indices = peak.astype(np.uint16) * 256 + gray
        scaled = cv2.multiply(strip, cv2.merge([gain[indices]] * 3), dtype=cv2.CV_32F)
        block = output[start:start+rows]
        cv2.add(scaled, cv2.merge([bias[indices]] * 3), dst=block, dtype=cv2.CV_8U if final else cv2.CV_32F)
        if not final:
            block *= 1 / 255
            np.clip(block, 0, 1, out=block)
    return output


def tone(image: np.ndarray, basic: BasicAdjustments | LocalAdjustments) -> np.ndarray:
    values = (basic.exposure, basic.contrast, basic.highlights, basic.shadows, basic.whites, basic.blacks)
    if not any(values):
        return image
    old = luma(image)
    return np.clip(relight(image, old, lookup(old, tone_table(*values))), 0, 1)


def sample_curve(curve: ToneCurve, values: np.ndarray) -> np.ndarray:
    """Shape-preserving cubic Hermite curve shared with the control-point UI."""
    x = np.array([p.x for p in curve.points], dtype=np.float64)
    y = np.array([p.y for p in curve.points], dtype=np.float64)
    if len(x) == 2:
        return np.interp(values, x, y)
    h = np.diff(x)
    slope = np.diff(y) / h
    tangent = np.zeros_like(x)
    # Weighted harmonic means handle uneven point spacing. Turning points
    # and flat segments have a zero tangent, avoiding cubic ringing.
    rising = slope[:-1] * slope[1:] > 0
    w1, w2 = 2 * h[1:] + h[:-1], h[1:] + 2 * h[:-1]
    tangent[1:-1][rising] = ((w1 + w2)[rising] /
                             (w1[rising] / slope[:-1][rising] + w2[rising] / slope[1:][rising]))
    tangent[0], tangent[-1] = slope[0], slope[-1]
    i = np.clip(np.searchsorted(x, values, side="right") - 1, 0, len(x) - 2)
    t = np.clip((values - x[i]) / h[i], 0, 1)
    return (y[i] + (y[i+1] - y[i]) * t*t*(3-2*t)
            + h[i] * t*(1-t) * ((1-t)*tangent[i] - t*tangent[i+1]))


def curve_values(values: np.ndarray, curve: ToneCurve) -> np.ndarray:
    if all(point.x == point.y for point in curve.points) and curve.points[0].x == 0 and curve.points[-1].x == 1:
        return values
    table = sample_curve(curve, _AXIS).astype(np.float32)
    return lookup(values, table)


def white_balance(image: np.ndarray, temperature: float, tint: float) -> np.ndarray:
    if not temperature and not tint:
        return image
    # A relative WB correction on an already encoded photograph. Increasing
    # and decreasing by the same amount are reciprocal, not additive RGB offsets.
    t, m = temperature / 100, tint / 100
    gains = np.exp(np.array([0.19*t + 0.055*m, -0.12*m, -0.24*t + 0.055*m], np.float32))
    adjusted = cv2.transform(image, np.diag(gains))
    original_y = luma(image)
    gain = original_y / np.maximum(luma(adjusted), 1e-7)
    gain = np.minimum(gain, 1 / np.maximum(_peak(adjusted), 1e-7))
    corrected = cv2.multiply(adjusted, cv2.merge([gain] * 3))
    # Keep specular whites white rather than painting them yellow or blue.
    weight = _ramp(0.82, 1.0, original_y)
    return corrected + cv2.multiply(image - corrected, cv2.merge([weight] * 3))


def _chroma(image: np.ndarray, factor: np.ndarray | float) -> np.ndarray:
    """Scale colourfulness around a neutral, never around HSV value."""
    if np.isscalar(factor) and factor <= 1:
        # RMS lies closer to perceived brightness than Y' for primary colours.
        neutral = np.sqrt(luma(cv2.multiply(image, image)))
        return cv2.addWeighted(image, factor, cv2.merge([neutral] * 3), 1 - factor, 0)
    # Fit chroma into the gamut as a vector. Clipping each channel separately
    # would shift the hue of sunset highlights and saturated signs.
    gray = luma(image)
    low = np.minimum(np.minimum(image[..., 0], image[..., 1]), image[..., 2])
    limit = np.minimum(gray / np.maximum(gray-low, 1e-7), (1-gray) / np.maximum(_peak(image)-gray, 1e-7))
    scale = _fit_chroma(1, factor, limit)
    if not np.isscalar(factor) and np.min(factor) < 1:
        gray = np.where(factor < 1, np.sqrt(luma(cv2.multiply(image, image))), gray)
    return cv2.add(cv2.multiply(image, cv2.merge([scale] * 3)), cv2.merge([gray * (1 - scale)] * 3))


def saturation(image: np.ndarray, saturation: float, vibrance: float) -> np.ndarray:
    if not saturation and not vibrance:
        return image
    if saturation == -100:
        return _chroma(image, 0.0)
    factor = 1 + saturation / 100
    if vibrance:
        hue, sat, value = cv2.split(cv2.cvtColor(image, cv2.COLOR_RGB2HSV))
        # Protect warm portrait colours and already strong colours. No inferred
        # person/skin mask is involved; this is a smooth hue weighting only.
        distance = np.abs(hue - 28)
        warm = _ramp(0, 1, np.maximum(0, 1 - np.minimum(distance, 360 - distance) / 33))
        strength = (1 - sat) ** 1.5 * _ramp(0.02, 0.20, value)
        if vibrance > 0:
            strength *= 1.5 * (1 - 0.65 * warm)
            strength *= _ramp(0.0, 0.12, 1.0 - value)
        factor = factor * (1 + vibrance / 100 * strength)
    return np.clip(_chroma(image, factor), 0, 1)


_HUE_ANCHORS = np.array([0, 28, 58, 120, 180, 225, 275, 325, 360], dtype=np.float32)


def hsl(image: np.ndarray, adjustments: dict) -> np.ndarray:
    active = {color for color, a in adjustments.items() if a.hue or a.saturation or a.luminance}
    if not active:
        return image
    # A cyclic partition of unity. Adjacent colours meet smoothly and
    # adjustments do not compound or depend on dictionary insertion order.
    angle = np.arange(3601, dtype=np.float32) / 10
    i = np.clip(np.searchsorted(_HUE_ANCHORS, angle, side="right") - 1, 0, 7)
    span = np.diff(_HUE_ANCHORS)[i]
    w = (angle - _HUE_ANCHORS[i]) / span
    w = w*w*(3 - 2*w)
    hue, sat, value = cv2.split(cv2.cvtColor(image, cv2.COLOR_RGB2HSV))
    index = np.rint(hue * 10).astype(np.int32)
    rows = None
    if len(active) <= 3:
        # Only adjacent anchors contribute. A single-colour edit often touches
        # a small part of the photograph. Leave unrelated pixels bit-identical.
        enabled = np.array([color in active for color in HSLColor] + [HSLColor.RED in active])
        support = (enabled[i] & (w < 1)) | (enabled[i+1] & (w > 0))
        selected = support[index] & (sat * value > .008)
        count = np.count_nonzero(selected)
        if not count:
            return image
        if count < image.shape[0] * image.shape[1] * .52:
            rows = np.flatnonzero(selected)
            original = image
            image = original.reshape(-1, 3)[rows][None, ...]
            hue, sat, value, index = (a.ravel()[rows][None, :] for a in (hue, sat, value, index))
    chroma = _ramp(0.008, 0.09, sat * value)

    def field(name: str):
        amounts = np.array([getattr(adjustments[c], name) if c in adjustments else 0
                            for c in HSLColor], np.float32) / 100
        if not np.any(amounts):
            return None
        if name == "hue":
            widths = np.diff(_HUE_ANCHORS)
            amounts *= np.where(amounts >= 0, widths, np.roll(widths, 1)) * 0.48
        entries = np.append(amounts, amounts[0])
        return (entries[i] * (1 - w) + entries[i+1] * w)[index] * chroma

    shift, boost, lift = field("hue"), field("saturation"), field("luminance")
    old = luma(image)
    if shift is not None:
        hue = (hue + shift) % 360
        shifted = cv2.cvtColor(cv2.merge((hue, sat, value)), cv2.COLOR_HSV2RGB)
        image = relight(shifted, luma(shifted), old)
    if boost is not None:
        image = _chroma(image, 1.0 + boost)
    if lift is not None:
        old = luma(image)
        new = old + lift * old * (1 - old) * 0.95
        image = relight(image, old, new)
    image = np.clip(image, 0, 1)
    if rows is not None:
        result = original.copy(order="C")
        result.reshape(-1, 3)[rows] = image[0]
        return result
    return image


def color_grading(image: np.ndarray, grading: ColorGrading) -> np.ndarray:
    wheels = grading.shadows, grading.midtones, grading.highlights
    if not any(w.saturation or w.luminance for w in wheels):
        return image
    level = _AXIS.astype(np.float32)
    center = level + grading.balance / 500
    half = 0.14 + 0.0024 * grading.blending
    shadow = 1 - _ramp(0.33-half, 0.33+half, center)
    highlight = _ramp(0.67-half, 0.67+half, center)
    weights = shadow, np.maximum(0, 1-shadow-highlight), highlight
    offset = np.zeros((len(level), 3), np.float32)
    for wheel, weight in zip(wheels, weights):
        rgb = cv2.cvtColor(np.array([[[wheel.hue % 360, 1, 1]]], np.float32), cv2.COLOR_HSV2RGB)[0, 0]
        tint = rgb - np.dot(rgb, _WEIGHTS[0])
        offset += weight[:, None] * (tint * (wheel.saturation * 0.0028) + wheel.luminance * 0.0015)
    # Preserve the toe and speculars, avoid an additive veil of coloured light.
    offset *= (_ramp(0, 0.21, level) * _ramp(0, 0.21, 1-level))[:, None]
    return np.clip(image + lookup(luma(image), offset), 0, 1)
