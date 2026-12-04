"""[INPUT]: 依赖真实 Agent 控制器、SQLite 会话和 Qt Quick 窗口。
[OUTPUT]: 验证分栏切换、忙碌保护、草稿、焦点与协议菜单目标。
[POS]: Agent 会话列表的控制器与界面回归。
[PROTOCOL]: Update this header on change, then check AGENTS.md
"""

import json
import time
from pathlib import Path

import pytest
from PySide6.QtCore import QPointF, Qt, QUrl
from PySide6.QtQml import QQmlApplicationEngine, QQmlEngine, QQmlExpression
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


def seed(controller, directory):
    first = controller.chat.store.create("codex", str(directory), "First project", "one")
    controller.chat.store.save(first, 0, [{"kind": "user", "text": "First question"}])
    second = controller.chat.store.create("claude", str(directory), "Second project", "two")
    controller.chat.store.save(second, 0, [{"kind": "agent", "text": "Second answer"}])
    controller.publish()
    return first, second


def test_session_selection_preserves_busy_connection_and_current_attachments(qt_application, tmp_path):
    controller = AgentController(tmp_path, tmp_path / "settings.json")
    try:
        first, second = seed(controller, tmp_path)
        assert [row["id"] for row in controller.sessionRows] == [second, first]
        controller.selectSession(second)
        assert controller.chat.model.rows[0]["text"] == "Second answer"
        controller.attachments = [("attachment.txt", {"type": "text", "text": "data"})]
        controller.selectSession(second)
        assert controller.attachments
        controller.chat.state = "sending"
        controller.selectSession(first)
        assert controller.chat.key == second
        assert controller.attachments
        controller.chat.state = "idle"
        controller.selectSession(first)
        assert controller.chat.key == first
        assert controller.chat.model.rows[0]["text"] == "First question"
        assert not controller.attachments
        controller.selectSession("missing")
        assert controller.chat.key == first
        controller.showHistory()
        controller.focusConversation()
        assert not controller.session_list_focused
        controller._rename(controller.chat.store.list()[0], "Renamed project")
        assert any(row["title"] == "Renamed project" for row in controller.sessionRows)
    finally:
        controller.close()


def test_gamepad_selects_new_session_and_a_does_not_stop_generation(qt_application, tmp_path):
    controller = AgentController(tmp_path, tmp_path / "settings.json")
    try:
        first, second = seed(controller, tmp_path)
        controller.selectSession(second)
        controller.showHistory()
        controller.dispatch("up")
        assert controller.session_selection == ""
        controller.dispatch("accept")
        assert controller.page == "agent-settings"
        controller.dispatch("back")
        controller.chat.state = "sending"
        stopped = []
        controller.stopTurn = lambda: stopped.append(True)
        controller.primarySessionAction()
        assert not stopped
        controller.dispatch("quick-settings")
        assert stopped == [True]
    finally:
        controller.chat.state = "idle"
        controller.close()


def test_protocol_menu_names_configuration_fields_and_child_sessions(qt_application, tmp_path):
    controller = AgentController(tmp_path, tmp_path / "settings.json")
    try:
        controller.chat._metadata_result("config", {"configOptions": [
            {"id": "model", "name": "Model", "type": "select", "currentValue": "default",
             "options": [{"value": "default", "name": "Default"}]},
            {"id": "effort", "name": "Effort", "type": "select", "currentValue": "default",
             "options": [{"value": "default", "name": "Default"}]},
            {"id": "preview", "name": "Preview", "type": "boolean", "currentValue": True},
        ]})
        controller._protocol_menu("config", controller.messageKeys["AGENT_PROTOCOL_CONFIG"])
        assert [row["title"] for row in controller.menus[-1]["options"]] == [
            "Model · Default", "Effort · Default", "Preview",
        ]
        for title, identifier in (("Review code", "one"), ("Check tests", "two")):
            controller.chat.model.append({"kind": "subagent", "text": title, "blocks": [
                {"type": "action", "text": "Stop", "action": "child", "arguments": {"sessionId": identifier}},
            ]})
        controller._protocol_menu("subagent", controller.messageKeys["AGENT_SUBAGENT"])
        assert [row["title"] for row in controller.menus[-1]["options"]] == [
            "Review code · Stop", "Check tests · Stop",
        ]
    finally:
        controller.close()


@pytest.mark.parametrize("width,height,language,theme", [
    (1280, 720, "en", "dark"), (960, 600, "zh_CN", "classic"),
])
def test_session_columns_switch_history_and_preserve_drafts(qt_application, tmp_path, width, height, language, theme):
    if QQuickStyle.name() != "Basic":
        QQuickStyle.setStyle("Basic")
    config = ConfigStore(tmp_path / "settings.json")
    config.data["preferences"].update(language=language, theme=theme)
    config.save()
    controller = AgentController(tmp_path, tmp_path / "settings.json")
    controller.isolated = True
    controller.language, controller.theme = language, theme
    first, second = seed(controller, tmp_path)
    controller.selectSession(second)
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
        window.setWidth(width)
        window.setHeight(height)
        wait_until(lambda: window.findChild(QQuickItem, "agentSessionList") is not None)
        sidebar = window.findChild(QQuickItem, "agentSessionList")
        transcript = window.findChild(QQuickItem, "agentTranscript")
        composer = window.findChild(QQuickItem, "agentComposerBar")
        prompt = window.findChild(QQuickItem, "agentPrompt")
        loader = window.findChild(QQuickItem, "appSurface")
        ready = QQmlExpression(QQmlEngine.contextForObject(loader), loader, "status === Loader.Ready")
        wait_until(lambda: ready.evaluate()[0]
                   and sidebar.property("count") == 2 and sidebar.width() > 100
                   and sidebar.height() > 100 and transcript.width() > 400 and composer.width() > 400)
        left = sidebar.mapToItem(window.contentItem(), QPointF(0, 0))
        right = transcript.mapToItem(window.contentItem(), QPointF(0, 0))
        input_pos = composer.mapToItem(window.contentItem(), QPointF(0, 0))
        assert left.x() + sidebar.width() < right.x()
        assert abs(input_pos.x() - right.x()) <= 8
        assert composer.width() <= transcript.width() + 16
        assert transcript.mapToItem(window.contentItem(), QPointF(transcript.width(), 0)).x() < width
        send = window.findChild(QQuickItem, "agentComposerAction")
        assert send.property("glyph") == "send"
        assert send.property("text") == controller.translate(controller.messageKeys["AGENT_SEND"], language)
        assert not send.isEnabled()
        window.requestActivate()
        wait_until(lambda: window.isActive() and window.findChild(QQuickItem, "appKeys").hasActiveFocus())
        controller.dispatch("right")
        wait_until(prompt.hasActiveFocus)
        prompt.setProperty("text", "Draft for second")
        wait_until(send.isEnabled)
        controller.dispatch("context")
        wait_until(lambda: not prompt.hasActiveFocus())
        assert not controller.menus
        assert json.loads(controller.snapshotJson)["sessionListFocused"]
        controller.dispatch("down")
        controller.dispatch("accept")
        assert controller.chat.key == first
        wait_until(lambda: prompt.property("text") == "")
        prompt.setProperty("text", "Draft for first")
        controller.dispatch("context")
        controller.dispatch("up")
        controller.dispatch("accept")
        assert controller.chat.key == second
        wait_until(lambda: prompt.property("text") == "Draft for second")
        # 鼠标选择与实体按键使用同一条会话切换路径。
        controller.dispatch("context")
        controller.dispatch("down")
        wait_until(lambda: sidebar.property("currentItem") is not None)
        item = sidebar.property("currentItem")
        point = item.mapToItem(window.contentItem(), QPointF(item.width() / 2, item.height() / 2))
        QTest.mouseClick(window, Qt.MouseButton.LeftButton, pos=point.toPoint())
        assert controller.chat.key == first
        wait_until(lambda: prompt.property("text") == "Draft for first")
        assert not errors, errors
    finally:
        controller.close()
        delete(engine)


def test_gamepad_reads_pages_and_preserves_draft_when_leaving_input(qt_application, tmp_path):
    if QQuickStyle.name() != "Basic":
        QQuickStyle.setStyle("Basic")
    controller = AgentController(tmp_path, tmp_path / "settings.json")
    controller.isolated = True
    _, second = seed(controller, tmp_path)
    controller.selectSession(second)
    engine = QQmlApplicationEngine()
    engine.addImageProvider("desktop", IconProvider())
    engine.rootContext().setContextProperty("controller", controller)
    engine.rootContext().setContextProperty("windowed", True)
    errors = []
    engine.warnings.connect(lambda warnings: errors.extend(w.toString() for w in warnings))
    try:
        engine.load(QUrl.fromLocalFile(str(Path(udeck.__file__).resolve().parent / "apps/common/qml/Main.qml")))
        window = engine.rootObjects()[0]
        controller.window = window
        controller.start()
        wait_until(lambda: window.findChild(QQuickItem, "agentTranscript") is not None)
        transcript = window.findChild(QQuickItem, "agentTranscript")
        prompt = window.findChild(QQuickItem, "agentPrompt")
        controller.chat.model.reset([{"kind": "agent", "text": "Long reply to read.\n" * 80}])
        wait_until(lambda: transcript.property("atYEnd") and transcript.property("contentY") > transcript.height())
        window.requestActivate()
        wait_until(lambda: window.isActive() and window.findChild(QQuickItem, "appKeys").hasActiveFocus())
        tail = transcript.property("contentY")
        controller.dispatch("previous-tab")
        wait_until(lambda: transcript.property("contentY") < tail - transcript.height() * 0.5)
        controller.dispatch("back")
        wait_until(lambda: transcript.property("follow") and transcript.property("atYEnd"))
        controller.dispatch("right")
        wait_until(prompt.hasActiveFocus)
        prompt.setProperty("text", "Keep my draft")
        prompt.setProperty("cursorPosition", 5)
        controller.dispatch("left")
        assert prompt.property("cursorPosition") == 4
        controller.dispatch("right")
        assert prompt.property("cursorPosition") == 5
        controller.dispatch("up")
        wait_until(lambda: not prompt.hasActiveFocus() and transcript.property("readIndex") == 0)
        assert prompt.property("text") == "Keep my draft"
        controller.dispatch("right")
        wait_until(prompt.hasActiveFocus)
        controller.dispatch("quick-settings")
        assert controller.menus
        assert not prompt.hasActiveFocus()
        controller.dispatch("back")
        controller.dispatch("context")
        controller.dispatch("up")
        new = window.findChild(QQuickItem, "agentNewSession")
        wait_until(lambda: new.property("primary"))
        assert controller.session_list_focused
        assert not errors, errors
    finally:
        controller.close()
        delete(engine)
