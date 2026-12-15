"""[INPUT]: 依赖临时图片、Qt 事件循环与应用打开入口。
[OUTPUT]: 验证直接打开、切换、返回和临时数据隔离。
[POS]: Photo 与 Files 之间的打开协议回归。
[PROTOCOL]: Update this header on change, then check AGENTS.md
"""

import json
import time
from copy import deepcopy

import pytest
from PySide6.QtGui import QImage

from udeck.apps.common.state import AppState
from udeck.apps.photo.controller import PhotoController
from udeck.apps.runtime import AppControl


def wait_for(app, condition):
    deadline = time.monotonic() + 4
    while not condition() and time.monotonic() < deadline:
        app.processEvents()
        time.sleep(.005)
    assert condition()


@pytest.fixture
def external(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    (tmp_path / "sub").mkdir()
    for name in ("2.PNG", "10.png", "sub/2.PNG"):
        assert QImage(60, 40, QImage.Format.Format_RGB32).save(str(tmp_path / name))
    c = PhotoController(tmp_path / "state", tmp_path / "settings.json")
    c.isolated = True
    c.viewport(120, 100)
    yield c, AppControl(c, lambda: None, [], time.monotonic())
    c.close()


def test_external_does_not_add_source(qt_application, tmp_path, external):
    c, control = external
    before = deepcopy(c.store.data)
    path = tmp_path / "2.PNG"
    assert control.Open(json.dumps({"files": [str(path)]})) == ""
    assert c.page == "viewer" and c.current["path"] == str(path)
    assert not c.photoView["canNext"] and c.photoView["total"] is None
    c.dispatch("accept")
    wait_for(qt_application, lambda: c.photoView["total"] == 2 and c.photoView["url"])
    assert c.photoView["zoom"] == 1.5
    c.dispatch("next-tab")
    assert c.current["title"] == "10"
    c.dispatch("back")
    assert c.external is None and c.page == "library"
    c.close()
    saved = AppState("photo", tmp_path / "state")
    for key in ("sources", "index", "recent", "focus"):
        assert saved.data[key] == before[key]
    assert not (tmp_path / "cache/udeck/photo").exists()
    assert not c.images.published


def test_replace_request_and_disconnect(qt_application, tmp_path, external):
    c, control = external
    control.open_files([(tmp_path / "10.png").as_uri()])
    control.open_files([str(tmp_path / "sub/2.PNG")])
    wait_for(qt_application, lambda: c.photoView["total"] == 1)
    assert c.current["title"] == "2"
    (tmp_path / "sub").rename(tmp_path / "gone")
    c.poll()
    assert c.external is None and c.page == "library" and c.notice


def test_reject_nonlocal_and_links(tmp_path, external):
    c, control = external
    link = tmp_path / "link.png"
    link.symlink_to(tmp_path / "10.png")
    for value in ("", "file://remote/tmp/a.jpg", "https://example.org/a.jpg", "2.PNG", str(link)):
        assert control.Open(json.dumps({"files": [value]}))
    assert not c.library.sources and c.external is None


def test_warm_gallery_focus_and_late_desktop_reply(qt_application, external, tmp_path, monkeypatch):
    c, control = external
    replies = []
    monkeypatch.setattr("udeck.apps.photo.controller.activate_files", lambda _, callback: replies.append(callback))
    c.isolated = False
    c.library.add(tmp_path)
    wait_for(qt_application, lambda: not c.library.pending)
    selection = c.selected
    control.open_files([str(tmp_path / "10.png")])
    wait_for(qt_application, lambda: c.photoView["total"] == 2)
    c.dispatch("back")
    assert c.selected == selection
    control.open_files([str(tmp_path / "sub/2.PNG")])
    replies[0](False)
    assert c.external and c.page == "viewer"
    c.dispatch("back")
    replies[1](True)
    assert c.selected == selection and c.page == "library"


def test_siblings_failure_keeps_target(qt_application, external, tmp_path, monkeypatch):
    c, control = external

    def unavailable(*_):
        raise OSError

    monkeypatch.setattr("udeck.apps.photo.external.siblings", unavailable)
    control.open_files([str(tmp_path / "2.PNG")])
    wait_for(qt_application, lambda: c.notice and c.photoView["url"])
    assert c.photoView["total"] == 1 and not c.photoView["canNext"]


def test_cold_temporary_open_preserves_unset_focus(tmp_path, external):
    c, control = external
    from udeck.apps.photo.files import photo_item, photo_source

    src = photo_source(tmp_path)
    c.library.sources = [src]
    c.library.items = [photo_item(src, tmp_path / "10.png")]
    control.open_files([str(tmp_path / "2.PNG")])
    c.close()
    assert not c.store.data["focus"]
