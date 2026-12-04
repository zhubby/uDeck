"""[INPUT]: 依赖真实会话模型、Qt 事件和隔离会话库。
[OUTPUT]: 验证正式聊天过滤、临时活动刷新和原始记录保留。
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
        assert not timeline.waiting
        controller.chat.state = "ready"
        controller.chat.changed.emit()
        assert kinds(timeline) == ["user", "agent"]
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


def test_activity_replaces_progress_and_never_returns_after_reply(qt_application, tmp_path):
    controller = AgentController(tmp_path, tmp_path / "settings.json")
    try:
        chat, timeline = controller.chat, controller.messages
        chat.remote = "root"
        chat.model.reset([{"kind": "user", "text": "Question"}])
        chat.state = "sending"
        chat.changed.emit()

        def update(kind, **values):
            chat.events.append(("root", {"sessionUpdate": kind, **values}))
            chat._flush()

        update("agent_thought_chunk", content={"type": "text", "text": "Checking the project"})
        assert timeline.waiting and timeline.activityText == "Checking the project"
        update("tool_call", toolCallId="one", title="Read source", status="in_progress")
        assert timeline.activityKind == "tool" and timeline.activityText == "Read source"
        update("tool_call", toolCallId="two", title="Run checks", status="in_progress")
        chat.events.extend([
            ("root", {"sessionUpdate": "tool_call_update", "toolCallId": "two", "status": "completed"}),
            ("root", {"sessionUpdate": "tool_call_update", "toolCallId": "one", "status": "completed"}),
        ])
        chat._flush()
        assert timeline.activityText == "Read source" and timeline.activityStatus == "completed"
        assert kinds(timeline) == ["user"]
        update("agent_message_chunk", content={"type": "text", "text": "Formal reply"})
        assert not timeline.waiting and timeline.activityText == ""
        update("tool_call_update", toolCallId="two", status="completed")
        assert not timeline.waiting and timeline.activityText == ""
        assert kinds(timeline) == ["user", "agent"]
        chat.model.append({"kind": "user", "text": "Next"})
        assert timeline.waiting and timeline.activityText == ""
        chat.state = "stopping"
        chat.changed.emit()
        assert not timeline.waiting
        chat._flush(final=True)
        chat.model.reset([{"kind": "tool", "text": "Old tool"}])
        chat.state = "idle"
        chat.changed.emit()
        assert not timeline.waiting and timeline.activityText == ""
    finally:
        controller.close()


def test_history_hides_protocol_noise_and_completed_interactions(qt_application, tmp_path):
    controller = AgentController(tmp_path, tmp_path / "settings.json")
    try:
        raw = controller.chat.model
        raw.reset([
            {"kind": "user", "text": "Question"}, {"kind": "agent", "text": "Answer"},
            *[{"kind": kind, "text": "Protocol detail"} for kind in (
                "tool", "plan", "usage", "notice", "compaction", "subagent", "commands", "config", "mode")],
            {"kind": "agent", "text": "Worker reply", "origin": "Worker"},
            {"kind": "request", "status": "completed"},
            {"kind": "permission", "status": "pending", "text": "Allow?"},
        ])
        assert kinds(controller.messages) == ["user", "agent", "permission"]
        raw.rows[-1].update(status="completed", blocks=[])
        raw.redraw(len(raw.rows) - 1)
        assert kinds(controller.messages) == ["user", "agent"]
        assert len(raw.rows) == 14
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


def test_authentication_only_shows_current_request(qt_application, tmp_path):
    controller = AgentController(tmp_path, tmp_path / "settings.json")
    try:
        chat, timeline = controller.chat, controller.messages
        chat.model.append({"kind": "auth", "blocks": [{"type": "action", "text": "Old login"}]})
        assert not kinds(timeline)
        chat.state = "auth"
        chat.changed.emit()
        assert kinds(timeline) == ["auth"]
        chat.model.append({"kind": "auth", "blocks": [{"type": "action", "text": "New login"}]})
        assert kinds(timeline) == ["auth"]
        chat.state = "ready"
        chat.changed.emit()
        assert not kinds(timeline)
    finally:
        controller.close()
