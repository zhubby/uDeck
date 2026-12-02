"""[INPUT]: 依赖 Agent 控制器、共享按键分发与输入法状态。
[OUTPUT]: 分发会话栏、消息阅读、输入和权限层的手柄动作。
[POS]: 只决定动作归属；会话和消息状态仍由控制器持有。
[PROTOCOL]: Update this header on change, then check AGENTS.md
"""

from PySide6.QtCore import QCoreApplication, QEvent, Qt
from PySide6.QtGui import QKeyEvent

from udeck.apps.common.controller import AppController
from udeck.text_input import composing_action_blocked

from .catalog import AGENTS


def dispatch(controller, action):
    focus = controller.window.activeFocusItem() if controller.window else None
    editing = bool(focus and focus.property("inputController") is controller)
    if composing_action_blocked(controller, action) or (editing and focus.property("inputMethodComposing")):
        return
    if controller.permission_id is not None:
        if action == "back":
            controller._answer(None)
        elif controller.window and controller.window.isActive():
            AppController.dispatch(controller, action)
        return
    if controller.menus:
        AppController.dispatch(controller, action)
        return
    if controller.page == "agent-settings":
        if action in {"back", "left"}:
            controller.page = "agent"
            controller.feedback("back")
            controller.publish()
        elif action in {"up", "down"}:
            delta = 1 if action == "down" else -1
            index = min(len(AGENTS) - 1, max(0, controller.provider_index + delta))
            controller.selectProvider(list(AGENTS)[index])
        elif action in {"accept", "context", "quick-settings"}:
            controller.context()
        return
    if editing:
        if action == "accept":
            controller.submitPrompt.emit()
        elif action in {"left", "right"}:
            key = Qt.Key.Key_Left if action == "left" else Qt.Key.Key_Right
            for kind in (QEvent.Type.KeyPress, QEvent.Type.KeyRelease):
                QCoreApplication.sendEvent(focus, QKeyEvent(kind, key, Qt.KeyboardModifier.NoModifier))
        elif action == "back":
            controller.leavePrompt.emit()
        elif action in {"up", "previous-tab", "next-tab"}:
            controller.leavePrompt.emit()
            if action == "up":
                controller.scrollTranscript.emit(-1)
            else:
                controller.pageTranscript.emit(-1 if action == "previous-tab" else 1)
        elif action == "context":
            controller.showHistory()
        elif action == "quick-settings":
            controller.leavePrompt.emit()
            controller.context()
        return
    if controller.session_list_focused:
        if action in {"up", "down", "previous-tab", "next-tab"}:
            rows = controller._session_rows
            index = next((i for i, row in enumerate(rows) if row["id"] == controller.session_selection), -1)
            delta = (5 if action.endswith("tab") else 1) * (1 if action in {"down", "next-tab"} else -1)
            index = max(-1, min(len(rows) - 1, index + delta))
            controller.session_selection = rows[index]["id"] if index >= 0 else ""
            controller.feedback("navigate")
            controller.publish()
        elif action == "accept":
            if controller.session_selection:
                controller.selectSession(controller.session_selection)
            else:
                controller.newSession()
        elif action == "quick-settings":
            if controller.session_selection:
                controller.sessionActions(controller.session_selection)
            else:
                controller.context()
        elif action in {"back", "right", "context"}:
            controller.session_list_focused = False
            controller.publish()
        return
    if action == "accept":
        controller.acceptTranscript.emit()
    elif action in {"up", "down"}:
        controller.scrollTranscript.emit(1 if action == "down" else -1)
    elif action in {"previous-tab", "next-tab"}:
        controller.pageTranscript.emit(-1 if action == "previous-tab" else 1)
    elif action == "right":
        if controller.extra_state()["canCompose"]:
            controller.editPrompt.emit()
    elif action == "left":
        controller.scrollTranscript.emit(0)
    elif action == "context":
        controller.showHistory()
    elif action == "back":
        controller.backTranscript.emit()
    elif action == "quick-settings":
        if controller.chat.state == "sending":
            controller.stopTurn()
        elif controller.chat.state != "stopping":
            controller.context()
    else:
        AppController.dispatch(controller, action)
