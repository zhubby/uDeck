"""[INPUT]: 依赖会话恢复、ACP 发送和控制器草稿确认信号。
[OUTPUT]: 发送在线消息；离线时恢复同一会话后发送一次。
[POS]: 输入提交边界；失败时保留界面草稿，不写入历史。
[PROTOCOL]: Update this header on change, then check AGENTS.md
"""

from PySide6.QtCore import QObject, QTimer

from .content import MAX_TEXT


class PromptSubmission(QObject):
    def __init__(self, controller):
        super().__init__(controller)
        self.controller = controller
        self.pending = None
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self._finish)
        controller.chat.changed.connect(self._changed)

    def send(self, text):
        controller = self.controller
        chat = controller.chat
        if (controller._closed or controller.menus or controller.job or self.pending or len(text) > MAX_TEXT
                or not (text.strip() or controller.attachments)):
            return False
        controller.error = ""
        if chat.state == "idle" and chat.key:
            self.pending = (chat.key, text, list(controller.attachments))
            controller._resume()
            self._changed()
            return chat.state == "starting"
        return self._send(text, controller.attachments)

    def _send(self, text, attachments):
        controller = self.controller
        prompt = ([{"type": "text", "text": text}] if text.strip() else [])
        prompt.extend(block for _name, block in attachments)
        if not controller.chat.send_blocks(prompt):
            return False
        controller.attachments.clear()
        controller.promptSubmitted.emit(text)
        controller.publish()
        return True

    def _changed(self):
        if self.pending:
            self.timer.start(0)

    def close(self):
        self.pending = None
        self.timer.stop()

    def _finish(self):
        if not self.pending:
            return
        controller = self.controller
        chat = controller.chat
        key, text, attachments = self.pending
        if key != chat.key or chat.state not in {"starting", "ready"} or chat.error:
            self.pending = None
            if key == chat.key:
                controller.attachments = attachments
                controller.publish()
        elif chat.state == "ready":
            self.pending = None
            self._send(text, attachments)
