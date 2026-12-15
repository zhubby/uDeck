"""[INPUT]: 读取核验过的文件描述符和目标视口尺寸。
[OUTPUT]: 返回校正方向后的首帧与原始显示尺寸。
[POS]: 后台解码边界，拒绝伪装格式和超预算帧。
[PROTOCOL]: Update this header on change, then check AGENTS.md
"""

from dataclasses import dataclass

from PySide6.QtCore import QFile, QIODevice, QSize, Qt
from PySide6.QtGui import QImage, QImageIOHandler, QImageReader

from .files import open_verified


@dataclass(frozen=True)
class Frame:
    image: QImage
    oriented: QSize
    transform: int


def _target(reader, size, box, crop, budget, transform):
    mode = Qt.AspectRatioMode.KeepAspectRatioByExpanding if crop else Qt.AspectRatioMode.KeepAspectRatio
    target = size.scaled(box, mode).boundedTo(size).expandedTo(QSize(1, 1))
    jpeg = bytes(reader.format()) in (b"jpeg", b"jpg") and reader.supportsOption(
        QImageIOHandler.ImageOption.ScaledSize)
    depth = QImage.toPixelFormat(reader.imageFormat()).bitsPerPixel()
    bpp = max(4, (depth + 7) // 8) if depth else 16
    while True:
        divisor = 1
        while jpeg and divisor < 8 and size.width() >= target.width() * divisor * 2 and (
                size.height() >= target.height() * divisor * 2):
            divisor *= 2
        work = ((size.width() + divisor - 1) // divisor) * ((size.height() + divisor - 1) // divisor)
        copies = int(target != size) + int(bool(transform))
        if (work + copies * target.width() * target.height()) * bpp <= budget:
            return target
        if target == QSize(1, 1) or (not jpeg and work * bpp > budget):
            raise ValueError("too_large")
        target = QSize(max(1, target.width() // 2), max(1, target.height() // 2))


def decode(item, box, *, crop, budget, cache=None, cancelled=lambda: False):
    with open_verified(item) as stream:
        device = QFile()
        if not device.open(stream.fileno(), QIODevice.OpenModeFlag.ReadOnly):
            raise OSError(device.errorString())
        try:
            reader = QImageReader(device)
            reader.setDecideFormatFromContent(True)
            expected = item["format"].lower()
            expected = "jpeg" if expected == "jpg" else expected
            if expected.encode() not in {bytes(f) for f in reader.supportedImageFormats()}:
                raise ValueError("decoder")
            if not reader.canRead():
                raise ValueError("corrupt")
            if bytes(reader.format()).lower() != expected.encode():
                raise ValueError("format")
            raw = reader.size()
            if raw.isEmpty() or box.isEmpty():
                raise ValueError("corrupt")
            transform = reader.transformation().value
            swap = bool(transform & QImageIOHandler.Transformation.TransformationRotate90.value)
            size = raw.transposed() if swap else raw
            target = _target(reader, size, box, crop, budget, transform)
            if crop and cache:
                path = cache.path(item, transform, target)
                cached = cache.load(path, target, budget)
                if not cached.isNull():
                    return Frame(cached, size, transform)
            if cancelled():
                raise InterruptedError
            reader.setAutoTransform(True)
            reader.setScaledSize(target.transposed() if swap else target)
            image = reader.read()
            if image.isNull():
                raise ValueError("corrupt")
            if image.sizeInBytes() > budget:
                raise ValueError("too_large")
        finally:
            device.close()
    if crop and cache and not cancelled():
        cache.store(path, image, cancelled)
    return Frame(image, size, transform)
