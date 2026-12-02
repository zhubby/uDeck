"""[INPUT]: 依赖原始会话模型、轮次状态和 Qt 过滤代理。
[OUTPUT]: 提供聊天历史与正式回复前的等待状态。
[POS]: 只改变展示，不改变持久化记录和 ACP 事件位置。
[PROTOCOL]: Update this header on change, then check AGENTS.md
"""

from PySide6.QtCore import Property, QSortFilterProxyModel, Signal


class ChatTimeline(QSortFilterProxyModel):
    waitingChanged = Signal()

    def __init__(self, chat, parent):
        super().__init__(parent)
        self._chat = chat
        self._waiting = False
        self.setSourceModel(chat.model)
        chat.changed.connect(self._refresh_waiting)
        chat.model.rowsInserted.connect(self._refresh_waiting)
        chat.model.rowsRemoved.connect(self._refresh_waiting)
        chat.model.modelReset.connect(self._refresh_waiting)
        chat.model.dataChanged.connect(self._refresh_waiting)

    def filterAcceptsRow(self, row, parent):
        entry = self._chat.model.rows[row]
        kind = entry.get("kind")
        if kind in {"thought", "session_info"}:
            return False
        return not (kind == "result" and entry.get("status") == "end_turn"
                    and not entry.get("detail") and not entry.get("blocks"))

    @Property(bool, notify=waitingChanged)
    def waiting(self):
        return self._waiting

    def _refresh_waiting(self, *_args):
        waiting = self._chat.state == "sending"
        if waiting:
            for row in reversed(self._chat.model.rows):
                if row.get("origin"):
                    continue
                if row.get("kind") == "agent" and (row.get("text", "").strip() or row.get("blocks")):
                    waiting = False
                    break
                if row.get("kind") in {"user", "result"}:
                    break
        if waiting != self._waiting:
            self._waiting = waiting
            self.waitingChanged.emit()
