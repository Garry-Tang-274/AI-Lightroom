"""Photograph-specific look previews. All image work runs off the GUI thread."""
from __future__ import annotations

import logging

from PySide6.QtCore import QObject, QRunnable, QRect, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QImage, QPainter, QPen, QPixmap
from PySide6.QtWidgets import QAbstractButton, QGridLayout, QHBoxLayout, QLabel, QSizePolicy, QVBoxLayout, QWidget

from app.core.looks import LOOKS, look_previews
from app.ui.adjustment_panel import NoWheelSlider
from app.utils.io_utils import make_preview


class _Results(QObject):
    ready = Signal(int, object)


class _ReadPhoto(QRunnable):
    def __init__(self, generation, source, state):
        super().__init__()
        self.generation, self.source, self.state = generation, source, state
        self.signals = _Results()

    def run(self):
        try:
            options = look_previews(make_preview(self.source, 384), self.state)
        except Exception:
            logging.getLogger(__name__).exception("Unable to render grading previews")
            options = None
        self.signals.ready.emit(self.generation, options)


class _LookButton(QAbstractButton):
    def __init__(self, name):
        super().__init__()
        self.setText(name)
        self.setAccessibleName(name)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.picture = QPixmap()
        self.active = False

    def sizeHint(self):
        return QSize(105, 93)

    def paintEvent(self, event):  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        selected = self.active or self.hasFocus()
        border = "#78c5ef" if selected else ("#648099" if self.underMouse() else "#39424d")
        painter.setPen(QPen(QColor(border), 2 if selected else 1))
        painter.setBrush(QColor("#243e54" if self.active else "#192029"))
        painter.drawRoundedRect(self.rect().adjusted(1, 1, -1, -1), 5, 5)
        viewport = self.rect().adjusted(4, 4, -4, -26)
        if not self.picture.isNull():
            fit = self.picture.size().scaled(viewport.size(), Qt.AspectRatioMode.KeepAspectRatio)
            target = QRect(viewport.topLeft(), fit)
            target.moveCenter(viewport.center())
            painter.drawPixmap(target, self.picture)
        painter.setPen(QColor("#dcebf6" if self.isEnabled() else "#99a7b5"))
        painter.drawText(QRect(1, self.height()-25, self.width()-2, 22), Qt.AlignmentFlag.AlignCenter, self.text())


class LookPanel(QWidget):
    applied = Signal(str, object, object)

    def __init__(self, pool):
        super().__init__()
        self.pool = pool
        self._generation = 0
        self._stopped = False
        self._worker = self._base = self._source = None
        self._options = {}
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self._start)
        self.setToolTip("根据当前照片计算明暗与色彩。切换方向不叠加，缩略图不含水印。")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 12, 10, 8)
        top = QHBoxLayout()
        title = QLabel("一键调色")
        title.setObjectName("sectionTitle")
        top.addWidget(title, 1)
        self.info = QLabel("本地计算")
        self.info.setObjectName("muted")
        top.addWidget(self.info)
        layout.addLayout(top)
        grid = QGridLayout()
        grid.setSpacing(6)
        self.buttons = {}
        for i, (key, label) in enumerate(LOOKS.items()):
            button = _LookButton(label)
            button.clicked.connect(lambda _=False, name=key: self._choose(name))
            grid.addWidget(button, i//2, i%2)
            self.buttons[key] = button
        layout.addLayout(grid)
        self.hide()

    def prepare(self, source, state):
        if source is self._source and self._base == state:
            return
        self._generation += 1
        self._base = state.snapshot()
        changed = source is not self._source
        self._source, self._options = source, {}
        self.select(None)
        self.info.setText("分析中…")
        for button in self.buttons.values():
            button.setEnabled(False)
            if changed:
                button.picture = QPixmap()
            button.update()
        self.show()
        self._timer.start(80 if changed else 230)

    def select(self, key):
        for name, button in self.buttons.items():
            button.active = name == key
            button.update()

    def _start(self):
        if self._stopped or self._worker is not None:
            return
        self._worker = _ReadPhoto(self._generation, self._source, self._base)
        self._worker.signals.ready.connect(self._finished)
        self.pool.start(self._worker)

    def stop(self):
        self._stopped = True
        self._timer.stop()

    def _finished(self, generation, options):
        self._worker = None
        if self._stopped:
            return
        if generation != self._generation:
            self._timer.start(25)
            return
        if not options:
            self.info.setText("无法预览")
            return
        self._options = options
        self.info.setText("本地计算" if any(s != self._base for s, _ in options.values()) else "层次不足")
        for key, (target, pixels) in options.items():
            h, w = pixels.shape[:2]
            image = QImage(pixels.data, w, h, pixels.strides[0], QImage.Format.Format_RGB888)
            button = self.buttons[key]
            button.picture = QPixmap.fromImage(image.copy())
            button.setEnabled(target != self._base)
            button.setToolTip(f"{LOOKS[key]} · 曝光 {target.basic.exposure:+.2f} EV   对比度 {target.basic.contrast:+g}"
                              if target != self._base else "画面层次不足，未自动更改参数。")
            button.update()

    def _choose(self, name):
        if name in self._options:
            self.applied.emit(name, self._base.snapshot(), self._options[name][0].snapshot())


class StrengthBar(QWidget):
    def __init__(self):
        super().__init__()
        self.setObjectName("strengthBar")
        layout = QHBoxLayout(self)
        layout.setContentsMargins(16, 7, 16, 7)
        self.caption = QLabel()
        self.slider = NoWheelSlider(Qt.Orientation.Horizontal)
        self.slider.setRange(0, 150)
        self.slider.reset_value = 100
        self.slider.setAccessibleName("本次调整力度")
        self.slider.setToolTip("0% 回到调整前，100% 原方案，向右可增强至 150%。双击恢复 100%，不调用 AI。")
        self.amount = QLabel("100%")
        self.amount.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.amount.setMinimumWidth(46)
        self.slider.valueChanged.connect(lambda value: self.amount.setText(f"{value}%"))
        layout.addWidget(self.caption)
        layout.addWidget(self.slider, 1)
        layout.addWidget(self.amount)
        self.hide()

    def begin(self, label):
        self.caption.setText(f"{label} · 力度")
        self.slider.blockSignals(True)
        self.slider.setValue(100)
        self.slider.blockSignals(False)
        self.amount.setText("100%")
        self.show()
