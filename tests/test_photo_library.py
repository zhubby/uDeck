"""[INPUT]: 依赖受控扫描与真实临时目录。
[OUTPUT]: 校验首屏、撤销和来源上限。
[POS]: 照片库回归。
[PROTOCOL]: Update this header on change, then check AGENTS.md
"""

import threading
import time

import pytest
from PySide6.QtCore import QThreadPool

from udeck.apps.common.state import AppState
from udeck.apps.photo import library
from udeck.apps.photo.files import open_verified, photo_item, photo_source


def test_cancel_after_first_batch(qt_application, tmp_path, monkeypatch):
    source = photo_source(tmp_path)
    for n in range(16):
        (tmp_path / f"{n}.jpg").write_bytes(b"hello")
    lib = library.PhotoLibrary(AppState("photo", tmp_path))
    lib.sources = [source]
    resume = threading.Event()
    monkeypatch.setattr(library, "photo_digest", lambda *_: resume.wait(5) and "ok")
    try:
        lib.refresh()
        stop = time.monotonic() + 3
        while not lib.visible_rows() and time.monotonic() < stop:
            qt_application.processEvents()
            time.sleep(.005)
        assert len(lib.visible_rows()) >= 15 and not lib.items
        with open_verified(lib.visible_rows()[0]) as stream:
            assert stream.read() == b"hello"
        lib.cancel_scan()
        assert not lib.visible_rows()
    finally:
        resume.set()
        QThreadPool.globalInstance().waitForDone(5000)
        qt_application.processEvents()
    assert not lib.items and not lib.pending


@pytest.mark.parametrize("count", [20000, 20001])
def test_source_limit(count, tmp_path, monkeypatch):
    def candidates(*_):
        for n in range(count):
            yield dict(path=str(n), relative=str(n), version=[1])
    monkeypatch.setattr(library, "candidates", candidates)
    monkeypatch.setattr(library, "photo_digest", lambda *_: "digest")
    batches = []
    rows, truncated = library.scan_photos(photo_source(tmp_path), lambda: False, {}, batches.append, 12)
    assert len(batches[0]) == 12 and len(rows) == 20000
    assert truncated == (count > 20000)


def test_overlap(tmp_path):
    sub = tmp_path / "sub"
    sub.mkdir()
    path = sub / "same.jpg"
    path.touch()
    lib = library.PhotoLibrary(AppState("photo", tmp_path))
    lib.sources = [photo_source(tmp_path), photo_source(sub)]
    lib.items = [photo_item(s, path) for s in lib.sources]
    assert lib.visible_rows() == lib.items[:1]
    assert lib.visible_rows(lib.sources[1].id) == lib.items[1:]


def test_new_batch_visible_with_warm_index(tmp_path):
    lib = library.PhotoLibrary(AppState("photo", tmp_path))
    src = photo_source(tmp_path)
    lib.sources = [src]
    for name in ("2.png", "10.png"):
        (tmp_path / name).touch()
    lib.items = [photo_item(src, tmp_path / "10.png")]
    lib.batches[src.id] = [photo_item(src, tmp_path / "2.png")]
    assert [row["title"] for row in lib.visible_rows()] == ["2", "10"]
    lib.cancel_scan()
    assert lib.visible_rows() == lib.items


def test_scan_batches_coalesce_after_first_paint(qt_application, tmp_path, monkeypatch):
    lib = library.PhotoLibrary(AppState("photo", tmp_path))
    published = []
    lib.changed.connect(lambda: published.append(time.monotonic()))
    monkeypatch.setattr(lib, "_active", lambda *_: True)
    (tmp_path / "image.jpg").write_bytes(b"image")
    row = photo_item(photo_source(tmp_path), tmp_path / "image.jpg")
    lib._batch(1, "source", [row])
    assert len(published) == 1
    lib._batch(1, "source", [row])
    lib._batch(1, "source", [row])
    assert len(published) == 1
    deadline = time.monotonic() + 1
    while len(published) < 2 and time.monotonic() < deadline:
        qt_application.processEvents()
        time.sleep(.005)
    assert len(published) == 2
    lib.close()
    assert not lib._batch_timer.isActive()


def test_unchanged_scan_publishes_only_new_versions(tmp_path):
    source = photo_source(tmp_path)
    for n in range(16):
        (tmp_path / f"{n}.jpg").write_bytes(b"original")
    old = {r["path"]: r for r in library.candidates(source, lambda: False)}
    (tmp_path / "9.jpg").write_bytes(b"updated file")
    batches = []
    rows, _ = library.scan_photos(source, lambda: False, old, batches.extend, 15)
    assert len(rows) == 16
    assert [row["title"] for row in batches] == ["9"]
