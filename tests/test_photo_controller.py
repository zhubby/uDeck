"""[INPUT]: 临时照片与 Qt 应用。
[OUTPUT]: 检查缩放、切换、菜单和返回焦点。
[POS]: Photo 手柄分派回归。
[PROTOCOL]: Update this header on change, then check AGENTS.md
"""

import time

import pytest
from PySide6.QtCore import QSize
from PySide6.QtGui import QImage
from PySide6.QtTest import QSignalSpy

from udeck.apps.photo.controller import PhotoController
from udeck.apps.photo.files import photo_item, photo_source


@pytest.fixture
def gallery(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    c = PhotoController(tmp_path, tmp_path / "settings.json")
    c.isolated = True
    src = photo_source(tmp_path)
    c.library.sources = [src]
    for n in range(5):
        path = tmp_path / f"{n}.png"
        assert QImage(160, 80, QImage.Format.Format_RGB32).save(str(path))
        c.library.items.append(photo_item(src, path))
    c._library_changed()
    yield c
    c.close()


def test_back_keeps_last_photo(gallery):
    c = gallery
    c.select(c.library.items[2]["id"])
    for action in ["accept", "right", "next-tab", "accept", "next-tab"]:
        c.dispatch(action)
    assert c.photoView["number"] == 5 and c.photoView["zoom"] == 1.5
    c.dispatch("back")
    assert c.page == "library" and c.selectedIndex == 4
    c.dispatch("quick-settings")
    c.dispatch("back")
    assert not c.menus and c.selectedIndex == 4
    c.dispatch("next-tab")
    c.select(c.library.items[1]["id"])
    c.dispatch("previous-tab")
    assert c.selectedIndex == 4


def test_pan_and_reset(gallery):
    c = gallery
    c.viewport(100, 100)
    c.dispatch("accept")
    c.view.oriented = QSize(160, 80)
    c.dispatch("accept")
    spy = QSignalSpy(c.cardModel.modelReset)
    c.pan(500, -200)
    assert c.photoView["x"] == 25 and c.photoView["y"] == 0
    assert spy.count() == 0
    for _ in range(6):
        c.dispatch("accept")
    assert not c.photoView["canZoomIn"]
    c.dispatch("next-tab")
    assert c.photoView["zoom"] == 1 and c.photoView["x"] == 0
    assert c.photoView["number"] == 2


def test_grid_restore_and_refresh(gallery):
    c = gallery
    c.setColumns(4)
    for _ in range(4):
        c.dispatch("right")
    assert c.selectedIndex == 3
    c.dispatch("down")
    c.gridRange(0, 4, 32, 24, 12)
    c.setTab(1)
    assert c.scroll_y == 0
    c.setTab(0)
    assert c.scroll_y == 12 and c.selectedIndex == 4
    c.dispatch("accept")
    c.source_lost("other")
    assert c.page == "viewer" and c.photoView["number"] == 5
    c.library.items.pop()
    c._library_changed()
    assert c.current["id"] == c.library.items[-1]["id"]
    c.library.items.clear()
    c._library_changed()
    assert c.page == "library" and not c.current


def test_vertical_pan_and_menu(gallery):
    c = gallery
    c.viewport(100, 100)
    c.dispatch("quick-settings")
    c.dispatch("accept")
    assert c.menus[-1]["input"]
    c.dispatch("back")
    c.dispatch("back")
    c.dispatch("accept")
    c.view.oriented = QSize(80, 160)
    c.dispatch("accept")
    c.pan(-250, 500)
    assert c.view.x == 0 and c.view.y == 25
    c.dispatch("context")
    assert c.view.y == 0 and not c.photoView["canZoomOut"]


def test_thumbnail_updates_refresh_cached_role_and_notify_once(gallery):
    model = gallery.cardModel
    index = model.index(0, 0)
    identifier = model.entries[0]["id"]
    assert model.data(index, model.entry_role)["cover"] == ""
    changed = QSignalSpy(model.dataChanged)
    url = "image://photo/thumbnail"
    gallery._set_thumbnail(identifier, url, "")
    assert model.data(index, model.entry_role)["cover"] == url
    assert gallery._rows[0]["cover"] == url
    assert changed.count() == 1
    gallery._set_thumbnail(identifier, url, "")
    gallery._expire_thumbnail(identifier, "image://photo/old")
    assert changed.count() == 1
    gallery._expire_thumbnail(identifier, url)
    assert model.data(index, model.entry_role)["cover"] == ""
    assert gallery._rows[0]["cover"] == ""
    assert changed.count() == 2


def test_eviction_clears_only_the_expired_thumbnail(qt_application, gallery):
    c = gallery
    c.images.frames.limit = 160 * 80 * 4
    c.images.foreground(False)
    for index in (0, 1, 0):
        c.gridRange(index, index, 160, 80, 0)
        deadline = time.monotonic() + 3
        while c.images.job and time.monotonic() < deadline:
            qt_application.processEvents()
            time.sleep(.005)
        assert c.cardModel.entries[index]["cover"]
        assert not c.cardModel.entries[1-index]["cover"]
