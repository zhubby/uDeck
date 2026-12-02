"""[INPUT]: 依赖真实 ACP 测试进程、会话恢复和输入提交边界。
[OUTPUT]: 验证自动重连只发送一次、失败保留附件和关闭取消。
[POS]: Agent 输入提交集成回归；复用基础 ACP 探针。
[PROTOCOL]: Update this header on change, then check AGENTS.md
"""

import sys
import textwrap

from test_agent import _AGENT, wait_until

from udeck.apps.agent.controller import AgentController


def test_offline_send_reconnects_once_and_keeps_failed_drafts(qt_application, tmp_path, monkeypatch):
    controller = AgentController(tmp_path, tmp_path / "settings.json")
    script = tmp_path / "fixture.py"
    script.write_text(textwrap.dedent(_AGENT))
    monkeypatch.setattr("udeck.apps.agent.controller.command", lambda *_a, **_k: ([sys.executable, str(script)], {}))
    sent = []
    try:
        controller.promptSubmitted.connect(sent.append)
        controller.chat.open("codex", tmp_path, [sys.executable, str(script)], {})
        wait_until(lambda: controller.chat.state == "ready")
        key = controller.chat.key
        controller.chat.stop_connection()
        assert controller.sendPrompt("Reconnect and send")
        assert not controller.sendPrompt("Do not duplicate")
        wait_until(lambda: controller.chat.state == "sending")
        assert sent == ["Reconnect and send"]
        assert controller.chat.key == key
        assert [row["text"] for row in controller.chat.model.rows if row["kind"] == "user"] == ["Reconnect and send"]
        controller.stopTurn()
        wait_until(lambda: controller.chat.state == "ready")
        controller.chat.stop_connection()
        controller.attachments = [("note.txt", {"type": "text", "text": "Attachment"})]
        monkeypatch.setattr("udeck.apps.agent.controller.command", lambda *_a, **_k: (["/missing-agent"], {}))
        controller.sendPrompt("Keep this draft")
        wait_until(lambda: controller.chat.state == "idle")
        wait_until(lambda: controller.submission.pending is None)
        assert controller.attachments[0][0] == "note.txt"
        assert sent == ["Reconnect and send"]
        assert not any(row.get("text") == "Keep this draft" for row in controller.chat.model.rows)
        monkeypatch.setattr("udeck.apps.agent.controller.command", lambda *_a, **_k: ([sys.executable, str(script)], {}))
        assert controller.sendPrompt("Close before reconnect finishes")
        controller.close()
        assert controller.submission.pending is None
        assert not controller.submission.timer.isActive()
    finally:
        controller.close()
