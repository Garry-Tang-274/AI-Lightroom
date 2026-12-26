"""Luminance-only detail controls for the photographic rendering process."""
from __future__ import annotations

import cv2
import numpy as np

from app.core.editor_state import DetailAdjustments


_LUMA = np.array([[0.2126, 0.7152, 0.0722]], dtype=np.float32)


def _apply_shift(image: np.ndarray, delta: np.ndarray) -> np.ndarray:
    """Keep R-G and G-B constant, including near the edge of the RGB gamut."""
    output = np.empty(image.shape, np.float32)
    # Bound the scratch space when splitting/merging full-size export data.
    rows = min(len(image), max(1, 65_536 // image.shape[1]))
    scratch = np.empty((4, rows, image.shape[1]), np.float32)
    for start in range(0, len(image), rows):
        band = slice(start, start + rows)
        shift = delta[band]
        a, b, c, bound = scratch[:, :len(shift)]
        red, green, blue = cv2.split(image[band], (a, b, c))
        cv2.min(red, green, dst=bound)
        cv2.min(bound, blue, dst=bound)
        np.negative(bound, out=bound)
        np.maximum(shift, bound, out=shift)
        cv2.max(red, green, dst=bound)
        cv2.max(bound, blue, dst=bound)
        np.subtract(1.0, bound, out=bound)
        np.minimum(shift, bound, out=shift)
        red += shift
        green += shift
        blue += shift
        cv2.merge((red, green, blue), dst=output[band])
    return output


def _limit_edges(y: np.ndarray, delta: np.ndarray, radius: int, slack: float) -> None:
    # Let a soft edge steepen, but not grow a bright or dark contour. Allow a
    # little extra room for genuine texture at isolated peaks and troughs.
    footprint = np.ones((2 * radius + 1,) * 2, np.uint8)
    bound = cv2.erode(y, footprint)
    bound -= y
    bound -= slack
    np.maximum(delta, bound, out=delta)
    cv2.dilate(y, footprint, dst=bound)
    bound -= y
    bound += slack
    np.minimum(delta, bound, out=delta)


def _clarity(y: np.ndarray, strength: float) -> np.ndarray:
    # Self-guided filtering, averaged across overlapping windows. A broad,
    # high-contrast boundary is part of the base, not something to sharpen.
    # Prefilter the fine band so clarity does not sharpen noise a second time.
    radius = max(5, round(min(y.shape) / 90))
    size = (radius * 2 + 1,) * 2
    smooth = cv2.GaussianBlur(y, (0, 0), min(2.0, 0.75 + radius * 0.045))
    mean = cv2.blur(smooth, size)
    variance = cv2.sqrBoxFilter(smooth, cv2.CV_32F, size)
    detail = cv2.multiply(mean, mean)
    variance -= detail
    eps = 0.055**2
    variance += eps
    weight = cv2.divide(eps, variance, dst=variance)
    mean *= weight
    cv2.blur(weight, size, dst=detail)
    detail *= smooth
    detail -= cv2.blur(mean, size, dst=weight)
    if strength > 0:
        np.abs(detail, out=weight)
        weight *= 125.0
        np.minimum(weight, 1.0, out=weight)
        detail *= weight
    cv2.absdiff(y, 0.5, dst=weight)
    weight *= -1.5
    weight += 1.0
    detail *= weight
    detail *= strength * 1.15
    return detail


def _texture(y: np.ndarray, strength: float) -> np.ndarray:
    # A band-pass rather than an unsharp mask: the finest sensor noise and
    # broad tonal gradients are both outside the target band.
    detail = cv2.GaussianBlur(y, (0, 0), 0.56)
    detail -= cv2.GaussianBlur(y, (0, 0), 1.8)
    magnitude = np.abs(detail)
    # Gate sub-code-value differences and roll off very strong boundaries.
    if strength > 0:
        gate = magnitude - 0.0035
        gate *= 100.0
        np.clip(gate, 0.0, 1.0, out=gate)
        detail *= gate
    magnitude /= 0.065
    np.square(magnitude, out=magnitude)
    magnitude += 1.0
    detail /= magnitude
    detail *= strength * 0.95
    return detail


def _veil(y: np.ndarray, strength: float) -> np.ndarray:
    """Use a frame-wide veil estimate: local dark minima create skyline halos."""
    height, width = y.shape
    if strength < 0:
        return (1.0 - y) * (-strength * 0.30)
    scale = min(1.0, 512 / max(height, width))
    size = (max(1, round(width * scale)), max(1, round(height * scale)))
    small = cv2.resize(y, size, interpolation=cv2.INTER_AREA)
    floor, white = np.percentile(small, (5, 95))
    # Ignore isolated black/white outliers and featureless gray surfaces.
    structure = np.clip((white - floor - 0.02) / 0.09, 0.0, 1.0)
    veil = 0.18 + 0.82 * np.clip((floor - 0.04) / 0.40, 0.0, 1.0)
    amount = float(structure * veil * strength * 0.38)
    # Removing white veiling light must not clamp weak shadows to black.
    # The 0.40 toe exceeds the maximum amount so the curve stays monotone.
    delta = 1.0 - y
    delta *= -amount
    delta *= y
    delta /= y + 0.40
    return delta


def local_contrast(image: np.ndarray, clarity: float, texture: float, dehaze: float) -> np.ndarray:
    if not (clarity or texture or dehaze):
        return image
    y = cv2.transform(image, _LUMA)
    if not (clarity or texture):
        return _apply_shift(image, _veil(y, dehaze / 100.0))
    delta = _clarity(y, clarity / 100.0) if clarity else _texture(y, texture / 100.0)
    if clarity and texture:
        delta += _texture(y, texture / 100.0)
    _limit_edges(y, delta, 3, 0.012 * max(abs(clarity), abs(texture)) / 100.0)
    if dehaze:
        delta += _veil(y, dehaze / 100.0)
    return _apply_shift(image, delta)


def sharpen(
    image: np.ndarray, sharpen: float, detail_settings: DetailAdjustments | None = None,
) -> np.ndarray:
    if sharpen <= 0:
        return image
    settings = detail_settings or DetailAdjustments()
    y = cv2.transform(image, _LUMA)
    smooth = cv2.GaussianBlur(y, (0, 0), settings.sharpen_radius)
    detail = cv2.subtract(y, smooth)
    # Lower the noise threshold on coherent edges, measured at a common
    # scale even when an unusually small or large radius is selected.
    if settings.sharpen_radius != 0.8:
        smooth = cv2.GaussianBlur(y, (0, 0), 0.8)
    spread = cv2.dilate(smooth, None) - cv2.erode(smooth, None)
    threshold = smooth
    np.subtract(spread, 0.010, out=threshold)
    threshold *= -15.0
    threshold += 1.0
    np.clip(threshold, 0.20, 1.0, out=threshold)
    threshold *= 0.012 - 0.010 * settings.sharpen_detail / 100.0
    gate = np.abs(detail)
    gate -= threshold
    threshold *= 2.0
    gate /= threshold
    np.clip(gate, 0.0, 1.0, out=gate)
    if settings.sharpen_masking:
        masking = settings.sharpen_masking / 100
        gate *= 1.0 - masking * np.clip((0.05 + 0.08 * masking - spread) / 0.05, 0.0, 1.0)
    detail *= gate
    strength = sharpen / 100.0
    detail *= strength * (0.90 + settings.sharpen_detail / 100.0)
    _limit_edges(y, detail, 1, 0.015 * strength)
    return _apply_shift(image, detail)
