"""[INPUT]: 依赖原始会话模型、轮次状态和 Qt 过滤代理。
[OUTPUT]: 提供正式聊天、待确认操作与回复前动态活动摘要。
[POS]: 只改变展示，不改变持久化记录和 ACP 事件位置。
[PROTOCOL]: Update this header on change, then check AGENTS.md
"""

from PySide6.QtCore import Property, QSortFilterProxyModel, Signal

from udeck.i18n import render


class ChatTimeline(QSortFilterProxyModel):
    waitingChanged = Signal()
    activityChanged = Signal()

    def __init__(self, chat, parent):
        super().__init__(parent)
        self._chat = chat
        self._waiting = False
        self._activity = {}
        self._latest_user = None
        self._auth_row = None
        self.setSourceModel(chat.model)
        chat.changed.connect(self._refresh_waiting)
        chat.model.rowsInserted.connect(self._refresh_waiting)
        chat.model.rowsRemoved.connect(self._refresh_waiting)
        chat.model.modelReset.connect(self._reset_activity)
        chat.model.dataChanged.connect(self._refresh_waiting)
        chat.activityChanged.connect(self._update_activity)

    def filterAcceptsRow(self, row, parent):
        entry = self._chat.model.rows[row]
        kind = entry.get("kind")
        if entry.get("origin"):
            return False
        if kind in {"user", "agent"}:
            return bool(entry.get("text", "").strip() or entry.get("blocks"))
        if kind in {"request", "permission", "elicitation"}:
            return entry.get("status") in {"pending", "in_progress", "failed", "error"}
        if kind == "auth":
            return entry is self._auth_row and bool(entry.get("blocks"))
        return kind == "result" and entry.get("status", "") not in {"end_turn", "completed", ""}

    @Property(bool, notify=waitingChanged)
    def waiting(self):
        return self._waiting

    @Property(str, notify=activityChanged)
    def activityText(self):
        text = render(self._activity.get("text", ""), self._chat.model.language)
        return " ".join(text[-512:].split())[-220:]

    @Property(str, notify=activityChanged)
    def activityKind(self):
        return self._activity.get("kind", "thought")

    @Property(str, notify=activityChanged)
    def activityStatus(self):
        return self._activity.get("status", "")

    def _update_activity(self, row):
        if not row.get("origin") and row.get("kind") in {"thought", "tool", "terminal"}:
            self._refresh_waiting()
            if self._waiting:
                activity = {key: row.get(key, "") for key in ("kind", "text", "status")}
                if activity != self._activity:
                    self._activity = activity
                    self.activityChanged.emit()

    def _reset_activity(self):
        self._activity = {}
        self._latest_user = None
        self.activityChanged.emit()
        self._refresh_waiting()

    def _refresh_waiting(self, *_args):
        auth = next((row for row in reversed(self._chat.model.rows) if row.get("kind") == "auth"), None
                    ) if self._chat.state == "auth" else None
        if auth is not self._auth_row:
            self._auth_row = auth
            self.invalidateFilter()
        waiting = self._chat.state == "sending"
        latest_user = None
        if waiting:
            for row in reversed(self._chat.model.rows):
                if row.get("origin"):
                    continue
                if row.get("kind") == "agent" and (row.get("text", "").strip() or row.get("blocks")):
                    waiting = False
                    break
                if row.get("kind") in {"user", "result"}:
                    if row.get("kind") == "result":
                        waiting = False
                    latest_user = row if row.get("kind") == "user" else None
                    break
        if self._activity and (not waiting or (latest_user is not None and latest_user is not self._latest_user)):
            self._activity = {}
            self.activityChanged.emit()
        self._latest_user = latest_user
        if waiting != self._waiting:
            self._waiting = waiting
            self.waitingChanged.emit()
