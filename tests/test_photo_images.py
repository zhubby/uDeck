"""[INPUT]: 依赖真实 Qt 图像与受控解码。
[OUTPUT]: 检查缓存预算、临时浏览和过期请求。
[POS]: 后台图片任务回归。
[PROTOCOL]: Update this header on change, then check AGENTS.md
"""

import time

from PySide6.QtCore import QSize
from PySide6.QtGui import QImage

from udeck.apps.photo.cache import FrameCache
from udeck.apps.photo.files import photo_item, photo_source
from udeck.apps.photo.images import PhotoImages


def test_eviction():
    cache = FrameCache(limit=800)
    for key in ("current", "next", "visible"):
        cache.put(key, QImage(10, 10, QImage.Format.Format_RGB32), prefetch=key == "next")
    assert cache.get("next").isNull()
    assert not cache.get("current").isNull()
    assert cache.bytes_used == 800


def test_temporary_and_superseded(qt_application, tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    rows = []
    for n in range(4):
        path = tmp_path / f"{n}.png"
        assert QImage(120, 80, QImage.Format.Format_RGB32).save(str(path))
        rows.append(photo_item(photo_source(tmp_path), path))
    images = PhotoImages()
    results = []
    images.ready.connect(lambda *args: results.append(args))
    try:
        for index in (0, 3, 1):
            images.viewer(rows, index, QSize(60, 40), 1, temporary=True)
        deadline = time.monotonic() + 4
        while not results and time.monotonic() < deadline:
            qt_application.processEvents()
            time.sleep(.005)
        assert results and all(r[0] == rows[1]["id"] and r[1] for r in results)
        assert not (tmp_path / "cache/udeck/photo").exists()
    finally:
        images.close()
    assert not images.published and not images.frames.bytes_used


def test_promote_prefetched_frame():
    cache = FrameCache(limit=400)
    image = QImage(10, 10, QImage.Format.Format_RGB32)
    cache.put("first", image, prefetch=True)
    cache.get("first", promote=True)
    assert not cache.put("second", image, prefetch=True)
    assert not cache.get("first").isNull()
