"""[INPUT]: 依赖视口与方向校正后的原图尺寸。
[OUTPUT]: 提供相对适屏倍率和双轴平移边界。
[POS]: 图库和临时大图共用的几何状态。
[PROTOCOL]: Update this header on change, then check AGENTS.md
"""

from PySide6.QtCore import QSize

LEVELS = (1.0, 1.5, 2.0, 3.0, 4.0)


class View:
    def __init__(self):
        self.box = QSize()
        self.reset()

    def reset(self):
        self.oriented = QSize()
        self.level = 0
        self.x = self.y = 0.0
        self.url = self.error = ""

    @property
    def zoom(self):
        return LEVELS[self.level]

    def pan(self, dx=0, dy=0):
        if not self.level or self.oriented.isEmpty() or self.box.isEmpty():
            self.x = self.y = 0.0
            return
        w, h = self.box.width(), self.box.height()
        iw, ih = self.oriented.width(), self.oriented.height()
        scale = min(w / iw, h / ih) * self.zoom
        mx, my = max(0, (scale * iw - w) / 2), max(0, (scale * ih - h) / 2)
        self.x = max(-mx, min(mx, self.x + dx))
        self.y = max(-my, min(my, self.y + dy))
