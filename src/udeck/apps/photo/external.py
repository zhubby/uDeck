"""[INPUT]: 接收 Files 的本地路径与桌面会话总线。
[OUTPUT]: 先提供目标照片，再提交当前目录的有序照片列表。
[POS]: 临时打开请求独占取消标志，绕过持久图库。
[PROTOCOL]: Update this header on change, then check AGENTS.md
"""

import threading
from pathlib import Path

from PySide6.QtCore import QObject, QRunnable, QUrl, Signal
from PySide6.QtDBus import QDBusConnection, QDBusMessage, QDBusPendingCallWatcher

from udeck.i18n import Msg, tr

from .files import ordered, photo_item, photo_source, verify
from .library import candidates


def siblings(source, cancelled):
    return ordered(candidates(source, cancelled, recursive=False))


class Result(QObject):
    ready = Signal(object, object)


class External(QRunnable):
    def __init__(self, value):
        super().__init__()
        url = QUrl(value)
        if url.scheme():
            if not url.isLocalFile() or url.authority() or url.hasQuery() or url.hasFragment():
                raise ValueError(tr(Msg.CHOOSE_A_LOCAL_FILE))
            value = url.toLocalFile()
        path = Path(value)
        if not path.is_absolute() or value.startswith("//"):
            raise ValueError(tr(Msg.CHOOSE_A_LOCAL_FILE))
        self.source = photo_source(path.parent)
        self.target = photo_item(self.source, path)
        self.rows = [self.target]
        self.index = 0
        self.pending = True
        self.cancel = threading.Event()
        self.result = Result()

    def run(self):
        try:
            rows = siblings(self.source, self.cancel.is_set)
            verify(self.target)
        except (OSError, ValueError, RecursionError):
            rows = []
        if not self.cancel.is_set():
            self.result.ready.emit(self, rows)


def activate_files(parent, completed):
    bus = QDBusConnection.sessionBus()
    if not bus.isConnected():
        completed(False)
        return
    msg = QDBusMessage.createMethodCall("io.github.zhubby.uDeck", "/io/github/zhubby/uDeck",
                                        "io.github.zhubby.uDeck.Control", "GlobalAction")
    msg.setArguments(["files"])
    watcher = QDBusPendingCallWatcher(bus.asyncCall(msg, 1500), parent)
    handled = False

    def finished(call):
        nonlocal handled
        if not handled:
            handled = True
            completed(not call.isError() and call.reply().arguments() == [True])
            call.deleteLater()

    watcher.finished.connect(finished)
    if watcher.isFinished():
        finished(watcher)
