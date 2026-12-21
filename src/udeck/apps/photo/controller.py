"""[INPUT]: 依赖共享应用外壳、照片索引、解码调度和视口几何。
[OUTPUT]: 提供图库标签、焦点、大图浏览和指针操作。
[POS]: Photo 的界面控制器。图库行与持久索引分离。
[PROTOCOL]: Update this header on change, then check AGENTS.md
"""

from pathlib import Path

from PySide6.QtCore import Property, QSize, QThreadPool, Signal, Slot

from udeck.apps.common.controller import AppController
from udeck.i18n import Msg, render, tr
from udeck.sounds import interaction
from udeck.text_input import composing_action_blocked

from .external import External, activate_files
from .images import PhotoImages
from .library import LIMIT, PhotoLibrary
from .view import LEVELS, View

ERRORS = {"format": Msg.PHOTO_FORMAT, "corrupt": Msg.PHOTO_CORRUPT,
          "decoder": Msg.PHOTO_DECODER, "too_large": Msg.PHOTO_TOO_LARGE, "changed": Msg.PHOTO_CHANGED}
DIRECTIONS = {"left": (1, 0), "right": (-1, 0), "up": (0, 1), "down": (0, -1)}


class PhotoController(AppController):
    photoViewChanged = Signal()

    def __init__(self, directory=None, language_path=None):
        super().__init__("photo", directory, language_path)
        self.view = View()
        self.images = PhotoImages(self)
        self.images.ready.connect(self._ready)
        self.images.expired.connect(self._expire_thumbnail)
        self._restore_focus()
        self._range = None
        self._warnings = []
        self.external = None
        self._started = False
        self._generation = 0

    def start(self):
        if not self._started:
            self._started = True
            super().start()

    def open_external(self, value):
        request = External(value)
        self._release_external()
        self.clear_menus()
        self.external = request
        self.notice = self.error = ""
        self.page = "viewer"
        self._show(request.target)
        self.publish()
        request.result.ready.connect(self._siblings_ready)
        QThreadPool.globalInstance().start(request)

    @Slot(object, object)
    def _siblings_ready(self, request, rows):
        if request is not self.external or self._closed:
            return
        if not request.source.available():
            self.source_lost(request.source.id)
            return
        request.pending = False
        target = request.target
        index = next((i for i, row in enumerate(rows)
                      if row["id"] == target["id"] and row["version"] == target["version"]), None)
        if index is None:
            self.notice = tr(Msg.PHOTO_SIBLINGS)
        else:
            request.rows, request.index = rows, index
        self._request_view()
        self.publish()

    def _release_external(self):
        self._generation += 1
        if self.external:
            self.external.cancel.set()
            self.external = None
            self.images.clear_temporary()

    def return_to_files(self):
        self._release_external()
        self._leave_viewer()
        self.notice = ""
        self.publish()
        generation = self._generation

        def completed(accepted):
            if not accepted and not self._closed and generation == self._generation:
                self.start()

        if self.isolated:
            completed(False)
        else:
            activate_files(self, completed)

    def poll(self):
        language = self.language
        super().poll()
        if language != self.language:
            self.photoViewChanged.emit()
        if self.external and not self.external.source.available():
            self.source_lost(self.external.source.id)

    def create_library(self, app):
        return PhotoLibrary(self.store, self)

    def tabs(self):
        return [tr(Msg.ALL_PHOTOS)] + [Path(s.path).name or s.path for s in self.library.sources]

    def _key(self):
        return self.library.sources[self.tab - 1].id if self.tab else "all"

    def _restore_focus(self):
        self.selected = self._wanted = self.store.data["focus"].get(self._key(), "")
        self.scroll_y = self.store.data["positions"].get(self._key(), 0.0)

    def _save_focus(self):
        if not self.selected and not self._wanted:
            return
        key = self._key()
        self.store.data["focus"][key] = self._wanted or self.selected
        self.store.data["positions"][key] = self.scroll_y

    def persist(self):
        if not self._started:
            return
        self._save_focus()
        self.store.save()

    @Slot(int)
    @interaction
    def setTab(self, index):
        if self.page != "library" or self.menus or not 0 <= index < len(self.tabs()) or index == self.tab:
            return
        self.feedback("open")
        self.images.clear()
        self._save_focus()
        self.tab = index
        self._restore_focus()
        self._range = None
        self.publish()

    def rows(self):
        rows = self.library.visible_rows(self._key() if self.tab else "")
        return [dict(r, cover="", photoError="") for r in rows]

    def _reconcile_rows(self, rows):
        for row in rows:
            index = self._card_model.by_id.get(row["id"])
            if index is not None:
                previous = self._card_model.entries[index]
                if previous["version"] == row["version"]:
                    row["cover"] = previous["cover"]
        if self._wanted and any(r["id"] == self._wanted for r in rows):
            self.selected = self._wanted
            self._wanted = ""
        elif not self.library.pending:
            self._wanted = ""
        super()._reconcile_rows(rows)
        self._range = None

    def extra_state(self):
        empty = Msg.PHOTO_EMPTY
        if self.library.pending:
            empty = Msg.SCANNING
        elif not self.library.sources:
            empty = Msg.PHOTO_MISSING
        elif self._key() in self.library.unavailable or len(self.library.unavailable) == len(self.library.sources):
            empty = Msg.SOURCE_DISCONNECTED
        return {"photoScrollY": self.scroll_y, "photoEmpty": tr(empty), "photoWarnings": self._warnings}

    def _library_changed(self):
        limited = self.library.truncated
        self._warnings = [tr(Msg.PHOTO_LIMIT, source=Path(s.path).name, limit=LIMIT)
                          for s in self.library.sources if s.id in limited]
        self._row_revision += 1
        old_range = self._range
        self._view_rows()
        if self.page == "library" and old_range:
            self.gridRange(*old_range[:4], self.scroll_y)
        if self.page == "viewer" and not self.external:
            if not self.selected:
                self._leave_viewer()
            else:
                row = self._rows[self.selectedIndex]
                if row["id"] != self.current["id"] or row["version"] != self.current["version"]:
                    self._show(row)
                else:
                    self._request_view()
        self.publish()

    def sources_menu(self):
        super().sources_menu()
        self.menus[-1]["title"] = tr(Msg.PHOTO_SOURCES)
        self.publish()

    def cancel_scan(self):
        self.library.cancel_scan()
        self.scanCancelled.emit()
        self.pop_menu()

    @Slot(int, int, int, int, float)
    def gridRange(self, first, last, width, height, y):
        if self.page != "library" or min(width, height) <= 0 or self._closed:
            return
        self.scroll_y = max(0., y)
        key = first, last, width, height, self.columns
        if key != self._range:
            self._range = key
            self.images.grid(self._rows, first, last, self.columns, QSize(width, height))

    @Slot(int, int)
    def viewport(self, width, height):
        box = QSize(width, height)
        if box != self.view.box:
            self.view.box = box
            self.view.pan()
            self._request_view()

    @Slot(float, float)
    def pan(self, dx, dy):
        if self.page == "viewer" and not self.menus:
            self.view.pan(dx, dy)
            self.photoViewChanged.emit()

    @Slot(bool)
    def foreground(self, active):
        self.images.foreground(active)
        if active:
            self._range = None
            self._request_view()

    @Slot(str, str, object, str)
    def _ready(self, identifier, url, oriented, error):
        if self.page == "viewer":
            if self.current and self.current["id"] == identifier:
                v = self.view
                v.url, v.oriented, v.error = url, oriented, error
                v.pan()
                self.photoViewChanged.emit()
            return
        self._set_thumbnail(identifier, url, error)

    @Slot(str, str)
    def _expire_thumbnail(self, identifier, url):
        index = self._card_model.by_id.get(identifier)
        if index is not None and self._card_model.entries[index]["cover"] == url:
            self._set_thumbnail(identifier, "", "")

    def _set_thumbnail(self, identifier, url, error):
        model = self._card_model
        index = model.by_id.get(identifier)
        if index is not None:
            row = model.entries[index]
            if (row["cover"], row["photoError"]) != (url, error):
                updated = dict(row, cover=url, photoError=error)
                # A model reset shares the list. Let the model detect the change
                # before replacing its row and notifying the view.
                if self._rows is not model.entries:
                    self._rows[index] = updated
                model.update_entry(index, updated)

    def _sequence(self):
        if self.external:
            return self.external.rows, self.external.index
        return self._rows, self.selectedIndex

    @Property("QVariantMap", notify=photoViewChanged)
    def photoView(self):
        v = self.view
        rows, index = self._sequence()
        error = render(tr(ERRORS[v.error]), self.language) if v.error else ""
        total = None if self.external and self.external.pending else len(rows)
        return {"url": v.url, "error": error, "number": index + 1, "total": total,
                "zoom": v.zoom, "x": v.x, "y": v.y, "canPrev": index > 0,
                "canNext": 0 <= index < len(rows) - 1,
                "canZoomIn": not error and v.level < len(LEVELS) - 1, "canZoomOut": v.level > 0}

    def _request_view(self):
        if self.page == "viewer" and not self._closed:
            rows, index = self._sequence()
            if not self.view.box.isEmpty() and index >= 0:
                self.images.viewer(rows, index, self.view.box, self.view.zoom, temporary=bool(self.external))
            self.photoViewChanged.emit()

    def _show(self, row):
        self.current = row
        self.view.reset()
        self.images.clear()
        self._request_view()

    def open_item(self, identifier):
        index = self._card_model.by_id.get(identifier)
        if index is None:
            return
        self._wanted = ""
        self.selected, self.page = identifier, "viewer"
        self._show(self._rows[index])
        self.publish()

    def _leave_viewer(self):
        self.images.clear()
        self.view.reset()
        self.current, self.page = None, "library"
        self._range = None
        self.photoViewChanged.emit()

    @Slot(str)
    @interaction
    def dispatch(self, action):
        if self.menus or composing_action_blocked(self, action):
            return super().dispatch(action)
        self.error = ""
        if self.page == "viewer":
            self.viewer_action(action)
        elif action == "accept" and not self._rows:
            self.prompt(tr(Msg.FOLDER_PATH), self.library.add, str(Path.home()),
                        tr(Msg.FILES_STAY_IN_THEIR_ORIGINAL_LOCATION))
        elif action == "quick-settings":
            self.sources_menu()
        elif action != "context":
            if action in DIRECTIONS:
                self._wanted = ""
            super().dispatch(action)

    def viewer_action(self, action):
        v = self.view
        if action == "back":
            self.feedback("back")
            if self.external:
                return self.return_to_files()
            self._leave_viewer()
            self.publish()
        elif action in ("accept", "context"):
            level = v.level + (1 if action == "accept" else -1)
            if 0 <= level < len(LEVELS) and not (v.error and level > v.level):
                self.feedback("accept")
                v.level = level
                v.pan()
                self._request_view()
        elif v.level and action in DIRECTIONS:
            dx, dy = DIRECTIONS[action]
            step = min(v.box.width(), v.box.height()) / 10
            self.pan(step * dx, step * dy)
        elif action in ("left", "right", "previous-tab", "next-tab"):
            rows, index = self._sequence()
            index += -1 if action in ("left", "previous-tab") else 1
            if 0 <= index < len(rows):
                self.feedback("navigate")
                if self.external:
                    self.external.index = index
                else:
                    self.selected = rows[index]["id"]
                self._show(rows[index])
                self.publish()

    def source_lost(self, source_id):
        self.images.discard(source_id)
        if self.current and self.current["sourceId"] == source_id:
            self._release_external()
            self._leave_viewer()
            self.start()
        super().source_lost(source_id)
        self._request_view()

    def close(self):
        self._release_external()
        self.images.close()
        super().close()
