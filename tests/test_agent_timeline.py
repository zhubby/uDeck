"""[INPUT]: 依赖真实会话模型、Qt 事件和隔离会话库。
[OUTPUT]: 验证等待占位、历史降噪和原始记录保留。
[POS]: Agent 聊天展示模型回归。
[PROTOCOL]: Update this header on change, then check AGENTS.md
"""

from udeck.apps.agent.controller import AgentController


def kinds(model):
    role = next(key for key, name in model.roleNames().items() if bytes(name) == b"entryKind")
    return [model.data(model.index(index, 0), role) for index in range(model.rowCount())]


def test_thinking_is_a_pending_placeholder_and_never_saved_chat_content(qt_application, tmp_path):
    controller = AgentController(tmp_path, tmp_path / "settings.json")
    try:
        raw, timeline = controller.chat.model, controller.messages
        raw.reset([{"kind": "user", "text": "Question"},
                   {"kind": "thought", "text": "Private reasoning"}])
        controller.chat.state = "sending"
        controller.chat.changed.emit()
        assert timeline.waiting
        assert kinds(timeline) == ["user"]
        # 子会话内容和工具更新不替代当前 Agent 的正式回复。
        raw.append({"kind": "agent", "text": "Child reply", "origin": "Worker"})
        raw.append({"kind": "tool", "text": "Read file", "status": "completed"})
        assert timeline.waiting
        answer = raw.append({"kind": "agent", "text": "", "streaming": True})
        assert timeline.waiting
        raw.rows[answer]["text"] = "Official reply"
        raw.redraw(answer)
        assert not timeline.waiting
        raw.append({"kind": "thought", "text": "Further reasoning"})
        assert not timeline.waiting
        raw.append({"kind": "result", "text": "Reply complete", "status": "end_turn"})
        controller.chat.state = "ready"
        controller.chat.changed.emit()
        assert kinds(timeline) == ["user", "agent", "tool", "agent"]
        assert len(raw.rows) == 7
        raw.append({"kind": "user", "text": "Next question"})
        controller.chat.state = "sending"
        controller.chat.changed.emit()
        assert timeline.waiting
        controller.chat.state = "idle"
        controller.chat.changed.emit()
        assert not timeline.waiting
    finally:
        controller.close()


def test_history_hides_thoughts_and_success_but_retains_errors_and_decisions(qt_application, tmp_path):
    controller = AgentController(tmp_path, tmp_path / "settings.json")
    try:
        controller.chat.model.reset([
            {"kind": "thought", "text": "Old reasoning"},
            {"kind": "session_info", "text": "Old title"},
            {"kind": "user", "text": "Question"},
            {"kind": "agent", "text": "Answer"},
            {"kind": "result", "text": "Reply complete", "status": "end_turn"},
            {"kind": "result", "text": "Connection lost", "status": "failed"},
            {"kind": "permission", "status": "pending", "text": "Allow access?"},
        ])
        assert kinds(controller.messages) == ["user", "agent", "result", "permission"]
        assert not controller.messages.waiting
        # 展示层不能改变用于恢复和持久化的记录位置。
        assert len(controller.chat.model.rows) == 7
    finally:
        controller.close()
