"""Signal-level checks for the photographic detail renderer."""
from __future__ import annotations

import cv2
import numpy as np
import pytest

from app.core.editor_state import DetailAdjustments
from app.core.photographic_detail import local_contrast, sharpen


def rgb(y: np.ndarray) -> np.ndarray:
    return np.repeat(np.asarray(y, dtype=np.float32)[..., None], 3, axis=2)


def bars(period: int, amplitude: float = 0.04, middle: float = 0.5) -> np.ndarray:
    line = middle + amplitude * np.sin(np.arange(512) * (2 * np.pi / period))
    return rgb(np.tile(line, (288, 1)))


def combined(image: np.ndarray) -> np.ndarray:
    return sharpen(local_contrast(image, 40, 40, 0), 45)


def test_combined_detail_preserves_sharp_silhouettes_and_recovers_soft_edges():
    edge = rgb(np.tile(np.where(np.arange(512) < 256, 0.2, 0.8), (288, 1)))
    # A perfect step has no lost detail to reconstruct. Avoid a halo while
    # still permitting modest sharpening at genuine local maxima.
    assert np.abs(combined(edge) - edge).max() * 255 < 3.5
    soft = cv2.GaussianBlur(edge, (0, 0), 1.2)
    sharp = sharpen(soft, 65)
    assert sharp[0, 256, 0] - sharp[0, 255, 0] > 1.08 * (soft[0, 256, 0] - soft[0, 255, 0])


def test_detail_distinguishes_low_level_noise_from_repeating_structure():
    noise = rgb(np.random.default_rng(42).normal(0.5, 1.5 / 255, (288, 512)))
    assert combined(noise).std() < noise.std() * 1.10
    fine, medium = bars(7), bars(31)
    assert combined(fine).std() > fine.std() * 1.20
    assert local_contrast(medium, 40, 0, 0).std() > medium.std() * 1.08
    assert local_contrast(fine, 0, 40, 0).std() > fine.std() * 1.12
    assert local_contrast(fine, 0, -40, 0).std() < fine.std() * 0.95
    assert local_contrast(medium, -40, 0, 0).std() < medium.std() * 0.95


def test_sharpening_mask_can_protect_low_contrast_surfaces():
    texture = bars(5)
    low = sharpen(texture, 75, DetailAdjustments(sharpen_masking=0))
    high = sharpen(texture, 75, DetailAdjustments(sharpen_masking=100))
    assert low.std() > 1.06 * texture.std()
    assert np.abs(high - texture).max() < 0.15 * np.abs(low - texture).max()


def test_veil_correction_expands_hazy_tones_without_uniform_drift_or_rings():
    flat = np.full((112, 160, 3), 0.6, np.float32)
    assert np.array_equal(local_contrast(flat, 0, 0, 60), flat)
    hazy = bars(85, 0.07, 0.7)
    clear = local_contrast(hazy, 0, 0, 60)
    assert clear.std() > 1.08 * hazy.std()
    assert clear.mean() < hazy.mean()
    assert local_contrast(hazy, 0, 0, -60).std() < hazy.std()
    # Both sides of a low-contrast horizon should remain flat, including
    # the band adjacent to the transition.
    horizon = rgb(np.tile(np.where(np.arange(640) < 319, 0.5, 0.7), (100, 1)))
    result = local_contrast(horizon, 0, 0, 60)
    assert np.ptp(result[:, :319]) < 1e-6
    assert np.ptp(result[:, 319:]) < 1e-6


def test_dehaze_keeps_monotonic_shadow_tones_even_when_floor_is_elevated():
    ramp = np.linspace(0, 1, 256)
    high_key = rgb(np.tile(np.r_[ramp, np.full(3200, 0.75), np.full(350, 0.94)], (8, 1)))
    result = local_contrast(high_key, 0, 0, 100)
    assert np.all(np.diff(result[0, :256, 0]) > 0)
    assert result[0, 0, 0] == 0 and result[0, 255, 0] == 1


@pytest.mark.parametrize("shape", [(1, 1), (1, 1025), (39, 1), (233, 319)])
def test_detail_keeps_chroma_and_gamut_on_noncontiguous_input(shape):
    height, width = shape
    source = np.random.default_rng(9).random((height, width * 2, 3), dtype=np.float32)[:, ::2]
    original = source.copy()
    source.flags.writeable = False
    assert local_contrast(source, 0, 0, 0) is source
    assert sharpen(source, 0) is source
    result = sharpen(local_contrast(source, 100, 100, 100), 100, DetailAdjustments(
        sharpen_radius=2.6, sharpen_detail=80, sharpen_masking=35,
    ))
    assert result.dtype == np.float32 and result.shape == source.shape
    assert np.all((result >= 0) & (result <= 1))
    np.testing.assert_allclose(np.diff(result, axis=-1), np.diff(source, axis=-1), atol=3e-7, rtol=0)
    assert np.array_equal(source, original)
