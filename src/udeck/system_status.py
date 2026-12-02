"""[INPUT]: 依赖桌面会话 D-Bus 和应用窗口焦点。
[OUTPUT]: 提供只读系统状态快照；后台暂停查询。
[POS]: 将桌面的状态数据传给内置应用的共用顶栏。
[PROTOCOL]: Update this header on change, then check AGENTS.md
"""

import json

from PySide6.QtCore import Property, QObject, QTimer, Signal
from PySide6.QtDBus import QDBusMessage, QDBusPendingCallWatcher


class SystemStatus(QObject):
    changed = Signal()

    def __init__(self, bus, window):
        super().__init__(window)
        self._bus = bus
        self._snapshot = {}
        self._pending = None
        self._timer = QTimer(self)
        self._timer.setInterval(1000)
        self._timer.timeout.connect(self._refresh)
        window.activeChanged.connect(self._update_focus)
        self._update_focus()

    @Property("QVariantMap", notify=changed)
    def snapshot(self):
        return self._snapshot

    def _update_focus(self):
        if self.parent().isActive():
            self._timer.start()
            self._refresh()
        else:
            self._timer.stop()

    def _refresh(self):
        if self._pending is not None:
            return
        message = QDBusMessage.createMethodCall(
            "io.github.zhubby.uDeck", "/io/github/zhubby/uDeck",
            "io.github.zhubby.uDeck.Control", "SystemStatus",
        )
        watcher = QDBusPendingCallWatcher(self._bus.asyncCall(message, 1000), self)
        self._pending = watcher
        watcher.finished.connect(self._received)
        if watcher.isFinished():
            self._received(watcher)

    def _received(self, watcher):
        if watcher is not self._pending:
            return
        self._pending = None
        arguments = watcher.reply().arguments() if not watcher.isError() else []
        watcher.deleteLater()
        try:
            snapshot = json.loads(arguments[0]) if arguments else {}
        except (TypeError, ValueError):
            snapshot = {}
        if not isinstance(snapshot, dict):
            snapshot = {}
        if snapshot != self._snapshot:
            self._snapshot = snapshot
            self.changed.emit()
