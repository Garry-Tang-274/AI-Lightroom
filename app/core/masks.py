from __future__ import annotations

import cv2
import numpy as np
import threading
import weakref
from collections import OrderedDict

from app.core.editor_state import BrushStroke, MaskLayer, MaskType


_CACHE_LOCK = threading.Lock()
_MASK_CACHE: OrderedDict[tuple, tuple[weakref.ReferenceType, np.ndarray]] = OrderedDict()
_CACHE_MAX_BYTES = 96 * 1024 * 1024
_cache_bytes = 0


def generate_mask(source: np.ndarray, layer: MaskLayer, *, legacy: bool = False) -> np.ndarray:
    """Generate the same float32 selection for preview, overlay and export.

    Existing projects can request the original 1.2 mask processing. Never
    reuse a selection cached for a different processing version.
    """
    if source.dtype != np.uint8 or source.ndim != 3 or source.shape[2] != 3:
        raise ValueError("source must be RGB uint8")
    height, width = source.shape[:2]
    if not height or not width:
        raise ValueError("source must not be empty")
    cache_key = None
    if layer.type in {MaskType.SKY, MaskType.SUBJECT, MaskType.SEMANTIC, MaskType.BRUSH}:
        cache_key = (
            int(source.__array_interface__["data"][0]),
            source.shape,
            source.strides,
            legacy,
            layer.type.value,
            layer.semantic_label or str(layer.parameters.get("label", "subject")),
            tuple(stroke.model_dump_json() for stroke in layer.strokes) if layer.type == MaskType.BRUSH else None,
        )
        cached = _cache_get(cache_key, source)
        if cached is not None:
            return _finish_mask(cached, layer, legacy)
    if layer.type == MaskType.LINEAR_GRADIENT:
        mask = _linear(height, width, layer.parameters, legacy)
    elif layer.type == MaskType.RADIAL_GRADIENT:
        mask = _radial(height, width, layer.parameters, layer.feather, legacy)
    elif layer.type == MaskType.LUMINANCE_RANGE:
        mask = _luminance_range(source, layer.parameters, layer.feather, legacy)
    elif layer.type == MaskType.COLOR_RANGE:
        mask = _color_range(source, layer.parameters, layer.feather, legacy)
    elif layer.type == MaskType.SKY:
        mask = _legacy_sky(source) if legacy else _sky(source)
    elif layer.type == MaskType.SUBJECT:
        mask = _subject(source)
    elif layer.type == MaskType.SEMANTIC:
        mask = _semantic(source, layer.semantic_label or str(layer.parameters.get("label", "subject")), legacy)
    elif layer.type == MaskType.BRUSH:
        mask = (_legacy_brush if legacy else _brush)(height, width, layer.strokes)
    else:  # pragma: no cover - enum protects this branch
        raise ValueError(f"Unsupported mask type: {layer.type}")
    if cache_key is not None:
        _cache_put(cache_key, source, mask)
    return _finish_mask(mask, layer, legacy)


def _finish_mask(mask: np.ndarray, layer: MaskLayer, legacy: bool) -> np.ndarray:
    if layer.inverted:
        # An undetected subject/sky at export resolution is not permission to
        # apply that layer to every pixel. Empty mathematical masks still invert.
        if not legacy and layer.type in {MaskType.SKY, MaskType.SUBJECT, MaskType.SEMANTIC} and not np.any(mask):
            return np.zeros_like(mask, dtype=np.float32)
        mask = 1.0 - mask
    if legacy:
        return np.clip(mask * layer.opacity, 0.0, 1.0).astype(np.float32)
    output = np.multiply(mask, layer.opacity, dtype=np.float32)
    return np.clip(output, 0.0, 1.0, out=output)


def _cache_get(key: tuple, source: np.ndarray) -> np.ndarray | None:
    global _cache_bytes
    with _CACHE_LOCK:
        entry = _MASK_CACHE.get(key)
        if entry is None:
            return None
        reference, packed = entry
        if reference() is not source:
            _cache_bytes -= packed.nbytes
            del _MASK_CACHE[key]
            return None
        _MASK_CACHE.move_to_end(key)
        return packed


def _cache_put(key: tuple, source: np.ndarray, mask: np.ndarray) -> None:
    global _cache_bytes
    # Keep the exact mask: uint8 packing changed a first render's result on
    # subsequent cache hits, causing small but visible preview/export drift.
    packed = np.ascontiguousarray(mask, dtype=np.float32)
    with _CACHE_LOCK:
        previous = _MASK_CACHE.pop(key, None)
        if previous is not None:
            _cache_bytes -= previous[1].nbytes
        _MASK_CACHE[key] = (weakref.ref(source), packed)
        _cache_bytes += packed.nbytes
        while (_cache_bytes > _CACHE_MAX_BYTES or len(_MASK_CACHE) > 32) and _MASK_CACHE:
            _, (_, removed) = _MASK_CACHE.popitem(last=False)
            _cache_bytes -= removed.nbytes


def _coordinates(height: int, width: int) -> tuple[np.ndarray, np.ndarray]:
    # Broadcasting avoids two full-sized coordinate grids (and the temporary
    # int64 grids) for every gradient on a full-resolution photograph.
    return (
        np.linspace(0, 1, width, dtype=np.float32)[None, :],
        np.linspace(0, 1, height, dtype=np.float32)[:, None],
    )


def _linear(height: int, width: int, params: dict, legacy: bool) -> np.ndarray:
    x, y = _coordinates(height, width)
    start = np.array([float(params.get("start_x", 0.5)), float(params.get("start_y", 0.0))], np.float32)
    end = np.array([float(params.get("end_x", 0.5)), float(params.get("end_y", 0.65))], np.float32)
    direction = end - start
    if not legacy:
        # The handles are normalized separately, but the projection must be
        # perpendicular to their line in canvas pixels, not in a unit square.
        direction *= (max(1, width - 1), max(1, height - 1))
        x = (x - start[0]) * max(1, width - 1)
        y = (y - start[1]) * max(1, height - 1)
    else:
        x, y = x - start[0], y - start[1]
    length_squared = max(float(np.dot(direction, direction)), 1e-6)
    projection = (x * direction[0] + y * direction[1]) / length_squared
    return np.clip(1.0 - projection, 0.0, 1.0)


def _radial(height: int, width: int, params: dict, feather: float, legacy: bool) -> np.ndarray:
    x, y = _coordinates(height, width)
    center_x = float(params.get("center_x", 0.5))
    center_y = float(params.get("center_y", 0.5))
    radius_x = max(float(params.get("radius_x", 0.35)), 0.005)
    radius_y = max(float(params.get("radius_y", 0.35)), 0.005)
    angle = np.deg2rad(float(params.get("rotation", 0.0)))
    dx, dy = x - center_x, y - center_y
    if not legacy:
        # Keep the ellipse's physical axes when rotating a landscape/portrait.
        angle = np.float32(angle)
        dx *= max(1, width - 1)
        dy *= max(1, height - 1)
        radius_x *= max(1, width - 1)
        radius_y *= max(1, height - 1)
    rotated_x = np.cos(angle) * dx + np.sin(angle) * dy
    rotated_y = -np.sin(angle) * dx + np.cos(angle) * dy
    distance = np.sqrt((rotated_x / radius_x) ** 2 + (rotated_y / radius_y) ** 2)
    if not legacy and feather == 0:
        return (distance <= 1).astype(np.float32)
    inner = max(0.0, 1.0 - max(feather, 0.01 if legacy else 0.0))
    return 1.0 - _smoothstep(inner, 1.0, distance)


def _luminance_range(source: np.ndarray, params: dict, feather: float, legacy: bool) -> np.ndarray:
    rgb = source.astype(np.float32) / 255.0
    luma = rgb[..., 0] * 0.2126 + rgb[..., 1] * 0.7152 + rgb[..., 2] * 0.0722
    low = float(params.get("min", 0.55))
    high = float(params.get("max", 1.0))
    if not legacy and feather == 0:
        return ((luma >= low) & (luma <= high)).astype(np.float32)
    softness = max(0.01 if legacy else 0.0, feather * 0.25)
    rising = np.ones_like(luma) if low <= 0 else _smoothstep(low - softness, low + softness, luma)
    falling = np.ones_like(luma) if high >= 1 else 1.0 - _smoothstep(high - softness, high + softness, luma)
    return rising * falling


def _color_range(source: np.ndarray, params: dict, feather: float, legacy: bool) -> np.ndarray:
    hsv = cv2.cvtColor(source.astype(np.float32) / 255.0, cv2.COLOR_RGB2HSV)
    target_hue = float(params.get("hue", 210.0)) % 360.0
    tolerance = max(float(params.get("tolerance", 35.0)), 1.0)
    min_saturation = float(params.get("min_saturation", 0.08))
    hue_distance = np.abs((hsv[..., 0] - target_hue + 180.0) % 360.0 - 180.0)
    if not legacy and feather == 0:
        # Float HSV can report pure red a fraction below saturation 1.
        return ((hue_distance <= tolerance) & (hsv[..., 1] >= max(min_saturation - 1e-6, 1e-6))).astype(np.float32)
    # More feather means a longer transition *inside* the chosen hue range.
    # At the default 50% this retains the original 52.5% inner radius.
    inner = (0.35 + feather * 0.35) if legacy else 1.0 - feather * 0.95
    hue_weight = 1.0 - _smoothstep(tolerance * inner, tolerance, hue_distance)
    softness = 0.08 if legacy else feather * 0.16
    sat_weight = _smoothstep(max(0.0, min_saturation - softness), min(1.0, min_saturation + softness), hsv[..., 1])
    return hue_weight * sat_weight


def _analysis_image(source: np.ndarray) -> np.ndarray:
    """Bound connected-component and line analysis independently of export size."""
    height, width = source.shape[:2]
    scale = 1024 / max(height, width)
    if scale >= 1:
        return source
    return cv2.resize(source, (max(1, round(width * scale)), max(1, round(height * scale))),
                      interpolation=cv2.INTER_AREA)


def _sky_pixels(source: np.ndarray) -> np.ndarray:
    # OpenCV stores integer HSV hues in half-degrees. A smooth beige hillside
    # or blue-black asphalt alone is not evidence of an overcast or blue sky.
    hue, saturation, value = cv2.split(cv2.cvtColor(source, cv2.COLOR_RGB2HSV))
    # At twilight rely on a stronger blue signal, not brightness alone.
    visible = (value >= 92) | ((value >= 27) & (saturation >= 104))
    blue = (hue >= 86) & (hue <= 125) & (saturation >= 24) & visible
    cool_neutral = cv2.subtract(source[..., 0], source[..., 2]) <= 7
    cloud = (saturation <= 54) & (value >= 158) & cool_neutral
    return (blue | cloud).astype(np.uint8)


def _sky(source: np.ndarray) -> np.ndarray:
    """Keep only plausible sky connected to the top, then resolve fine edges."""
    small = _analysis_image(source)
    candidate = _sky_pixels(small)
    height, width = candidate.shape
    # Bridge narrow vertical obstructions only for connectivity. Intersect
    # with the original candidates afterwards so wires stay unselected.
    span = 2 * max(1, round(width / 300)) + 1
    connected = cv2.morphologyEx(candidate, cv2.MORPH_CLOSE, np.ones((1, span), np.uint8))
    _, labels, stats, _ = cv2.connectedComponentsWithStats(connected, connectivity=4)
    blue = cv2.subtract(small[..., 2], small[..., 0]) >= 18
    blue_count = np.bincount(labels[blue & (candidate != 0)], minlength=len(stats))
    bounds = stats[:, cv2.CC_STAT_WIDTH] * stats[:, cv2.CC_STAT_HEIGHT]
    keep = (
        (stats[:, cv2.CC_STAT_TOP] <= height // 40)
        & (stats[:, cv2.CC_STAT_WIDTH] >= width * 0.04)
        & (stats[:, cv2.CC_STAT_AREA] >= candidate.size * 0.008)
        & (stats[:, cv2.CC_STAT_AREA] >= bounds * 0.3)
        & ((blue_count >= stats[:, cv2.CC_STAT_AREA] * 0.05) | (stats[:, cv2.CC_STAT_WIDTH] >= width * 0.25))
        & (stats[:, cv2.CC_STAT_HEIGHT] < height * 0.98)
    )
    keep[0] = False
    if not np.any(keep):
        return np.zeros(source.shape[:2], dtype=np.float32)
    region = keep[labels].astype(np.uint8) & candidate
    if small is not source:
        # Reclassify at native resolution inside a small envelope. In
        # particular, branches and cables thinner than one thumbnail pixel
        # must not be painted in just because they disappear when downsized.
        region = cv2.dilate(region, np.ones((3, 3), np.uint8))
        region = cv2.resize(region, (source.shape[1], source.shape[0]), interpolation=cv2.INTER_NEAREST)
        for top in range(0, source.shape[0], 256):
            band = slice(top, top + 256)
            if np.any(region[band]):
                region[band] &= _sky_pixels(source[band])
    return _refine_edges(source, region)


def _refine_edges(source: np.ndarray, binary: np.ndarray) -> np.ndarray:
    """Estimate fractional edge coverage from nearby inside/outside colours.

    At a high-contrast boundary the colour, not its proximity to the selected
    side, controls the matte. Only ambiguous pixels need a colour projection.
    Stripe halos keep working memory bounded on full-size photographs.
    """
    result = binary.astype(np.float32)
    kernel = (5, 5)
    for top in range(0, len(source), 256):
        start, stop = max(0, top - 2), min(len(source), top + 258)
        region = binary[start:stop]
        fraction = cv2.boxFilter(region, cv2.CV_32F, kernel)
        edge = (fraction > 0) & (fraction < 1)
        edge[:top - start] = False
        edge[top + 256 - start:] = False
        if not np.any(edge):
            continue
        pixels = source[start:stop]
        total = cv2.boxFilter(pixels, cv2.CV_32F, kernel)[edge]
        inside = cv2.boxFilter(cv2.bitwise_and(pixels, pixels, mask=region), cv2.CV_32F, kernel)[edge]
        weight = fraction[edge, None]
        outside = (total - inside) / (1 - weight)
        direction = inside / weight - outside
        # A six-level colour difference is comparable to JPEG/noise variation:
        # prefer spatial coverage there instead of amplifying tiny contrasts.
        numerator = ((pixels[edge] - outside) * direction).sum(axis=1) + 36.0 * weight[:, 0]
        alpha = numerator / ((direction * direction).sum(axis=1) + 36.0)
        result[start:stop][edge] = np.clip((alpha - 0.005) / 0.99, 0.0, 1.0)
    return result


def _legacy_sky(source: np.ndarray) -> np.ndarray:
    height, width = source.shape[:2]
    rgb = source.astype(np.float32) / 255.0
    hsv = cv2.cvtColor(rgb, cv2.COLOR_RGB2HSV)
    luma = rgb[..., 0] * 0.2126 + rgb[..., 1] * 0.7152 + rgb[..., 2] * 0.0722
    blur = cv2.GaussianBlur(luma, (0, 0), max(1.0, min(height, width) / 180.0))
    texture = cv2.GaussianBlur(np.abs(luma - blur), (0, 0), 2.0)
    _, y = _coordinates(height, width)
    upper = 1.0 - _smoothstep(0.35, 0.88, y)
    blue = 1.0 - _smoothstep(55.0, 105.0, np.abs((hsv[..., 0] - 210.0 + 180.0) % 360.0 - 180.0))
    blue *= _smoothstep(0.05, 0.22, hsv[..., 1])
    cloudy = (1.0 - _smoothstep(0.015, 0.07, texture)) * _smoothstep(0.34, 0.72, luma)
    probability = upper * np.maximum(blue, cloudy * 0.72)
    binary = (probability > 0.24).astype(np.uint8)
    binary = _top_connected(binary)
    binary = cv2.morphologyEx(binary, cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8))
    soft = cv2.GaussianBlur(binary.astype(np.float32), (0, 0), max(1.2, min(height, width) / 220.0))
    return np.clip(np.maximum(probability * 0.65, soft), 0.0, 1.0)


def _top_connected(binary: np.ndarray) -> np.ndarray:
    count, labels, stats, _ = cv2.connectedComponentsWithStats(binary, connectivity=8)
    if count <= 1:
        return binary
    top_band = max(2, binary.shape[0] // 30)
    keep = stats[:, cv2.CC_STAT_AREA] > binary.size * 0.12
    keep[np.unique(labels[:top_band])] = True
    keep[0] = False
    return keep[labels].astype(np.uint8)


def _subject(source: np.ndarray) -> np.ndarray:
    """Image-driven foreground saliency; no fixed central ellipse fallback."""
    height, width = source.shape[:2]
    lab = cv2.cvtColor(source, cv2.COLOR_RGB2LAB).astype(np.float32)
    local = cv2.GaussianBlur(lab, (0, 0), max(5.0, min(height, width) / 22.0))
    contrast = np.linalg.norm(lab - local, axis=2)
    contrast = cv2.GaussianBlur(contrast, (0, 0), max(2.0, min(height, width) / 120.0))
    minimum, maximum = float(contrast.min()), float(contrast.max())
    if maximum - minimum < 2.0:
        return np.zeros((height, width), dtype=np.float32)
    return np.clip((contrast - np.percentile(contrast, 60)) / max(np.percentile(contrast, 96) - np.percentile(contrast, 60), 1e-4), 0, 1).astype(np.float32)


def _semantic(source: np.ndarray, label: str, legacy: bool) -> np.ndarray:
    normalized = label.strip().lower()
    height, width = source.shape[:2]
    if normalized == "sky":
        return _legacy_sky(source) if legacy else _sky(source)
    if normalized in {"subject", "foreground"}:
        return _subject(source)
    if normalized == "person":
        return _people(source)
    if normalized == "vehicle":
        return _vehicle(source)
    if normalized == "water" and not legacy:
        return _water(source)
    if normalized in {"face", "skin", "vegetation", "water"}:
        hsv = cv2.cvtColor(source.astype(np.float32) / 255.0, cv2.COLOR_RGB2HSV)
    if normalized in {"face", "skin"}:
        hue = hsv[..., 0]
        skin = ((hue < 52) | (hue > 345)).astype(np.float32)
        skin *= _smoothstep(0.08, 0.28, hsv[..., 1]) * (1.0 - _smoothstep(0.82, 1.0, hsv[..., 2]))
        return cv2.GaussianBlur(skin * _subject(source), (0, 0), 2.0)
    if normalized == "vegetation":
        hue_distance = np.abs((hsv[..., 0] - 115.0 + 180.0) % 360.0 - 180.0)
        return (1.0 - _smoothstep(28, 72, hue_distance)) * _smoothstep(0.12, 0.35, hsv[..., 1])
    if normalized == "water":
        hue_distance = np.abs((hsv[..., 0] - 205.0 + 180.0) % 360.0 - 180.0)
        blue = 1.0 - _smoothstep(35, 85, hue_distance)
        luma = source.astype(np.float32).mean(axis=2) / 255.0
        smooth = 1.0 - _local_texture(luma)
        return np.clip(blue * smooth * _largest_components(blue * smooth, 0.22), 0, 1)
    if normalized == "road":
        return _legacy_road(source) if legacy else _road(source)
    if normalized == "ground":
        return np.maximum(_legacy_road(source) if legacy else _road(source), _ground(source))
    if normalized in {"building", "architecture"}:
        return _building(source)
    if normalized == "background":
        return np.clip(1.0 - _subject(source), 0.0, 1.0)
    return np.zeros((height, width), dtype=np.float32)


def _local_texture(luma: np.ndarray) -> np.ndarray:
    blur = cv2.GaussianBlur(luma, (0, 0), 3.0)
    texture = cv2.GaussianBlur(np.abs(luma - blur), (0, 0), 2.0)
    return np.clip(texture / max(float(np.percentile(texture, 90)), 1e-4), 0, 1)


def _largest_components(score: np.ndarray, threshold: float) -> np.ndarray:
    binary = (score > threshold).astype(np.uint8)
    count, labels, stats, _ = cv2.connectedComponentsWithStats(binary, connectivity=8)
    if count <= 1:
        return np.zeros_like(score, dtype=np.float32)
    area_floor = score.size * 0.003
    keep = stats[:, cv2.CC_STAT_AREA] >= area_floor
    keep[0] = False
    return keep[labels].astype(np.float32)


def _water(source: np.ndarray) -> np.ndarray:
    """Look for a connected blue surface distinct from the sky and its edges."""
    small = _analysis_image(source)
    height, width = small.shape[:2]
    hsv = cv2.cvtColor(small, cv2.COLOR_RGB2HSV)
    blue = cv2.inRange(hsv, (82, 32, 66), (119, 255, 255))
    blue[_sky(small) > 0.05] = 0
    gray = cv2.cvtColor(small, cv2.COLOR_RGB2GRAY)
    texture = cv2.blur(cv2.absdiff(gray, cv2.GaussianBlur(gray, (5, 5), 1.0)), (5, 5))
    blue[texture > 10] = 0
    _, labels, stats, _ = cv2.connectedComponentsWithStats(blue, connectivity=4)
    keep = (
        (stats[:, cv2.CC_STAT_TOP] > height * 0.02)
        & (stats[:, cv2.CC_STAT_WIDTH] >= width * 0.18)
        & (stats[:, cv2.CC_STAT_HEIGHT] >= height * 0.025)
        & (stats[:, cv2.CC_STAT_AREA] >= blue.size * 0.01)
    )
    keep[0] = False
    if not np.any(keep):
        return np.zeros(source.shape[:2], dtype=np.float32)
    region = keep[labels].astype(np.uint8)
    if small is not source:
        region = cv2.resize(region, (source.shape[1], source.shape[0]), interpolation=cv2.INTER_NEAREST)
    return _refine_edges(source, region)


def _road(source: np.ndarray) -> np.ndarray:
    """Select a neutral surface between two supported, distinct road edges.

    Both converging roads and parallel edges in an aerial photograph are
    valid. Never project unpaired line fragments across the whole frame.
    """
    small = _analysis_image(source)
    height, width = small.shape[:2]
    edges = cv2.Canny(small, 55, 145)
    lines = cv2.HoughLinesP(edges, 1, np.pi / 360, threshold=max(15, height // 8),
                            minLineLength=max(16, height // 4), maxLineGap=max(4, height // 25))
    result = np.zeros(source.shape[:2], dtype=np.float32)
    if lines is None:
        return result
    # Limit the search on busy images to the longest near-vertical lines.
    lines = lines[:, 0].astype(np.float32)
    spans = np.abs(lines[:, 3] - lines[:, 1])
    lines = lines[np.argsort(-spans)[:24]]
    lines = lines[np.abs(lines[:, 3] - lines[:, 1]) >= height * 0.24]
    if len(lines) < 2:
        return result
    x1, y1, x2, y2 = lines.T
    slopes = (x2 - x1) / (y2 - y1)
    intercepts = x1 - slopes * y1
    best = 0.0
    best_pair = None
    offsets = np.array([-0.20, 0.14, 0.30, 0.44, 0.56, 0.70, 0.86, 1.20])
    for i, j in zip(*np.triu_indices(len(lines), 1)):
        top = min(y1[i], y2[i], y1[j], y2[j])
        bottom = max(y1[i], y2[i], y1[j], y2[j])
        if bottom < height * 0.75 or bottom - top < height * 0.45:
            continue
        rows = np.linspace(top, bottom, 12, dtype=np.int32)
        left = slopes[i] * rows + intercepts[i]
        right = slopes[j] * rows + intercepts[j]
        if right[-1] < left[-1]:
            left, right = right, left
        extent = right - left
        if extent[0] < width * 0.012 or extent[0] > extent[-1] * 1.25 or not width * 0.03 < extent[-1] < width * 0.72:
            continue
        # Two straight lines are not enough: sample the space between them
        # and require a continuous, mostly neutral strip distinct on both sides.
        columns = np.rint(left[:, None] + extent[:, None] * offsets).astype(int)
        if columns.min() < 0 or columns.max() >= width:
            continue
        samples = small[rows[:, None], columns].astype(np.float32)
        surface = np.median(samples[:, 1:-1], axis=1)
        outside = np.abs(samples[:, (0, -1)] - surface[:, None]).max(axis=2).min(axis=1)
        consistent = np.abs(samples[:, 1:-1] - surface[:, None]).max(axis=2) < 38
        valid = (outside > 25) & (np.ptp(surface, axis=1) < 38) & (surface.mean(axis=1) < 195)
        valid &= consistent.mean(axis=1) >= 2 / 3
        if valid.mean() < 0.66:
            continue
        if extent[0] >= extent[-1] * 0.80:
            # A plain wall or pole can also have parallel sides. Look for
            # narrow, repeated bright markings across the inferred surface.
            x = np.rint(left[:, None] + extent[:, None] * np.linspace(0.06, 0.94, 41)).astype(int)
            stripe = small[rows[:, None], x].mean(axis=2) > surface.mean(axis=1)[:, None] + 40
            if np.count_nonzero((stripe.mean(axis=1) < 0.30) & stripe.any(axis=1) & valid) < 3:
                continue
        score = valid.mean() * (bottom - top) * np.sqrt(extent.mean())
        if score > best:
            best = score
            best_pair = (rows, left, right, np.median(surface[valid], axis=0))
    if best_pair is None:
        return result
    rows, left, right, color = best_pair
    polygon = np.array([[left[0], rows[0]], [right[0], rows[0]], [right[-1], rows[-1]], [left[-1], rows[-1]]])
    polygon *= (source.shape[1] / width, source.shape[0] / height)
    region = np.zeros(source.shape[:2], dtype=np.uint8)
    cv2.fillConvexPoly(region, np.rint(polygon).astype(np.int32), 255, lineType=cv2.LINE_AA)
    # Keep bright paint, coloured markings and vehicles out of asphalt edits.
    selected = region != 0
    difference = np.abs(source[selected] - color).max(axis=1)
    result[selected] = (1.0 - _smoothstep(26, 59, difference)) * (region[selected] / 255.0)
    return result


def _legacy_road(source: np.ndarray) -> np.ndarray:
    """Conservative road candidate: connected smooth neutral surface + line geometry."""
    rgb = source.astype(np.float32) / 255.0
    hsv = cv2.cvtColor(rgb, cv2.COLOR_RGB2HSV)
    luma = rgb.mean(axis=2)
    smooth = 1.0 - _local_texture(luma)
    neutral = 1.0 - _smoothstep(0.16, 0.62, hsv[..., 1])
    edges = cv2.Canny(source, 55, 145)
    lines = cv2.HoughLinesP(edges, 1, np.pi / 180, threshold=max(20, source.shape[1] // 12), minLineLength=max(18, source.shape[1] // 10), maxLineGap=18)
    line_map = np.zeros(source.shape[:2], dtype=np.float32)
    if lines is None:
        return line_map
    converging = 0
    left_boundaries: list[tuple[float, float]] = []
    right_boundaries: list[tuple[float, float]] = []
    for x1, y1, x2, y2 in lines[:, 0]:
        angle = abs(np.degrees(np.arctan2(y2 - y1, x2 - x1)))
        if 18 < angle < 162:
            cv2.line(line_map, (x1, y1), (x2, y2), 1.0, max(2, source.shape[1] // 160), cv2.LINE_AA)
            converging += 1
            if abs(y2 - y1) > 2:
                slope = (x2 - x1) / (y2 - y1)
                intercept = x1 - slope * y1
                if slope < -0.04:
                    left_boundaries.append((slope, intercept))
                elif slope > 0.04:
                    right_boundaries.append((slope, intercept))
    if converging < 2:
        return np.zeros_like(luma)
    if left_boundaries and right_boundaries:
        left = min(left_boundaries, key=lambda item: abs(item[0]))
        right = min(right_boundaries, key=lambda item: abs(item[0]))
        y_bottom = source.shape[0] - 1
        y_top = max(0, int(source.shape[0] * 0.18))
        left_top, right_top = left[0] * y_top + left[1], right[0] * y_top + right[1]
        left_bottom, right_bottom = left[0] * y_bottom + left[1], right[0] * y_bottom + right[1]
        if left_top < right_top and left_bottom < right_bottom:
            geometry = np.zeros_like(luma)
            polygon = np.array(
                [[left_bottom, y_bottom], [right_bottom, y_bottom], [right_top, y_top], [left_top, y_top]],
                dtype=np.int32,
            )
            cv2.fillConvexPoly(geometry, polygon, 1.0)
            return np.clip(geometry * neutral * (0.45 + 0.55 * smooth), 0, 1)
    candidate = cv2.GaussianBlur(line_map, (0, 0), max(5.0, min(source.shape[:2]) / 25.0)) * smooth * neutral
    components = _largest_components(candidate, 0.08)
    return np.clip(candidate * components * 2.2, 0, 1)


def _ground(source: np.ndarray) -> np.ndarray:
    rgb = source.astype(np.float32) / 255.0
    luma = rgb.mean(axis=2)
    texture = _local_texture(luma)
    edges = cv2.Canny(source, 60, 160).astype(np.float32) / 255.0
    horizontal = cv2.GaussianBlur(edges, (0, 0), max(3.0, min(source.shape[:2]) / 70.0))
    score = np.clip((texture * 0.65 + horizontal * 0.35), 0, 1)
    return score * _largest_components(score, 0.18)


def _building(source: np.ndarray) -> np.ndarray:
    rgb = source.astype(np.float32) / 255.0
    hsv = cv2.cvtColor(rgb, cv2.COLOR_RGB2HSV)
    neutral = 1.0 - _smoothstep(0.13, 0.72, hsv[..., 1])
    edges = cv2.Canny(source, 55, 155).astype(np.float32) / 255.0
    vertical = cv2.Sobel(edges, cv2.CV_32F, 1, 0, ksize=3)
    structural = cv2.GaussianBlur(np.abs(vertical), (0, 0), max(2.0, min(source.shape[:2]) / 110.0))
    structural /= max(float(np.percentile(structural, 92)), 1e-4)
    score = np.clip(neutral * structural, 0, 1)
    return score * _largest_components(score, 0.12)


def _people(source: np.ndarray) -> np.ndarray:
    if source.shape[0] < 128 or source.shape[1] < 64:
        return np.zeros(source.shape[:2], dtype=np.float32)
    detector = cv2.HOGDescriptor()
    detector.setSVMDetector(cv2.HOGDescriptor_getDefaultPeopleDetector())
    rectangles, weights = detector.detectMultiScale(source, winStride=(8, 8), padding=(8, 8), scale=1.05)
    mask = np.zeros(source.shape[:2], dtype=np.float32)
    for (x, y, width, height), weight in zip(rectangles, weights):
        if float(weight) >= 0.25:
            cv2.rectangle(mask, (x, y), (x + width, y + height), 1.0, -1)
    return cv2.GaussianBlur(mask, (0, 0), 2.0) if np.any(mask) else mask


def _vehicle(source: np.ndarray) -> np.ndarray:
    edges = cv2.Canny(source, 70, 180)
    contours, _ = cv2.findContours(edges, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    mask = np.zeros(source.shape[:2], dtype=np.float32)
    image_area = source.shape[0] * source.shape[1]
    for contour in contours:
        x, y, width, height = cv2.boundingRect(contour)
        area = width * height
        if area < image_area * 0.004 or width < height * 1.25 or width > source.shape[1] * 0.75:
            continue
        perimeter = cv2.arcLength(contour, True)
        if perimeter and cv2.contourArea(contour) / perimeter < 1.5:
            continue
        cv2.rectangle(mask, (x, y), (x + width, y + height), 1.0, -1)
    return cv2.GaussianBlur(mask, (0, 0), 2.0) if np.any(mask) else mask


def mask_confidence(mask: np.ndarray, label: str | None = None) -> float:
    """Return a conservative confidence based on actual mask content, not a location prior."""
    coverage = float((mask >= 0.35).mean())
    if coverage < 0.008 or coverage > 0.88:
        return 0.0
    contrast = float(mask.std())
    if contrast < 0.035:
        return 0.0
    return min(1.0, (coverage / 0.06) * min(1.0, contrast / 0.18))


def _brush(height: int, width: int, strokes: list[BrushStroke]) -> np.ndarray:
    """Rasterize round, bounded strokes, keeping hardness independent of size.

    Coordinates refer to the scene edges; a pixel's centre is at x + 0.5.
    Accumulate coverage per stroke so overlaps never erase twice in one pass.
    """
    mask = np.zeros((height, width), dtype=np.float32)
    for stroke in strokes:
        if stroke.opacity == 0:
            continue
        points = np.asarray([(p.x * width - 0.5, p.y * height - 0.5) for p in stroke.points], np.float32)
        radius = stroke.size * min(height, width) * 0.5
        margin = radius + 0.5
        x0, y0 = np.maximum(0, np.floor(points.min(axis=0) - margin).astype(int))
        x1, y1 = np.minimum((width, height), np.ceil(points.max(axis=0) + margin).astype(int) + 1)
        points -= (x0, y0)
        if len(points) > 2:
            points = cv2.approxPolyDP(points, 0.15, False).reshape(-1, 2)
        inner = max(0.0, radius * stroke.hardness - 0.5)
        target = mask[y0:y1, x0:x1]
        if len(points) > 2 and radius >= 8:
            # For broad freehand strokes a single distance transform avoids
            # revisiting a brush-sized rectangle at every mouse sample.
            line = np.ones(target.shape, dtype=np.uint8)
            pixels = np.clip(np.rint(points), (0, 0), (line.shape[1] - 1, line.shape[0] - 1))
            cv2.polylines(line, [pixels.astype(np.int32)], False, 0)
            distance = cv2.distanceTransform(line, cv2.DIST_L2, cv2.DIST_MASK_PRECISE)
            coverage = 1.0 - _smoothstep(inner, margin, distance)
        else:
            coverage = _brush_segments(target.shape, points, inner, margin)
        coverage *= stroke.opacity
        if stroke.erase:
            target *= 1.0 - coverage
        else:
            np.maximum(target, coverage, out=target)
    return mask


def _brush_segments(shape: tuple[int, ...], points: np.ndarray, inner: float, margin: float) -> np.ndarray:
    """Exact subpixel distances for dabs, straight segments and fine strokes."""
    coverage = np.zeros(shape, dtype=np.float32)
    for start, end in zip(points, points[1:] if len(points) > 1 else points):
        left, top = np.maximum(0, np.floor(np.minimum(start, end) - margin).astype(int))
        right, bottom = np.ceil(np.maximum(start, end) + margin).astype(int) + 1
        segment = coverage[top:bottom, left:right]
        dx, dy = end - start
        length_sq = dx * dx + dy * dy
        x = np.arange(segment.shape[1], dtype=np.float32)[None, :] + np.float32(left - start[0])
        # Bound temporary buffers even for a single long diagonal stroke.
        for row in range(0, segment.shape[0], 128):
            strip = segment[row:row + 128]
            y = np.arange(strip.shape[0], dtype=np.float32)[:, None] + np.float32(top + row - start[1])
            if length_sq > 0:
                t = np.clip((x * dx + y * dy) / length_sq, 0.0, 1.0)
                distance = np.sqrt((x - dx * t) ** 2 + (y - dy * t) ** 2)
            else:
                distance = np.sqrt(x * x + y * y)
            np.maximum(strip, 1.0 - _smoothstep(inner, margin, distance), out=strip)
    return coverage


def _legacy_brush(height: int, width: int, strokes: list[BrushStroke]) -> np.ndarray:
    mask = np.zeros((height, width), dtype=np.float32)
    short_edge = min(height, width)
    for stroke in strokes:
        layer = np.zeros_like(mask)
        points = [(round(point.x * (width - 1)), round(point.y * (height - 1))) for point in stroke.points]
        radius = max(1, round(stroke.size * short_edge / 2.0))
        thickness = radius * 2
        if len(points) == 1:
            cv2.circle(layer, points[0], radius, stroke.opacity, -1, cv2.LINE_AA)
        else:
            for first, second in zip(points, points[1:]):
                cv2.line(layer, first, second, stroke.opacity, thickness, cv2.LINE_AA)
                cv2.circle(layer, second, radius, stroke.opacity, -1, cv2.LINE_AA)
        if stroke.hardness < 1:
            sigma = max(0.1, radius * (1.0 - stroke.hardness) * 0.65)
            layer = cv2.GaussianBlur(layer, (0, 0), sigma)
        if stroke.erase:
            mask *= 1.0 - layer
        else:
            mask = np.maximum(mask, layer)
    return np.clip(mask, 0.0, 1.0)


def _smoothstep(edge0: float, edge1: float, values: np.ndarray) -> np.ndarray:
    x = np.clip((values - edge0) / max(edge1 - edge0, 1e-6), 0.0, 1.0)
    return x * x * (3.0 - 2.0 * x)
