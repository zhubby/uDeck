"""
[INPUT]: 依赖共享应用生命周期、Qt 标签模型和 URL 解析。
[OUTPUT]: 提供地址解析、页面导航策略、标签状态与桌面返回。
[POS]: 浏览器控制边界；拒绝系统协议和原生选择器。
[PROTOCOL]: Update this header on change, then check AGENTS.md
"""

import re
import uuid
from pathlib import Path
from urllib.parse import quote_plus, urlsplit

from PySide6.QtCore import (
    Property,
    QAbstractListModel,
    QCoreApplication,
    QEventLoop,
    QModelIndex,
    QObject,
    QStandardPaths,
    Qt,
    Signal,
    Slot,
)

from udeck.apps.common.controller import AppController
from udeck.i18n import Msg, tr
from udeck.sounds import interaction


def address_url(value):
    text = value.strip()
    if not text:
        return "about:blank"
    if re.match(r"^[a-zA-Z][a-zA-Z\d+.-]*:", text) and not re.match(r"^[\w.-]+:\d+(/|$)", text):
        parsed = urlsplit(text)
        if (parsed.scheme not in ("http", "https") or not parsed.hostname
                or parsed.username is not None or parsed.password is not None):
            raise ValueError(tr(Msg.ONLY_HTTP_AND_HTTPS_ADDRESSES_ARE_ALLOWED))
        return text
    if not any(c.isspace() for c in text) and ("." in text.split("/")[0] or text.startswith("localhost")):
        return "https://" + text
    return "https://duckduckgo.com/?q=" + quote_plus(text)


class BrowserTab(QObject):
    def __init__(self, url="about:blank", identifier=None, parent=None):
        super().__init__(parent)
        self.identifier = identifier or uuid.uuid4().hex
        self.initial_url = url
        self.url, self.title = url, ""
        self.loading, self.error, self.can_back = False, "", False

    @Property(str, constant=True)
    def tabId(self):
        return self.identifier

    @Property(str, constant=True)
    def initialUrl(self):
        return self.initial_url


class TabModel(QAbstractListModel):
    def __init__(self, tabs, parent):
        super().__init__(parent)
        self.tabs = tabs

    def rowCount(self, parent=QModelIndex()):  # noqa: B008
        return 0 if parent.isValid() else len(self.tabs)

    def roleNames(self):
        return {Qt.ItemDataRole.UserRole: b"tabObject"}

    def data(self, index, role=Qt.ItemDataRole.UserRole):
        if index.isValid() and role == Qt.ItemDataRole.UserRole and 0 <= index.row() < len(self.tabs):
            return self.tabs[index.row()]

    def append(self, tab):
        self.beginInsertRows(QModelIndex(), len(self.tabs), len(self.tabs))
        self.tabs.append(tab)
        self.endInsertRows()

    def remove(self, index):
        self.beginRemoveRows(QModelIndex(), index, index)
        self.tabs.pop(index)
        self.endRemoveRows()


class BrowserController(AppController):
    tabsChanged = Signal()
    cancelDownload = Signal(int)

    def __init__(self, directory=None, language_path=None):
        super().__init__("browser", directory, language_path)
        self.page = "browser"
        self.web_mode, self.reading_text = "navigation", ""
        self.web_generation = 0
        self.reading_request = None
        self.download_prompt = None
        self.downloads = {}
        self.closed.connect(self.cancel_download_prompt)
        self.web_tabs = []
        self.tab_model = TabModel(self.web_tabs, self)
        self.current_tab = ""
        self.zoom = float(self.store.data["preferences"].get("zoom", 1.0))
        for entry in self.store.data["tabs"][:12]:
            if isinstance(entry, dict) and isinstance(entry.get("url"), str):
                try:
                    self.new_tab(address_url(entry["url"]) if entry["url"] != "about:blank" else "about:blank")
                except ValueError:
                    continue
        if not self.web_tabs:
            self.new_tab()

    @Property("QVariantList", notify=tabsChanged)
    def webTabs(self):
        return self.web_tabs

    @Property(QObject, constant=True)
    def browserModel(self):
        return self.tab_model

    @Property(str, constant=True)
    def profilePath(self):
        return str(self.store.path.parent / "browser-profile")

    def tabs(self):
        return [tab.title or (tr(Msg.NEW_TAB) if tab.url == "about:blank" else tab.url) for tab in self.web_tabs]

    def active_tab(self):
        return next((tab for tab in self.web_tabs if tab.identifier == self.current_tab), None)

    def new_tab(self, url="about:blank"):
        if len(self.web_tabs) >= 12:
            raise ValueError(tr(Msg.CLOSE_A_TAB_BEFORE_OPENING_ANOTHER_12_TAB_LIMIT))
        self.invalidate_web_actions()
        self.web_mode, self.reading_text = "navigation", ""
        self.start_index = 0
        tab = BrowserTab(url, parent=self)
        self.current_tab = tab.identifier
        self.tab = len(self.web_tabs)
        self.tab_model.append(tab)
        self.tabsChanged.emit()
        self.publish()

    @Slot(str)
    def closeTab(self, identifier):
        tab = next((t for t in self.web_tabs if t.identifier == identifier), None)
        if not tab:
            return
        self.invalidate_web_actions()
        index = self.web_tabs.index(tab)
        if len(self.web_tabs) == 1:
            self.new_tab()
        elif self.current_tab == identifier:
            neighbor = self.web_tabs[index + 1] if index + 1 < len(self.web_tabs) else self.web_tabs[index - 1]
            self.current_tab = neighbor.identifier
            self.web_mode, self.reading_text = "navigation", ""
            self.start_index = 0
        self.tab_model.remove(index)
        self.tab = next(i for i, t in enumerate(self.web_tabs) if t.identifier == self.current_tab)
        self.tabsChanged.emit()
        tab.deleteLater()
        self.persist()
        self.publish()

    @Slot(int)
    def setTab(self, index):
        if 0 <= index < len(self.web_tabs):
            self.invalidate_web_actions()
            self.tab = index
            self.current_tab = self.web_tabs[index].identifier
            self.web_mode, self.reading_text = "navigation", ""
            self.start_index = 0
            self.publish()

    def send(self, operation, **values):
        import json

        if operation in ("reload", "stop", "forward", "back"):
            self.invalidate_web_actions()
        self.webAction.emit(operation, json.dumps({"id": self.current_tab,
                                                  "generation": self.web_generation, **values}))

    def invalidate_web_actions(self):
        self.web_generation += 1
        self.reading_request = None

    @Slot(str, int, result=bool)
    def acceptsWebResult(self, identifier, generation):
        return identifier == self.current_tab and generation == self.web_generation and not self.menus

    def navigate(self, text):
        url = address_url(text)
        self.invalidate_web_actions()
        self.send("navigate", url=url)
        self.web_mode = "navigation"

    @Slot(str, str, result=bool)
    def allowNavigation(self, identifier, url):
        if not any(tab.identifier == identifier for tab in self.web_tabs):
            return False
        try:
            parsed = urlsplit(url)
            if (parsed.scheme in ("http", "https") and parsed.hostname
                    and parsed.username is None and parsed.password is None
                    or parsed.scheme in ("data", "blob")
                    or parsed.scheme == "about" and parsed.path in ("blank", "srcdoc")):
                return True
        except ValueError:
            pass
        self.error = tr(Msg.ONLY_HTTP_AND_HTTPS_ADDRESSES_ARE_ALLOWED)
        self.publish()
        return False

    @Slot(str)
    def systemDialogBlocked(self, identifier):
        if any(tab.identifier == identifier for tab in self.web_tabs):
            self.error = tr(Msg.WEB_PAGE_SYSTEM_DIALOGS_ARE_DISABLED)
            self.publish()

    @Slot(str, str, str, bool, bool, str)
    def webUpdated(self, identifier, url, title, loading, can_back, error):
        tab = next((t for t in self.web_tabs if t.identifier == identifier), None)
        if tab is None:
            return
        if identifier == self.current_tab and (url != tab.url or loading and not tab.loading):
            self.invalidate_web_actions()
        tab.url, tab.title, tab.loading, tab.can_back, tab.error = url, title, loading, can_back, error
        if not loading and not error and url.startswith(("https://", "http://")):
            self.store.data["history"] = [{"url": url, "title": title}] + [
                e for e in self.store.data["history"] if e.get("url") != url][:199]
        self.publish()

    @Slot(str, str, int)
    def readingReady(self, identifier, text, generation=-1):
        if (self.acceptsWebResult(identifier, generation)
                and self.reading_request == generation):
            self.reading_request = None
            self.reading_text = text
            self.web_mode = "reading"
            self.publish()

    @Slot(str, bool)
    def webInput(self, identifier, editing):
        if identifier == self.current_tab:
            self.web_mode = "text" if editing else "navigation"
            self.publish()

    def extra_state(self):
        tab = self.active_tab()
        return {"currentTab": self.current_tab, "webMode": self.web_mode,
                "url": tab.url if tab else "about:blank", "webTitle": tab.title if tab else "",
                "loading": bool(tab and tab.loading), "webError": tab.error if tab else "",
                "zoom": self.zoom, "readingText": self.reading_text, "startIndex": self.start_index}

    def context(self):
        self.menu(tr(Msg.BROWSER_ACTIONS), [
            (tr(Msg.ADDRESS_OR_SEARCH), lambda: self.command("address")),
            (tr(Msg.NEW_TAB), self.open_new_tab),
            (tr(Msg.BOOKMARKS), lambda: self.saved_menu(False)),
            (tr(Msg.HISTORY), lambda: self.saved_menu(True)),
            (tr(Msg.BOOKMARK_THIS_PAGE), self.bookmark),
            (tr(Msg.INTERACTION_MODE), self.mode_menu),
            (tr(Msg.RELOAD), lambda: self.send("reload")),
            (tr(Msg.CLOSE_TAB), self.close_active)])

    def open_new_tab(self):
        self.new_tab()
        self.clear_menus()

    def close_active(self):
        self.closeTab(self.current_tab)
        self.clear_menus()

    def bookmark(self):
        tab = self.active_tab()
        if tab.url.startswith(("http://", "https://")):
            self.store.data["bookmarks"][tab.url] = tab.title or tab.url
            self.persist()
        self.pop_menu()

    def saved_menu(self, history):
        entries = self.store.data["history"] if history else [
            {"url": url, "title": title} for url, title in self.store.data["bookmarks"].items()]
        self.menu(tr(Msg.HISTORY) if history else tr(Msg.BOOKMARKS), [
            (e["title"] or e["url"], lambda url=e["url"]: self.saved_actions(url, history), e["url"])
            for e in entries], "" if entries else tr(Msg.NO_SAVED_PAGES_YET))

    def saved_actions(self, url, history):
        self.menu(url, [(tr(Msg.OPEN), lambda: self.open_saved(url)),
                        (tr(Msg.REMOVE), lambda: self.remove_saved(url, history))])

    def open_saved(self, url):
        self.navigate(url)
        self.clear_menus()

    def remove_saved(self, url, history):
        if history:
            self.store.data["history"] = [e for e in self.store.data["history"] if e["url"] != url]
        else:
            self.store.data["bookmarks"].pop(url, None)
        self.persist()
        self.pop_menu()
        self.pop_menu()
        self.saved_menu(history)

    def mode_menu(self):
        self.menu(tr(Msg.INTERACTION_MODE), [self.setting_option(tr(key), lambda mode=mode: self.set_mode(mode), icon,
                                                               navigate=False, current=mode == self.web_mode)
                  for key, mode, icon in ((Msg.LINK_NAVIGATION, "navigation", "insert-link"),
                                         (Msg.READING, "reading", "accessories-ebook-reader"),
                                         (Msg.VIRTUAL_POINTER, "pointer", "input-mouse"),
                                         (Msg.TEXT_INPUT, "text", "input-keyboard"))], settings=True)

    def set_mode(self, mode):
        self.invalidate_web_actions()
        self.clear_menus()
        if mode == "reading":
            self.reading_request = self.web_generation
            self.send("reading")
        else:
            self.web_mode = mode
            self.send("mode", mode=mode)
        self.publish()

    @Slot(str)
    @interaction
    def dispatch(self, action):
        returned_home = False
        if self.menus or action in ("context", "quick-settings", "previous-tab", "next-tab"):
            return super().dispatch(action)
        if action == "back":
            if self.web_mode != "navigation":
                self.set_mode("navigation")
            elif self.active_tab().can_back:
                self.send("back")
            else:
                self.return_trace.begin()
                self.return_trace.mark('backRequested')
                self.desktop("Home")
                self.return_trace.mark('dispatchStateUpdated')
                returned_home = True
        elif action in ("up", "down", "left", "right", "accept"):
            if self.active_tab().url == "about:blank":
                if action == "accept":
                    self.command("address" if self.start_index == 0 else "bookmarks")
                elif action in ("up", "down"):
                    self.start_index = 0 if action == "up" else 1
            else:
                self.send("input", action=action, mode=self.web_mode)
        if returned_home:
            self.return_trace.mark('dispatchPublished')
            return
        self.publish()

    @Slot(str)
    @interaction
    def command(self, command):
        if command == "address":
            if not self.menus or self.menus[-1].get("submit") != self.navigate:
                self.prompt(tr(Msg.ADDRESS_OR_SEARCH), self.navigate,
                            "" if self.active_tab().url == "about:blank" else self.active_tab().url)
        elif command in ("reload", "stop", "forward", "back"):
            self.send(command)
        elif command == "bookmarks":
            self.saved_menu(False)
        elif command == "new-tab":
            self.attempt(self.open_new_tab)
        else:
            super().command(command)
        self.publish()

    def settings_options(self):
        modes = {"navigation": Msg.LINK_NAVIGATION, "reading": Msg.READING,
                 "pointer": Msg.VIRTUAL_POINTER, "text": Msg.TEXT_INPUT}
        return [self.setting_option(tr(Msg.PAGE_ZOOM), self.zoom_menu, "zoom-in", f"{self.zoom:.0%}"),
                self.setting_option(tr(Msg.INTERACTION_MODE), self.mode_menu, "input-mouse", tr(modes[self.web_mode]))]

    def zoom_menu(self):
        self.menu(tr(Msg.PAGE_ZOOM), [self.setting_option(f"{z:.0%}", lambda z=z: self.set_zoom(z), "zoom-in",
                                                        navigate=False, current=z == self.zoom)
                                    for z in (0.8, 1, 1.25, 1.5, 2)])

    def set_zoom(self, value):
        self.zoom = value
        self.persist()
        self.pop_menu()

    @Slot(str, str, int)
    def permission(self, identifier, origin, feature):
        self.menu(tr(Msg.WEBSITE_PERMISSION), [
            (tr(Msg.DENY), lambda: self.permission_answer(identifier, origin, feature, False)),
            (tr(Msg.ALLOW_THIS_TIME), lambda: self.permission_answer(identifier, origin, feature, True))], origin)

    def permission_answer(self, identifier, origin, feature, allow):
        import json

        if any(t.identifier == identifier for t in self.web_tabs):
            self.webAction.emit("permission", json.dumps({"id": identifier, "origin": origin,
                                                         "feature": feature, "allow": allow}))
        self.pop_menu()

    def persist(self):
        self.store.data["tabs"] = [{"url": t.url} for t in self.web_tabs]
        self.store.data["preferences"]["zoom"] = self.zoom
        super().persist()

    @Slot(str)
    def openLink(self, url):
        self.attempt(lambda: self.new_tab(address_url(url)))

    @Slot(str, float, float)
    def webClick(self, identifier, x, y):
        from PySide6.QtCore import QPoint
        from PySide6.QtTest import QTest

        if (identifier != self.current_tab or not self.window or not self.window.isActive()
                or self.menus or not (0 <= x < self.window.width() and 0 <= y < self.window.height())):
            return
        # WebEngine needs QPA delivery to update mouse-button state and trusted history.
        # QTest's public QWindow API supplies that path, scoped to this foreground window.
        QTest.mouseClick(self.window, Qt.MouseButton.LeftButton, pos=QPoint(round(x), round(y)))

    @Slot(str)
    def webKey(self, action):
        from PySide6.QtTest import QTest

        key = {"left": Qt.Key.Key_Left, "right": Qt.Key.Key_Right, "up": Qt.Key.Key_Up,
               "down": Qt.Key.Key_Down, "accept": Qt.Key.Key_Return}.get(action)
        if self.window and self.window.isActive() and key and not self.menus:
            QTest.keyClick(self.window, key)

    @Slot(str, result=str)
    def navigationScript(self, action):
        import json

        return "(" + Path(__file__).with_name("navigation.js").read_text() + ")(" + json.dumps(action) + ")"

    @Slot(str, str, str, result="QVariantMap")
    def confirmDownload(self, filename, url, identifier):
        if self.download_prompt or identifier != self.current_tab:
            return {}
        root = Path(QStandardPaths.writableLocation(QStandardPaths.StandardLocation.DownloadLocation))
        name = Path(filename.replace("\\", "/")).name
        if name in ("", ".", ".."):
            name = "download"
        def unused_name():
            candidate = name
            while (root / candidate).exists():
                candidate = Path(name).stem + "-" + uuid.uuid4().hex[:8] + Path(name).suffix
            return candidate
        proposed_name = unused_name()
        result = {}
        def accept():
            root.mkdir(parents=True, exist_ok=True)
            result.update(directory=str(root), name=unused_name() if (root / proposed_name).exists() else proposed_name)
            self.pop_menu()
        self.menu(tr(Msg.DOWNLOAD_THIS_FILE_PROMPT), [(tr(Msg.DOWNLOAD), accept), (tr(Msg.CANCEL), self.pop_menu)],
                  url + "\n" + str(root / proposed_name), owner=identifier)
        menu = self.menus[-1]
        loop = QEventLoop(self)
        self.download_prompt = loop
        def dismissed():
            if identifier != self.current_tab or not any(entry is menu for entry in self.menus):
                loop.quit()
        self.changed.connect(dismissed)
        application = QCoreApplication.instance()
        application.aboutToQuit.connect(loop.quit)
        try:
            # Qt deletes an unaccepted request when downloadRequested returns.
            # Keep that QML handler alive while the existing modal receives input.
            loop.exec()
        finally:
            self.changed.disconnect(dismissed)
            application.aboutToQuit.disconnect(loop.quit)
            self.download_prompt = None
            self.remove_download_menu(menu)
            loop.deleteLater()
        return result

    def cancel_download_prompt(self):
        if self.download_prompt:
            self.download_prompt.quit()

    def remove_download_menu(self, menu):
        if any(entry is menu for entry in self.menus):
            self.menus.remove(menu)
            for row in menu["options"]:
                self._callbacks.pop(row["id"], None)
            self.publish()

    @Slot(int, str)
    def downloadStarted(self, identifier, path):
        self.menu(tr(Msg.DOWNLOAD), [(tr(Msg.CANCEL_DOWNLOAD), lambda: self.cancelDownload.emit(identifier))], path)
        self.downloads[identifier] = self.menus[-1]

    @Slot(int, int, str)
    def downloadFinished(self, identifier, state, reason):
        menu = self.downloads.pop(identifier, None)
        if menu is None:
            return
        self.remove_download_menu(menu)
        self.notice = (tr(Msg.DOWNLOAD_COMPLETE) if state == 2 else tr(Msg.DOWNLOAD_CANCELED) if state == 3
                       else tr(Msg.DOWNLOAD_FAILED_ERROR, error=reason))
        self.publish()

    def close(self):
        self.cancel_download_prompt()
        for identifier in list(self.downloads):
            self.cancelDownload.emit(identifier)
        super().close()
