"""[INPUT]: 使用真实 Qt 图片插件和本地照片。
[OUTPUT]: 检查首帧、方向、实际格式与分配上限。
[POS]: 后台解码层测试。
[PROTOCOL]: Update this header on change, then check AGENTS.md
"""

import pytest
from PySide6.QtCore import QSize
from PySide6.QtGui import QImage

from udeck.apps.photo.cache import ThumbnailCache
from udeck.apps.photo.decode import decode
from udeck.apps.photo.files import photo_item, photo_source


def sample(path, fmt):
    image = QImage(80, 40, QImage.Format.Format_RGB32)
    image.fill(0xff227755)
    assert image.save(str(path), fmt)


@pytest.mark.parametrize("suffix", ["JPG", "jpeg", "BMP", "png", "WEBP"])
def test_decode(tmp_path, suffix):
    path = tmp_path / ("sample." + suffix)
    sample(path, suffix.upper())
    raw = path.read_bytes()
    frame = decode(photo_item(photo_source(tmp_path), path), QSize(20, 20), crop=False, budget=1 << 20)
    assert frame.image.size() == QSize(20, 10)
    assert path.read_bytes() == raw


def test_oriented_thumbnail(tmp_path):
    path = tmp_path / "side.JPG"
    sample(path, "JPEG")
    raw = path.read_bytes()
    exif = bytes.fromhex("45786966000049492a0008000000010012010300010000000600000000000000")
    path.write_bytes(raw[:2] + b"\xff\xe1" + (len(exif)+2).to_bytes(2, "big") + exif + raw[2:])
    row = photo_item(photo_source(tmp_path), path)
    frame = decode(row, QSize(20, 20), crop=False, budget=1 << 20)
    assert frame.oriented == QSize(40, 80)
    assert frame.image.size() == QSize(10, 20)


def test_bad_images(tmp_path):
    path = tmp_path / "bad.bmp"
    for fmt, reason in (("JPEG", "format"), ("BMP", "too_large"), (None, "corrupt")):
        if fmt:
            sample(path, fmt)
        else:
            path.write_bytes(b"broken")
        with pytest.raises(ValueError, match=reason):
            decode(photo_item(photo_source(tmp_path), path), QSize(20, 20), crop=True, budget=100)


def test_cache_depth_obeys_budget(tmp_path):
    size = QSize(10, 10)
    path = tmp_path / "small.png"
    assert QImage(size, QImage.Format.Format_RGB32).save(str(path))
    row = photo_item(photo_source(tmp_path), path)
    cache = ThumbnailCache(tmp_path, 1 << 20)
    assert QImage(size, QImage.Format.Format_RGBA64).save(str(cache.path(row, 0, size)))
    frame = decode(row, size, crop=True, budget=400, cache=cache)
    assert frame.image.sizeInBytes() <= 400
