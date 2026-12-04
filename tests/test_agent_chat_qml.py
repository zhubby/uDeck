"""[INPUT]: 依赖真实 Agent 控制器、聊天代理和 Qt Quick 窗口。
[OUTPUT]: 验证简洁会话栏、大字号聊天和动态活动的显示周期。
[POS]: 双尺寸、双语言和双主题的聊天界面回归。
[PROTOCOL]: Update this header on change, then check AGENTS.md
"""

import time
from pathlib import Path

import pytest
from PySide6.QtCore import QPointF, QUrl
from PySide6.QtQml import QQmlApplicationEngine
from PySide6.QtQuick import QQuickItem
from PySide6.QtQuickControls2 import QQuickStyle
from PySide6.QtTest import QTest
from shiboken6 import delete

import udeck
from udeck.apps.agent.controller import AgentController
from udeck.core import ConfigStore
from udeck.icons import IconProvider


def wait_until(predicate):
    deadline = time.monotonic() + 3
    while not predicate() and time.monotonic() < deadline:
        QTest.qWait(10)
    assert predicate()


def visible_items(item, name):
    for child in item.childItems():
        if child.isVisible():
            if child.objectName() == name:
                yield child
            yield from visible_items(child, name)


@pytest.mark.parametrize("width,height,language,theme", [
    (1280, 720, "en", "classic"), (960, 600, "zh_CN", "dark"),
])
def test_chat_bubbles_and_transient_thinking(qt_application, tmp_path, width, height, language, theme):
    if QQuickStyle.name() != "Basic":
        QQuickStyle.setStyle("Basic")
    config = ConfigStore(tmp_path / "settings.json")
    config.data["preferences"].update(language=language, theme=theme)
    config.save()
    controller = AgentController(tmp_path, tmp_path / "settings.json")
    controller.isolated = True
    controller.chat.store.create("codex", str(tmp_path), "整理项目", "fixture")
    controller.chat.agent, controller.chat.cwd = "codex", str(tmp_path)
    controller.publish()
    engine = QQmlApplicationEngine()
    engine.addImageProvider("desktop", IconProvider())
    engine.rootContext().setContextProperty("controller", controller)
    engine.rootContext().setContextProperty("windowed", True)
    errors = []
    engine.warnings.connect(lambda warnings: errors.extend(w.toString() for w in warnings))
    source = Path(udeck.__file__).resolve().parent / "apps/common/qml/Main.qml"
    try:
        engine.load(QUrl.fromLocalFile(str(source)))
        assert engine.rootObjects(), errors
        window = engine.rootObjects()[0]
        controller.window = window
        controller.start()
        window.resize(width, height)
        wait_until(lambda: window.findChild(QQuickItem, "agentTranscript") is not None)
        transcript = window.findChild(QQuickItem, "agentTranscript")
        sidebar = window.findChild(QQuickItem, "agentSessionList")
        wait_until(lambda: len(list(visible_items(sidebar, "agentSessionTitle"))) == 1)
        title = next(visible_items(sidebar, "agentSessionTitle"))
        agent_type = next(visible_items(sidebar, "agentSessionType"))
        assert title.property("text") == "整理项目"
        assert agent_type.property("text") == "Codex"
        assert title.height() + agent_type.height() + 20 <= title.parentItem().height() + 20
        raw = controller.chat.model
        raw.reset([
            {"kind": "user", "text": "整理聊天历史"},
            {"kind": "thought", "text": "Old reasoning"},
            {"kind": "agent", "text": "已整理。现在更容易阅读。"},
            {"kind": "result", "text": "Reply complete", "status": "end_turn"},
        ])
        wait_until(lambda: len(list(visible_items(transcript, "agentMessageBubble-agent"))) == 1
                   and len(list(visible_items(transcript, "agentMessageBubble-user"))) == 1
                   and transcript.width() > 400)
        user = next(visible_items(transcript, "agentMessageBubble-user"))
        agent = next(visible_items(transcript, "agentMessageBubble-agent"))
        user_pos = user.mapToItem(transcript, QPointF(0, 0))
        agent_pos = agent.mapToItem(transcript, QPointF(0, 0))
        assert user_pos.x() > agent_pos.x() + 50
        assert user_pos.x() + user.width() <= transcript.width()
        assert user.width() <= transcript.width() * 0.85
        assert transcript.property("count") == 2
        reply = next(visible_items(agent, "agentReplyText"))
        assert reply.height() >= 24
        assert not list(visible_items(transcript, "agentReplyRow-thought"))
        assert not list(visible_items(transcript, "agentReplyRow-result"))
        placeholder = window.findChild(QQuickItem, "agentThinkingPlaceholder")
        assert not placeholder.isVisible()
        raw.append({"kind": "user", "text": "下一条问题"})
        controller.chat.state = "sending"
        controller.chat.changed.emit()
        wait_until(placeholder.isVisible)
        controller.chat.remote = "root"
        controller.chat.events.append(("root", {"sessionUpdate": "agent_thought_chunk",
                                              "content": {"type": "text", "text": "正在检查项目结构"}}))
        controller.chat._flush()
        assert placeholder.isVisible()
        activity = window.findChild(QQuickItem, "agentActivityText")
        wait_until(lambda: activity.property("text") == "正在检查项目结构")
        controller.chat.events.append(("root", {"sessionUpdate": "tool_call", "toolCallId": "read",
                                              "title": "读取项目文件", "status": "in_progress"}))
        controller.chat._flush()
        wait_until(lambda: activity.property("text") == "读取项目文件")
        assert not list(visible_items(transcript, "agentReplyRow-tool"))
        raw.append({"kind": "agent", "text": "正式回复", "streaming": True})
        wait_until(lambda: not placeholder.isVisible() and placeholder.height() == 0)
        controller.chat.state = "idle"
        controller.chat._flush(final=True)
        raw.reset([{"kind": "agent", "text": "```python\nvalue = " + "long_identifier_" * 20 + "\n```"}])
        wait_until(lambda: len(list(visible_items(transcript, "agentReplyText"))) == 1)
        reply = next(visible_items(transcript, "agentReplyText"))
        wait_until(lambda: not reply.property("showingRaw"))
        assert reply.property("contentWidth") <= reply.width() + 1
        assert not errors, errors
    finally:
        controller.chat.state = "idle"
        controller.close()
        delete(engine)
