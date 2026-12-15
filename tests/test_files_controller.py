"""
[INPUT]: 依赖桌面控制器、内置格式表、隔离目录与异步任务。
[OUTPUT]: 验证音乐、视频和文档关联、安全预览与文件操作。
[POS]: 桌面文件交互回归；真实 QML 布局由独立探针验证。
[PROTOCOL]: Update this header on change, then check AGENTS.md
"""

import json
import threading
import time
from concurrent.futures import Future
from pathlib import Path

import pytest
from PySide6.QtCore import QCoreApplication, QEvent
from PySide6.QtGui import QImage
from test_files_locations_trash import make_trash

from udeck.apps.common.library import EXTENSIONS
from udeck.controller import ShellController
from udeck.core import ConfigStore
from udeck.file_trash import TrashStore
from udeck.mock import MockBackend

SUPPORTED_FILES = [
    (suffix, target)
    for app, target in (("music", "Music"), ("video", "Video"), ("reader", "Reader"), ("photo", "Photo"))
    for suffix in sorted(EXTENSIONS[app])
]


def wait_until(application, predicate, timeout=5):
    deadline = time.monotonic() + timeout
    while not predicate() and time.monotonic() < deadline:
        application.processEvents()
        time.sleep(0.005)
    application.processEvents()
    assert predicate()


@pytest.fixture(scope="session")
def file_application():
    return QCoreApplication.instance() or QCoreApplication([])


@pytest.fixture
def controller(tmp_path, file_application):
    application = file_application
    directory = tmp_path / "files"
    directory.mkdir()
    for name in ("a.txt", "b.txt", "c.txt", "track10.flac", "track2.flac"):
        (directory / name).write_text(name)
    instance = ShellController(MockBackend(), config=ConfigStore(tmp_path / "config.json"), mock=True)
    instance.mock = False
    instance.data["directory"] = str(directory)
    instance.data["files"] = instance.operations.list_directory(directory)
    instance.setPage("files")
    wait_until(application, lambda: not instance.busy)
    yield instance, application, directory
    instance.close()
    instance.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)


def test_rename_keeps_focus_on_the_renamed_item(controller):
    instance, application, directory = controller
    instance.select(0)
    instance._execute_option({"action": "rename", "item": instance._items()[0]})
    instance.editText("z.txt")
    instance.dispatch("accept")
    wait_until(application, lambda: not instance.busy)
    assert instance._items()[instance.navigation.index]["path"] == str(directory / "z.txt")


def test_returning_to_files_refreshes_external_changes(controller):
    instance, application, directory = controller
    instance.setPage("home")
    (directory / "external.txt").write_text("new")
    instance.setPage("files")
    wait_until(application, lambda: any(entry["name"] == "external.txt" for entry in instance._items()))


def test_files_search_filters_files_and_never_switches_to_apps(controller):
    instance, application, directory = controller
    instance.dispatch("search")
    instance.editText("track")
    instance.dispatch("accept")
    assert instance.navigation.page == "files"
    assert [entry["name"] for entry in instance._items()] == ["track2.flac", "track10.flac"]


def test_compact_view_omits_file_arrays_without_changing_external_snapshot(controller):
    instance, application, directory = controller
    public = json.loads(instance.snapshotJson)
    compact = json.loads(instance.viewSnapshotJson)
    assert public["items"] == public["files"]
    assert compact["items"] == []
    assert "files" not in compact
    assert compact["fileState"]["count"] == len(public["items"])
    assert instance.fileModel.rowCount() == len(public["items"])
    instance.setPage("home")
    assert "files" not in json.loads(instance.viewSnapshotJson)


def test_invisible_system_inventory_does_not_increase_desktop_view_payload(controller):
    instance, application, directory = controller
    instance.setPage("home")
    original = instance.viewSnapshotJson
    zones = [f"Region/City_{index}" for index in range(2000)]
    instance.data["timezone"]["zones"] = zones
    assert len(instance.viewSnapshotJson) == len(original), "未显示的系统清单增加了页面更新成本"
    assert json.loads(instance.snapshotJson)["timezone"]["zones"] == zones


def test_bookmarks_and_sort_preferences_survive_other_application_saves(controller):
    instance, application, directory = controller
    stale = ConfigStore(instance.config.path)
    instance.fileAction("bookmark", "")
    instance.fileAction("sort", "size")
    stale.data["focus"]["home"] = 2
    stale.save()
    loaded = ConfigStore(instance.config.path)
    assert str(directory) in loaded.data["fileManager"]["bookmarks"]
    assert loaded.data["fileManager"]["sort"] == "size"


def test_multi_selection_captures_all_paths_and_can_exit_without_changing_clipboard(controller):
    instance, application, directory = controller
    instance.fileAction("selection", "")
    instance.dispatch("accept")
    instance.dispatch("right")
    instance.dispatch("accept")
    instance.fileAction("copy", "")
    assert {Path(path).name for path in instance.clipboard["paths"]} == {"a.txt", "b.txt"}
    instance.dispatch("back")
    assert len(instance.clipboard["paths"]) == 2


def test_batch_keep_both_does_not_overwrite_and_can_run_in_background(controller):
    instance, application, directory = controller
    destination = directory / "destination"
    destination.mkdir()
    (destination / "a.txt").write_text("keep")
    instance.clipboard = {"path": str(directory / "a.txt"), "paths": [str(directory / "a.txt"), str(directory / "b.txt")], "move": False}
    instance._browse(destination)
    wait_until(application, lambda: not instance.busy)
    instance.fileAction("paste-keep", "")
    instance.dispatch("accept")
    instance.setPage("home")
    wait_until(application, lambda: instance.file_task.get("state") in ("completed", "failed"))
    assert instance.file_task["state"] == "completed"
    assert (destination / "a.txt").read_text() == "keep"
    assert (destination / "a (2).txt").read_text() == "a.txt"
    assert (destination / "b.txt").read_text() == "b.txt"
    assert instance.navigation.page == "home"
    assert not instance.busy


def test_completed_task_ignores_progress_queued_by_an_eager_worker(controller):
    instance, application, directory = controller

    class EagerExecutor:
        def submit(self, work):
            future = Future()
            worker = threading.Thread(target=lambda: future.set_result(work()))
            worker.start()
            worker.join()
            return future

        def shutdown(self, **options):
            pass

    instance._file_job_executor.shutdown(wait=True)
    instance._file_job_executor = EagerExecutor()
    destination = directory / 'destination'
    destination.mkdir()
    instance.setPage('home')
    instance._file_start_job('copy', [str(directory / 'a.txt')], str(destination))
    assert instance._file_active()
    wait_until(application, lambda: not instance._file_active())
    assert instance.file_task['state'] == 'completed'
    instance.fileJobProgress.emit((instance.file_task['id'], {'state': 'running', 'doneBytes': 0}))
    application.processEvents()
    assert instance.file_task['state'] == 'completed'
    assert (destination / 'a.txt').read_text() == 'a.txt'


def test_grid_and_breadcrumb_navigation_preserve_global_page_switching(controller):
    instance, application, directory = controller
    instance.dispatch("left")
    assert instance.navigation.index == 0
    assert instance.file_section == "list"
    instance.dispatch("right")
    assert instance.navigation.index == 1
    instance.dispatch("up")
    assert json.loads(instance.viewSnapshotJson)["fileState"]["section"] == "breadcrumbs"
    instance.dispatch("previous-page")
    assert instance.navigation.page == "windows"


def test_empty_selection_never_falls_back_to_current_item(controller):
    instance, application, directory = controller
    instance.fileAction("selection", "")
    assert instance._file_selected() == []
    instance.fileAction("copy", "")
    instance.fileAction("trash", "")
    assert instance.clipboard is None
    assert not instance.modal


def test_filter_clears_hidden_marks_and_keeps_counts_consistent(controller):
    instance, application, directory = controller
    instance.fileAction("select-all", "")
    instance.fileAction("filter", "audio")
    selected = instance._file_selected()
    assert {entry["name"] for entry in selected} == {"track2.flac", "track10.flac"}
    assert len(instance.file_marked) == len(selected) == 2


def test_background_errors_do_not_open_a_modal_or_steal_focus(controller):
    instance, application, directory = controller
    instance.setPage("home")
    instance.file_task = {"id": "background", "action": "copy", "directory": str(directory), "state": "running"}
    instance._file_job_finished(("background", {"state": "failed", "phase": "finished", "completed": [], "skipped": [],
                                              "errors": [{"path": str(directory / "gone"), "reason": "missing"}]}))
    assert not instance.modal
    assert instance.navigation.page == "home"
    instance.fileAction("task", "")
    assert instance.modal["kind"] == "menu"
    assert instance.modal["options"][0]["subtitle"] == "missing"


def test_finishing_move_never_consumes_a_new_clipboard(controller):
    instance, application, directory = controller
    source = str(directory / "a.txt")
    instance._file_job_clipboard = {"path": source, "paths": [source], "move": True}
    instance.clipboard = {"path": source, "paths": [source], "move": True}
    instance.setPage("home")
    instance.file_task = {"id": "move", "action": "move", "directory": str(directory), "state": "running"}
    instance._file_job_finished(("move", {"state": "completed", "phase": "finished", "completed": [{"source": source}],
                                        "skipped": [], "errors": []}))
    assert instance.clipboard["paths"] == [source]


def test_refresh_does_not_leave_breadcrumb_focus(controller):
    instance, application, directory = controller
    instance.dispatch("up")
    instance._refresh_files()
    wait_until(application, lambda: not instance.busy)
    assert instance.file_section == "breadcrumbs"


def test_mock_rename_changes_identity_and_preserves_focus(tmp_path, file_application):
    instance = ShellController(MockBackend(), config=ConfigStore(tmp_path / "mock.json"), mock=True)
    try:
        instance.setPage("files")
        instance.select(0)
        old_path = instance._file_current()["path"]
        instance.fileAction("rename", "")
        instance.editText("renamed")
        instance.dispatch("accept")
        item = instance._file_current()
        assert item["name"] == "renamed"
        assert item["path"] == item["id"] == str(Path(old_path).with_name("renamed"))
        assert instance.fileModel.entries[instance.navigation.index]["name"] == "renamed"
    finally:
        instance.close()
        instance.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)


def test_conflict_replacement_requires_an_extra_confirmation_and_preserves_folders(controller):
    instance, application, directory = controller
    source = directory / "a.txt"
    instance.clipboard = {"path": str(source), "paths": [str(source)], "move": False}
    instance.fileAction("paste", "")
    assert instance.modal["title"] == "Name conflicts"
    replace_index = next(index for index, entry in enumerate(instance.modal["options"]) if entry.get("command") == "confirm-replace")
    instance.chooseModal(replace_index)
    assert instance.modal["kind"] == "confirm" and instance.modal["index"] == 0
    instance.dispatch("accept")
    assert not instance.file_task
    folder = directory / "folder"
    folder.mkdir()
    instance.clipboard = {"path": str(folder), "paths": [str(folder)], "move": False}
    instance.fileAction("paste", "")
    assert not any(entry.get("command") == "confirm-replace" for entry in instance.modal["options"])
    assert source.read_text() == "a.txt" and folder.is_dir()


@pytest.mark.parametrize("command", ["open-with", "open-default", "open-using"])
def test_removed_file_open_commands_never_launch_system_handlers(controller, monkeypatch, command):
    instance, application, directory = controller
    opened = []
    monkeypatch.setattr(instance.operations, "_gio", lambda *args: opened.append(args))
    monkeypatch.setattr(instance.catalog, "launch", lambda *args: opened.append(args))
    instance._file_command(command, "xarchiver.desktop", {"item": instance._file_current()})
    wait_until(application, lambda: not instance.busy)
    assert opened == []
    assert not instance.modal


@pytest.mark.parametrize("name", ["backup.zip", "unknown.xyz", "unsupported.wma", "unsupported.wmv", "game.gba", "launcher.desktop", "script.sh", "note.md", "code.py"])
@pytest.mark.parametrize("entrypoint", ["accept", "menu"])
def test_files_open_in_preview_and_confirmation_cannot_escape(controller, monkeypatch, name, entrypoint):
    instance, application, directory = controller
    path = directory / name
    path.write_text("plain file contents")
    instance.data["files"] = instance.operations.list_directory(directory)
    instance.select(next(i for i, item in enumerate(instance._items()) if item["name"] == name))
    position = instance.navigation.index
    opened = []
    monkeypatch.setattr(instance.operations, "_gio", lambda *args: opened.append(args))
    monkeypatch.setattr(instance.catalog, "launch", lambda *args: opened.append(args))
    if entrypoint == "menu":
        instance.dispatch("context")
        assert not any(option.get("command") == "open-with" for option in instance.modal["options"])
        instance.chooseModal(next(i for i, option in enumerate(instance.modal["options"]) if option.get("action") == "open-file"))
    else:
        instance.dispatch("accept")
    wait_until(application, lambda: not instance.busy)
    assert opened == []
    modal = instance.modal
    assert modal["kind"] == "file-preview"
    assert modal["item"]["path"] == str(path)
    assert not modal.get("canOpen")
    instance.dispatch("accept")
    assert instance.modal is modal
    instance.dispatch("back")
    assert not instance.modal
    assert instance.navigation.index == position


@pytest.mark.parametrize("name, target", [
    ("track.FLAC", "Music"), ("clip.mp4", "Video"), ("book.epub", "Reader"),
    ("book.pdf", "Reader"), ("book.mobi", "Reader"),
])
def test_supported_files_use_the_named_native_application(controller, monkeypatch, name, target):
    instance, application, directory = controller
    path = directory / name
    path.write_bytes(b"fixture")
    launched = []
    monkeypatch.setattr(instance.operations, "_gio", lambda *_args: None)
    monkeypatch.setattr(instance, "_start_application", lambda item, files=(): launched.append((item["id"], tuple(files))))
    item = next(item for item in instance.operations.list_directory(directory) if item["path"] == str(path))
    instance._activate_file(item)
    assert launched == [(f"io.github.zhubby.uDeck.{target}.desktop", (str(path),))]
    assert not instance.modal


@pytest.mark.parametrize("suffix, target", SUPPORTED_FILES)
@pytest.mark.parametrize("uppercase", [False, True], ids=["lowercase", "uppercase"])
@pytest.mark.parametrize("entrypoint", ["accept", "menu"])
@pytest.mark.parametrize("mime", ["system", None, "application/octet-stream", "incorrect-family"])
def test_supported_formats_open_in_their_internal_app_without_mime_dependency(controller, monkeypatch, suffix, target, uppercase, entrypoint, mime):
    instance, application, directory = controller
    path = directory / ("document" + (suffix.upper() if uppercase else suffix))
    path.write_text("file fixture")
    if mime != "system":
        if mime == "incorrect-family":
            mime = "video/mp4" if target == "Music" else "audio/mpeg"
        monkeypatch.setattr("udeck.files.mimetypes.guess_type", lambda *_args: (mime, None))
    instance.data["files"] = instance.operations.list_directory(directory)
    instance.select(next(i for i, item in enumerate(instance._items()) if item["path"] == str(path)))
    launched = []
    monkeypatch.setattr(instance.operations, "_gio", lambda *_args: pytest.fail("System file handler launched"))
    monkeypatch.setattr(instance.catalog, "launch", lambda *_args: pytest.fail("Desktop application launched"))
    monkeypatch.setattr(instance, "_start_application", lambda item, files=(): launched.append((item["id"], tuple(files))))
    if entrypoint == "menu":
        instance.dispatch("context")
        assert not any(option.get("command") == "open-with" for option in instance.modal["options"])
        instance.chooseModal(next(i for i, option in enumerate(instance.modal["options"]) if option.get("action") == "open-file"))
    else:
        instance.dispatch("accept")
    wait_until(application, lambda: not instance.busy)
    assert launched == [(f"io.github.zhubby.uDeck.{target}.desktop", (str(path),))]
    assert not instance.modal


@pytest.mark.parametrize("suffix, target", SUPPORTED_FILES)
@pytest.mark.parametrize("uppercase", [False, True], ids=["lowercase", "uppercase"])
@pytest.mark.parametrize("mime", ["system", None, "application/octet-stream", "incorrect-family"])
def test_supported_format_preview_confirms_internal_open_without_mime_dependency(controller, monkeypatch, suffix, target, uppercase, mime):
    instance, application, directory = controller
    path = directory / ("document" + (suffix.upper() if uppercase else suffix))
    path.write_text("reader fixture")
    if mime != "system":
        if mime == "incorrect-family":
            mime = "video/mp4" if target == "Music" else "audio/mpeg"
        monkeypatch.setattr("udeck.files.mimetypes.guess_type", lambda *_args: (mime, None))
    instance.data["files"] = instance.operations.list_directory(directory)
    instance.select(next(i for i, item in enumerate(instance._items()) if item["path"] == str(path)))
    launched = []
    monkeypatch.setattr(instance.operations, "_gio", lambda *_args: pytest.fail("System file handler launched"))
    monkeypatch.setattr(instance.catalog, "launch", lambda *_args: pytest.fail("Desktop application launched"))
    monkeypatch.setattr(instance, "_start_application", lambda item, files=(): launched.append((item["id"], tuple(files))))
    instance.fileAction("preview", "")
    wait_until(application, lambda: not instance.busy)
    assert launched == []
    assert instance.modal["kind"] == "file-preview"
    assert instance.modal["item"]["path"] == str(path)
    assert instance.modal["canOpen"]
    if suffix == ".txt" and mime == "system":
        assert instance.modal["previewType"] == "text"
        assert instance.modal["previewText"] == "reader fixture"
    instance.dispatch("accept")
    assert launched == [(f"io.github.zhubby.uDeck.{target}.desktop", (str(path),))]
    assert not instance.modal


def test_native_file_preview_offers_only_the_internal_target(controller, monkeypatch):
    instance, application, directory = controller
    item = next(item for item in instance._items() if item["name"] == "track2.flac")
    launched = []
    monkeypatch.setattr(instance.operations, "_gio", lambda *_args: None)
    monkeypatch.setattr(instance, "_start_application", lambda item, files=(): launched.append((item["id"], tuple(files))))
    instance._file_preview(item)
    wait_until(application, lambda: not instance.busy)
    assert instance.modal["canOpen"]
    instance.dispatch("accept")
    assert not instance.modal
    assert launched == [("io.github.zhubby.uDeck.Music.desktop", (item["path"],))]


@pytest.mark.parametrize("name", ["track2.flac", "clip.mp4", "a.txt", "旅行 01.WEBP"])
def test_missing_native_application_falls_back_to_details(controller, monkeypatch, name):
    instance, application, directory = controller
    (directory / name).write_bytes(b"fixture")
    instance.applications = []
    item = next(item for item in instance.operations.list_directory(directory) if item["name"] == name)
    opened = []
    monkeypatch.setattr(instance.operations, "_gio", lambda *args: opened.append(args))
    monkeypatch.setattr(instance.catalog, "launch", lambda *args: opened.append(args))
    instance._activate_file(item)
    wait_until(application, lambda: not instance.busy)
    assert not opened
    assert instance.modal["kind"] == "file-preview"
    assert not instance.modal.get("canOpen")
    assert "not installed" in str(instance.modal["openNotice"])


@pytest.mark.parametrize("name", ["track2.flac", "clip.mp4", "a.txt", "旅行 01.WEBP"])
def test_file_symlink_never_launches_a_native_target(controller, monkeypatch, name):
    instance, application, directory = controller
    (directory / name).write_bytes(b"fixture")
    path = directory / ("link" + Path(name).suffix)
    path.symlink_to(directory / name)
    item = next(item for item in instance.operations.list_directory(directory) if item["path"] == str(path))
    monkeypatch.setattr(instance, "_start_application", lambda *_args, **_kw: pytest.fail("Link target launched"))
    monkeypatch.setattr(instance.operations, "_gio", lambda *_args: None)
    instance._activate_file(item)
    wait_until(application, lambda: not instance.busy)
    assert instance.modal["previewType"] == "metadata"
    assert not instance.modal.get("canOpen")


def test_photo_explicit_preview_offers_internal_open(controller):
    instance, application, directory = controller
    path = directory / "picture.png"
    image = QImage(32, 16, QImage.Format.Format_RGB32)
    image.fill(0xEDB866)
    assert image.save(str(path))
    item = next(item for item in instance.operations.list_directory(directory) if item["path"] == str(path))
    assert instance._file_application({**item, "trash": True}) is None
    instance._file_preview(item)
    wait_until(application, lambda: not instance.busy)
    assert instance.modal["previewType"] == "image"
    assert instance.modal["canOpen"]
    assert instance.modal["previewImage"].startswith("data:image/png;base64,")


def test_directory_activation_stays_in_the_file_manager(controller):
    instance, application, directory = controller
    path = directory / "folder"
    path.mkdir()
    instance._activate_file({"name": path.name, "path": str(path), "directory": True})
    wait_until(application, lambda: not instance.busy)
    assert instance.data["directory"] == str(path)
    assert not instance.modal


def test_busy_scan_discards_stale_results_and_opens_the_latest_requested_folder(controller, monkeypatch):
    instance, application, directory = controller
    first, second = directory / "first", directory / "second"
    first.mkdir()
    second.mkdir()
    (second / "latest.txt").write_text("latest")
    started, release = threading.Event(), threading.Event()
    read = instance.operations.list_directory

    def delayed(path, hidden=False):
        if Path(path) == first:
            started.set()
            assert release.wait(5)
        return read(path, hidden)

    monkeypatch.setattr(instance.operations, "list_directory", delayed)
    instance._browse(first)
    assert started.wait(5)
    instance._browse(second)
    release.set()
    wait_until(application, lambda: not instance.busy and instance.data["directory"] == str(second))
    assert [entry["name"] for entry in instance.data["files"]] == ["latest.txt"]


def test_selected_file_watcher_refreshes_metadata_without_losing_focus(controller):
    instance, application, directory = controller
    instance.select(1)
    selected = instance._file_current()["path"]
    Path(selected).write_bytes(b"changed" * 100)
    wait_until(application, lambda: any(entry["path"] == selected and entry["size"] == 700 for entry in instance.data["files"]))
    assert instance._file_current()["path"] == selected


def test_trash_location_restores_a_selected_item_via_a_real_background_job(controller):
    instance, application, directory = controller
    original = directory / "restored.txt"
    root = make_trash(directory, original)
    instance.trash_store = TrashStore(roots=[{"path": str(root), "top": str(directory), "home": True}])
    instance._browse("trash:///")
    wait_until(application, lambda: not instance.busy)
    assert instance._file_current()["trash"]
    instance.fileAction("restore", "")
    instance.chooseModal(1)
    instance.dispatch("accept")
    wait_until(application, lambda: instance.file_task.get("state") in ("completed", "failed"))
    assert instance.file_task["state"] == "completed"
    assert original.read_text() == "recovered content"
    assert instance.trash_store.entries() == []


def test_unmount_is_blocked_while_a_transfer_uses_the_device(controller):
    instance, application, directory = controller
    instance.file_task = {"id": "busy", "state": "running", "sources": [str(directory / "a.txt")], "directory": ""}
    with pytest.raises(ValueError, match="file task"):
        instance._file_unmount({"path": str(directory)})


def test_leaving_an_unmounted_location_clears_its_search_and_selection(controller, monkeypatch):
    instance, application, directory = controller
    instance.file_query = "a"
    instance.file_selection = True
    instance.file_marked = {instance._file_current()["id"]}
    monkeypatch.setattr(instance, "_run", lambda *arguments, **options: None)
    instance._file_unmount({"path": str(directory)})
    assert instance.data["directory"] == str(Path.home())
    assert instance.file_query == ""
    assert not instance.file_marked and not instance.file_selection


def test_opening_the_current_location_enters_the_list_but_refresh_does_not(controller):
    instance, application, directory = controller
    instance._file_places_base = [{"path": str(directory), "name": "Current folder", "id": "current"}]
    instance.dispatch("up")
    instance.fileAction("locations", "")
    instance.dispatch("accept")
    wait_until(application, lambda: not instance.busy)
    assert instance.file_section == "list"


@pytest.mark.parametrize("columns, start, action, target", [
    (4, 0, "left", 0), (4, 0, "right", 1), (4, 3, "right", 3),
    (4, 1, "down", 5), (4, 5, "up", 1), (4, 7, "down", 10),
    (4, 10, "right", 10), (4, 10, "down", 10),
    (5, 4, "right", 4), (5, 4, "down", 9), (5, 9, "down", 10),
])
def test_icon_grid_navigation_moves_rows_and_stops_at_edges(controller, columns, start, action, target):
    instance, application, directory = controller
    for index in range(6):
        (directory / f"extra{index}.txt").write_text("grid")
    instance._browse(directory)
    wait_until(application, lambda: not instance.busy)
    instance.setFileGridColumns(columns)
    instance.select(start)
    instance.dispatch(action)
    assert instance.navigation.index == target
    assert instance.file_section == "list"


def test_grid_resize_preserves_current_file_and_marks(controller):
    instance, application, directory = controller
    instance.setFileGridColumns(4)
    instance.select(3)
    instance.fileAction("mark", "")
    selected = instance._file_current()["id"]
    instance.setFileGridColumns(5)
    assert instance._file_current()["id"] == selected
    assert instance.file_marked == {selected}
    instance.dispatch("right")
    assert instance.navigation.index == 4


def test_locations_menu_keeps_bookmarks_trash_and_unmount_reachable(controller):
    instance, application, directory = controller
    instance.fileAction("bookmark", "")
    instance._file_places_base.append({"id": "usb", "path": "/media/demo/USB", "name": "USB",
                                      "details": "12 GiB free", "mount": True})
    instance.dispatch("context")
    assert instance.modal["options"][0]["command"] == "locations"
    instance.dispatch("accept")
    locations = instance.modal["options"]
    assert any(option.get("value") == str(directory) for option in locations)
    assert any(option.get("value") == "trash:///" for option in locations)
    assert any(option.get("subtitle") == "12 GiB free · /media/demo/USB" for option in locations)
    for _step in range(len(locations) - 1):
        instance.dispatch("down")
    instance.dispatch("accept")
    assert len(instance.modal["options"]) == 1
    assert instance.modal["options"][0]["place"]["id"] == "usb"
    instance.dispatch("accept")
    assert instance.modal["kind"] == "confirm"
    assert instance.modal["option"]["command"] == "unmount-confirm"


def test_compact_bulk_confirmation_keeps_operation_payload_out_of_qml(controller):
    instance, application, directory = controller
    instance.data["files"] = [{"id": str(directory / str(index)), "path": str(directory / str(index)),
                               "name": str(index), "directory": False} for index in range(1000)]
    instance._publish()
    instance.fileAction("select-all", "")
    instance.fileAction("trash", "")
    public = json.loads(instance.snapshotJson)
    compact = json.loads(instance.viewSnapshotJson)
    assert len(public["modal"]["option"]["items"]) == 1000
    assert "option" not in compact["modal"] and "items" not in compact["modal"]
    assert len(instance.viewSnapshotJson.encode()) < 30000


def test_user_requested_file_jobs_report_their_actual_completion_sound(controller):
    instance, application, directory = controller
    destination = directory / "destination"
    destination.mkdir()
    source = str(directory / "a.txt")
    instance.clipboard = {"path": source, "paths": [source], "move": False}
    instance._browse(destination)
    wait_until(application, lambda: not instance.busy)
    events = []
    instance.soundRequested.connect(events.append)
    instance.fileAction("paste", "")
    instance.dispatch("accept")
    wait_until(application, lambda: not instance._file_active())
    assert instance.file_task["state"] == "completed"
    assert events[-1] == "success"


def test_immediately_completed_file_job_publishes_after_the_starting_interaction(controller, monkeypatch):
    instance, application, directory = controller
    destination = directory / "destination"
    destination.mkdir()
    source = str(directory / "a.txt")
    instance.clipboard = {"path": source, "paths": [source], "move": False}
    instance._browse(destination)
    wait_until(application, lambda: not instance.busy)

    def completed_submit(work):
        future = Future()
        future.set_result(work())
        return future

    monkeypatch.setattr(instance._file_job_executor, "submit", completed_submit)
    events = []
    instance.soundRequested.connect(events.append)
    instance.fileAction("paste", "")
    assert instance._file_active(), "The completed future bypassed the GUI completion queue"
    assert events == ["open"]
    wait_until(application, lambda: not instance._file_active())
    assert instance.file_task["state"] == "completed"
    assert events == ["open", "success"]
    assert (destination / "a.txt").read_text() == "a.txt"
