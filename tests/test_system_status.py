"""[INPUT]: 依赖真实 Qt 状态读取器、窗口焦点和已完成 D-Bus 回包。
[OUTPUT]: 验证前台查询、后台暂停和应用诊断中的状态内容。
[POS]: 共用顶栏数据链回归；不连接设备。
[PROTOCOL]: Update this header on change, then check AGENTS.md
"""

import gc
import json
import time
from pathlib import Path
from types import SimpleNamespace

import pytest
from PySide6.QtCore import Property, QObject, QUrl, Signal
from PySide6.QtDBus import QDBusMessage, QDBusPendingCall
from PySide6.QtQml import QQmlApplicationEngine
from PySide6.QtQuick import QQuickItem
from PySide6.QtQuickControls2 import QQuickStyle
from PySide6.QtTest import QTest
from shiboken6 import delete

import udeck
from udeck.apps.agent.controller import AgentController
from udeck.apps.runtime import AppControl
from udeck.icons import IconProvider
from udeck.system_status import SystemStatus


class StatusWindow(QObject):
    activeChanged = Signal()

    def __init__(self):
        super().__init__()
        self.active = False
        self.reader = None

    def isActive(self):
        return self.active

    @Property(QObject)
    def systemStatus(self):
        return self.reader


def test_foreground_reads_system_state_and_background_stops_queries(qt_application):
    window = StatusWindow()
    snapshot = {"clock": "18:15", "inputMethod": "English (US)",
                "wifiIndicators": [{"id": "wlan0", "status": "connected", "level": 3}],
                "bluetooth": {"available": True, "powered": True},
                "battery": {"available": True, "capacity": 100, "charging": True}}
    reply = QDBusMessage.createMethodCall("test.Service", "/test", "test.Interface", "Status").createReply()
    reply.setArguments([json.dumps(snapshot)])
    calls = []

    def query(message, timeout):
        calls.append((message.member(), timeout))
        return QDBusPendingCall.fromCompletedCall(reply)

    status = SystemStatus(SimpleNamespace(asyncCall=query), window)
    window.reader = status
    status._timer.setInterval(20)
    assert not calls
    window.active = True
    window.activeChanged.emit()
    assert status.snapshot == snapshot
    assert calls == [("SystemStatus", 1000)]
    window.active = False
    window.activeChanged.emit()
    QTest.qWait(70)
    assert len(calls) == 1
    assert status.snapshot == snapshot


def test_application_diagnosis_exposes_status_snapshot_and_focus(qt_application, tmp_path):
    window = StatusWindow()
    reply = QDBusMessage.createMethodCall("test.Service", "/test", "test.Interface", "Status").createReply()
    reply.setArguments([json.dumps({"battery": {"available": True, "capacity": 81}})])
    window.reader = SystemStatus(SimpleNamespace(asyncCall=lambda *_args: QDBusPendingCall.fromCompletedCall(reply)), window)
    window.reader._refresh()
    controller = AgentController(tmp_path, tmp_path / "settings.json")
    controller.window = window
    try:
        control = AppControl(controller, lambda: None, [], time.monotonic())
        report = json.loads(control.Diagnose())
        assert report["systemStatus"] == {"battery": {"available": True, "capacity": 81}}
        assert report["windowActive"] is False
    finally:
        controller.close()


@pytest.mark.parametrize("width", [960, 1280])
def test_agent_header_renders_input_network_bluetooth_and_battery(qt_application, tmp_path, width):
    QQuickStyle.setStyle("Basic")
    controller = AgentController(tmp_path, tmp_path / "settings.json")
    controller.isolated = True
    engine = QQmlApplicationEngine()
    engine.addImageProvider("desktop", IconProvider())
    engine.rootContext().setContextProperty("controller", controller)
    engine.rootContext().setContextProperty("windowed", True)
    errors = []
    engine.warnings.connect(lambda warnings: errors.extend(w.toString() for w in warnings))
    try:
        source = Path(udeck.__file__).resolve().parent / "apps/common/qml/Main.qml"
        engine.load(QUrl.fromLocalFile(str(source)))
        assert engine.rootObjects(), errors
        window = engine.rootObjects()[0]
        window.setWidth(width)
        window.setHeight(600)
        controller.window = window
        snapshot = {"clock": "18:15", "inputMethod": "English (US)", "wifiIndicators": [
            {"id": "wlan0", "kind": "wifi", "status": "connected", "level": 2, "strength": 40,
             "label": "Internal Wi-Fi"},
            {"id": "wlan1", "kind": "wifi", "status": "connected", "level": 3, "strength": 80,
             "label": "USB Wi-Fi"}], "bluetooth": {"available": True, "powered": True},
            "battery": {"available": True, "capacity": 81, "charging": False}}
        reply = QDBusMessage.createMethodCall("test.Service", "/test", "test.Interface", "Status").createReply()
        reply.setArguments([json.dumps(snapshot)])
        window.setProperty("systemStatus", SystemStatus(
            SimpleNamespace(asyncCall=lambda *_args: QDBusPendingCall.fromCompletedCall(reply)), window))
        window.property("systemStatus")._refresh()
        gc.collect()
        controller.start()
        QTest.qWait(100)
        bar = window.findChild(QQuickItem, "statusBar")
        assert bar.isVisible()
        assert len(bar.property("wifiIndicators")) == 2
        assert bar.property("bluetoothPowered")
        assert window.findChild(QQuickItem, "inputMethodStatus").isVisible()
        assert window.findChild(QQuickItem, "batteryStatus").isVisible()
        assert window.findChild(QQuickItem, "statusClock").property("text") == "18:15"
        control = AppControl(controller, lambda: None, [], time.monotonic())
        assert json.loads(control.Diagnose())["renderedSystemStatus"] == snapshot
        assert not errors, errors
    finally:
        controller.close()
        delete(engine)
