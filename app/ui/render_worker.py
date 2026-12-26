from __future__ import annotations

import traceback
from concurrent.futures import CancelledError
from threading import Event

import numpy as np
from PySide6.QtCore import QObject, QRunnable, Signal, Slot

from app.core.editor_state import EditorState
from app.core.image_processor import render_image


def interaction_edge(state: EditorState, limit: int) -> int:
    """Reserve the full interaction budget for inexpensive single controls."""
    basic = state.basic
    cost = int(bool(basic.temperature or basic.tint))
    cost += int(bool(basic.vibrance or basic.saturation))
    cost += int(bool(basic.texture or basic.clarity or basic.dehaze))
    cost += int(bool(basic.sharpen or state.detail.luminance_noise_reduction or state.detail.color_noise_reduction))
    cost += 2 * int(any(h.hue or h.luminance or h.saturation for h in state.hsl.values()))
    cost += 3 * int(any(m.enabled and m.opacity and any(m.adjustments.model_dump().values())
                        for m in state.masks))
    if not cost:
        return limit
    return min(limit, max(384, round(limit * (0.60 if cost == 1 else 0.43 if cost == 2 else 0.35))))


class RenderSignals(QObject):
    finished = Signal(object, int)
    failed = Signal(str, int)


class PreviewRenderWorker(QRunnable):
    def __init__(self, source: np.ndarray, state: EditorState, generation: int) -> None:
        super().__init__()
        self.source = source
        self.state = state.snapshot()
        self.generation = generation
        self.signals = RenderSignals()
        self.obsolete = Event()

    def _check(self):
        if self.obsolete.is_set():
            raise CancelledError()

    @Slot()
    def run(self) -> None:
        try:
            self._check()
            rendered = render_image(self.source, self.state, checkpoint=self._check)
        except CancelledError:
            self.signals.finished.emit(None, self.generation)
            return
        except Exception:
            self.signals.failed.emit(traceback.format_exc(), self.generation)
            return
        self.signals.finished.emit(rendered, self.generation)

