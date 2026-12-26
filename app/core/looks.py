"""Local photographic starting points and non-destructive adjustment strength."""
from __future__ import annotations

from dataclasses import dataclass
import math

import cv2
import numpy as np

from app.core.editor_state import ColorWheel, CurvePoint, EditorState, LocalAdjustments, ToneCurve
from app.core.image_processor import render_image
from app.core.photographic_tone import sample_curve


LOOKS = {"natural": "自然校正", "portrait": "柔和人像", "landscape": "通透风光", "documentary": "冷峻纪实"}


@dataclass(frozen=True, slots=True)
class LightReading:
    low: float
    mid: float
    high: float
    white: float
    chroma: float
    noise: float
    temperature: float
    tint: float

    @classmethod
    def measure(cls, pixels: np.ndarray) -> "LightReading":
        """Measure the current, unwatermarked image, without a model or upload."""
        rgb = pixels.astype(np.float32) / 255.0
        y = cv2.transform(rgb, np.array([[0.2126, 0.7152, 0.0722]], np.float32))
        low, median, high, white = np.percentile(y, (5, 50, 95, 99.5))
        chroma = np.ptp(rgb, axis=2)
        # Estimate white balance only when neutral candidates occur over a
        # range of brightnesses and the frame also contains distinct colours.
        # A monochromatic scene is not a gray card.
        neutral = (y > 0.28) & (y < 0.91) & (chroma < 0.078)
        temperature = tint = 0.0
        if neutral.mean() > 0.055 and (chroma > 0.13).mean() > 0.075 and np.std(y[neutral]) > 0.09:
            r, g, b = np.median(rgb[neutral], axis=0)
            temperature = float(np.clip((b-r)*185, -10, 10))
            tint = float(np.clip((g-0.5*(r+b))*230, -8, 8))
        # Median absolute high-frequency residual in flatter areas, used
        # only as a brake on detail enhancement, not as a sensor noise model.
        residual = y - cv2.GaussianBlur(y, (0, 0), 0.9)
        noise = float(np.median(np.abs(residual)))
        return cls(float(low), float(median * 0.65 + y.mean() * 0.35), float(high), float(white),
                   float(np.percentile(chroma, 75)), noise, temperature, tint)

    def propose(self, source: EditorState, style: str) -> EditorState:
        if style not in LOOKS:
            raise ValueError("未知调色方向")
        result = source.snapshot()
        b = result.basic
        # Keep the key of the image. Do not force snow, stage lighting or
        # a night skyline to middle gray, or magnify noise in a blank frame.
        span = self.high - self.low
        if span < 0.015:
            return result
        low_key = self.mid < 0.16 or (self.mid < 0.30 and self.white > 0.66)
        high_key = self.mid > 0.69 and self.low > 0.35
        flatness = float(np.clip((0.78 - span) / 0.55, 0, 1))
        headroom = float(np.clip((0.94 - self.white) / 0.30, 0, 1))
        shadow = float(np.clip((0.24 - self.low) / 0.22, 0, 1))
        clean = float(np.clip((0.025 - self.noise) / 0.02, 0.18, 1))
        portrait, scenery, film = style == "portrait", style == "landscape", style == "documentary"
        target = 0.49 if portrait else (0.395 if film else 0.455)
        exposure = 1.65 * math.log2((target + 0.055) / (self.mid + 0.055))
        exposure = max(-0.21 if high_key else -0.79,
                       min(0.29 if low_key else 0.70 + 0.78*headroom, exposure))
        if film:
            exposure = min(0.08, exposure * 0.78 - 0.10)
        contrast = 2 + 22*flatness + 6*scenery + 9*film - 8*portrait
        highlights = -(8 + 18*(1-headroom) + max(0, exposure)*9 + 7*scenery)
        shadows = (6 + shadow*14 + 6*portrait - 8*film) * (0.42 if low_key else 1.0)
        whites = headroom*14 - (1-headroom)*2
        blacks = -flatness*10 - 3*scenery - 5*film + 3*portrait
        if low_key:
            contrast *= 0.46
            blacks *= 0.24
        # Restrained vibrance on high-chroma frames; no tint on monochrome
        # unless a creative grade was explicitly chosen.
        muted = float(np.clip((0.38 - self.chroma) / 0.32, 0, 1))
        colour = float(np.clip(self.chroma / 0.065, 0, 1))
        additions = dict(
            exposure=exposure, contrast=contrast, highlights=highlights, shadows=shadows,
            whites=whites, blacks=blacks, temperature=self.temperature + 3*portrait*colour - 6*film,
            tint=self.tint, saturation=-3*portrait - 16*film,
            vibrance=(3 + 12*muted + 6*scenery - 7*portrait - 17*film)*colour,
            clarity=(-5 if portrait else (3 + 7*flatness + 5*scenery + 5*film)*clean),
            texture=(-6 if portrait else (4 + 7*scenery + 11*film)*clean),
            dehaze=(0 if portrait or low_key else flatness*(5 + 6*scenery + 4*film)),
        )
        for field, delta in additions.items():
            old = getattr(b, field)
            bound = 5 if field == "exposure" else 100
            value = max(-bound, min(bound, old + round(delta, 2 if field == "exposure" else 0)))
            setattr(b, field, round(value, 2))
        if not low_key and not b.sharpen and self.noise < 0.019:
            b.sharpen = round((10 if portrait else 20)*clean)
            if not result.detail.sharpen_masking:
                result.detail.sharpen_masking = 45
        if film:
            # A small split tone, preserving wheels the photographer already set.
            if result.color_grading.shadows == ColorWheel():
                result.color_grading.shadows = ColorWheel(hue=211, saturation=9)
            if result.color_grading.highlights == ColorWheel():
                result.color_grading.highlights = ColorWheel(hue=40, saturation=5)
        return result


def look_previews(source: np.ndarray, state: EditorState) -> dict[str, tuple[EditorState, np.ndarray]]:
    working = state.model_copy(update={"watermarks": []})
    reading = LightReading.measure(render_image(source, working))
    options = {}
    for name in LOOKS:
        proposal = reading.propose(state, name)
        pixels = render_image(source, proposal.model_copy(update={"watermarks": []}))
        options[name] = proposal, pixels
    return options


def _mix_model(start, end, fraction: float):
    fields = {}
    for key in type(end).model_fields:
        old, new = getattr(start, key), getattr(end, key)
        if old == new:
            continue
        if isinstance(new, ColorWheel):
            fields[key] = _mix_model(old, new, fraction)
        elif type(end).model_fields[key].annotation in (bool, int):
            fields[key] = new if fraction >= 0.5 else old
        elif isinstance(end, ColorWheel) and key == "hue":
            if not start.saturation or not end.saturation:
                fields[key] = new if end.saturation else old
            else:
                fields[key] = (old + ((new-old+180) % 360 - 180)*fraction) % 360
        else:
            value = old + (new-old)*fraction
            if fraction > 1:
                # The same bounds as the manual sliders, including asymmetric
                # ranges such as sharpen radius and transform scale.
                for constraint in type(end).model_fields[key].metadata:
                    if hasattr(constraint, "ge"):
                        value = max(value, constraint.ge)
                    if hasattr(constraint, "le"):
                        value = min(value, constraint.le)
            fields[key] = round(value, 6)
    return start.model_copy(update=fields)


def _mix_curve(a: ToneCurve, b: ToneCurve, fraction: float, classic: bool) -> ToneCurve:
    if a == b:
        return a.model_copy(deep=True)
    merged = sorted({0.0, 1.0, *(p.x for p in a.points), *(p.x for p in b.points)})
    xs = [0.0]
    for x in merged[1:-1]:
        if x-xs[-1] >= 0.001 and 1.0-x >= 0.001:
            xs.append(x)
    xs.append(1.0)
    grid = np.array(xs)

    def values(curve):
        if classic:
            return np.interp(grid, [p.x for p in curve.points], [p.y for p in curve.points])
        return sample_curve(curve, grid)

    blended = values(a)*(1-fraction) + values(b)*fraction
    return ToneCurve(points=[CurvePoint(x=x, y=np.clip(y, 0, 1)) for x, y in zip(grid, blended)])


def mix_adjustments(before: EditorState, after: EditorState, amount: int) -> EditorState:
    """Scale the *last change*, not the whole photo or a baked preview."""
    if not 0 <= amount <= 150 or before.process_version != after.process_version:
        raise ValueError("调整力度需要相同的处理版本，且须在 0–150% 之间。")
    if amount in (0, 100):
        return (before if amount == 0 else after).snapshot()
    t = amount / 100
    result = after.snapshot()
    for name in ("basic", "detail", "optics", "calibration", "color_grading", "effects", "transform"):
        setattr(result, name, _mix_model(getattr(before, name), getattr(after, name), t))
    for color, value in after.hsl.items():
        result.hsl[color] = _mix_model(before.hsl[color], value, t)
    for channel in type(result.curves).model_fields:
        curve = _mix_curve(getattr(before.curves, channel), getattr(after.curves, channel), t, before.classic)
        setattr(result.curves, channel, curve)
    existing = {layer.id: layer for layer in before.masks}
    for layer in result.masks:
        if layer.id in existing:
            layer.adjustments = _mix_model(existing[layer.id].adjustments, layer.adjustments, t)
        elif t <= 1:
            layer.opacity *= t
        else:
            layer.adjustments = _mix_model(LocalAdjustments(), layer.adjustments, t)
    # Validate interpolated fields and detach all nested objects from anchors.
    return result.snapshot()
