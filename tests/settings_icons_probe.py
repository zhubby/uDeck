"""[INPUT]: 依赖 Qt 离屏窗口、系统设置与模拟设备。
[OUTPUT]: 检查设置图标、布局和蓝牙搜索点击。
[POS]: 系统及内置应用设置的独立进程探针。
[PROTOCOL]: Update this header on change, then check AGENTS.md
"""

import argparse
import json
import tempfile
import time
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from urllib.parse import unquote

from PySide6.QtCore import QEvent, QPoint, Qt, QUrl
from PySide6.QtQml import QQmlApplicationEngine, QQmlEngine, QQmlExpression
from PySide6.QtTest import QTest
from PySide6.QtWebEngineQuick import QtWebEngineQuick
from PySide6.QtWidgets import QApplication
from shiboken6 import delete

import udeck
from udeck.apps.runtime import make_controller
from udeck.controller import ShellController
from udeck.core import ConfigStore
from udeck.icons import IconProvider
from udeck.mock import MockBackend
from udeck.terminal.core import LaunchRequest, TerminalPreferences
from udeck.terminal.runtime import Coordinator


def run():
    parser = argparse.ArgumentParser()
    parser.add_argument("surface", choices=("system", "music", "video", "browser", "reader", "emulator", "terminal"))
    parser.add_argument("output", type=Path)
    parser.add_argument("--language", default="en")
    parser.add_argument("--theme", default="classic")
    parser.add_argument("--width", type=int, default=1280)
    parser.add_argument("--height", type=int, default=720)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    QtWebEngineQuick.initialize()
    application = QApplication([])
    errors, captures = [], []
    with tempfile.TemporaryDirectory(prefix="udeck-setting-icons-") as temporary:
        root = Path(temporary)
        config = ConfigStore(root / "settings.json")
        config.data["preferences"].update(language=args.language, theme=args.theme)
        config.save()
        coordinator = None
        if args.surface == "terminal":
            coordinator = Coordinator(application, SimpleNamespace(mock=True, no_input=True, windowed=True),
                                      TerminalPreferences(root / "terminal.json"), time.monotonic())
            coordinator.open(LaunchRequest(temporary, [], "", {}, True))
            engine = coordinator.engine
            window, controller = coordinator.recent["window"], coordinator.recent["controller"]
        else:
            with patch("pathlib.Path.home", return_value=root):
                controller = (ShellController(MockBackend(), config=config, mock=True) if args.surface == "system"
                              else make_controller(args.surface, root / "state", config.path))
            if args.surface != "system":
                controller.isolated = True
            engine = QQmlApplicationEngine()
            engine.addImageProvider("desktop", IconProvider())
            engine.warnings.connect(lambda warnings: errors.extend(w.toString() for w in warnings))
            context = engine.rootContext()
            context.setContextProperty("controller", controller)
            if args.surface == "system":
                context.setContextProperty("windowedPreview", True)
                context.setContextProperty("headlessPreview", True)
                qml = "qml/Main.qml"
            else:
                context.setContextProperty("windowed", True)
                qml = "apps/common/qml/Main.qml"
            engine.load(QUrl.fromLocalFile(str(Path(udeck.__file__).parent / qml)))
            assert engine.rootObjects(), errors
            window = engine.rootObjects()[0]
        window.setWidth(args.width)
        window.setHeight(args.height)
        window.show()

        def capture(name):
            QTest.qWait(120)
            expression = QQmlExpression(QQmlEngine.contextForObject(window), window, """
                JSON.stringify((function() {
                    const icons = []
                    function visit(item) {
                        if (!item.visible) return
                        if (item.objectName === 'settingOptionIcon' || item.objectName === 'systemSettingIcon' || item.objectName === 'systemOptionIcon') {
                            const p = item.mapToItem(contentItem, 0, 0)
                            let shown = true
                            for (let parent = item.parent; parent && parent !== contentItem; parent = parent.parent) {
                                if (parent.clip) {
                                    const r = item.mapToItem(parent, 0, 0)
                                    if (r.y < 0 || r.y + item.height > parent.height) shown = false
                                }
                            }
                            if (shown) {
                                const labels = []
                                function textBounds(parent) {
                                    for (const child of parent.children) {
                                        if (!child.visible) continue
                                        if (typeof child.text === 'string' && child.text && child.text !== '›') {
                                            const point = child.mapToItem(contentItem, 0, 0)
                                            labels.push({text: child.text, x: point.x, y: point.y, width: child.width, height: child.height,
                                                         lines: child.lineCount || 1, truncated: !!child.truncated})
                                        } else textBounds(child)
                                    }
                                }
                                textBounds(item.parent)
                                const switches = []
                                for (const child of item.parent.children) {
                                    if (child.objectName !== 'settingOptionControls') continue
                                    for (const control of child.children) {
                                        if (control.visible && control.objectName === 'settingOptionSwitch') {
                                            const p = control.mapToItem(contentItem, 0, 0)
                                            switches.push({x: p.x, y: p.y, width: control.width, height: control.height, checked: control.checked})
                                        }
                                    }
                                }
                                icons.push({source: item.source.toString(), status: item.status,
                                    x: p.x, y: p.y, width: item.width, height: item.height,
                                    labels: labels, switches: switches, singleLine: item.parent.singleLine || false,
                                    wrapLabel: item.parent.wrapLabel || false,
                                    textTop: Math.min(...labels.map(label => label.y)),
                                    textBottom: Math.max(...labels.map(label => label.y + label.height))})
                            }
                        }
                        for (const child of item.children) visit(child)
                    }
                    visit(contentItem)
                    return icons
                })())
            """)
            value, undefined = expression.evaluate()
            assert not undefined and not expression.hasError(), expression.error().toString()
            icons = json.loads(value)
            assert icons, name
            for icon in icons:
                assert icon["status"] == 1, (name, icon)
                assert icon["source"].startswith("image://desktop/"), icon
                if args.surface == "system":
                    assert unquote(icon["source"]).startswith("image://desktop/udeck-setting:"), icon
                assert 0 <= icon["x"] <= window.width() - icon["width"], icon
                assert 0 <= icon["y"] <= window.height() - icon["height"], icon
                assert icon["labels"], (name, "Missing option text", icon)
                if not icon["wrapLabel"]:
                    assert abs(icon["height"] - (icon["textBottom"] - icon["textTop"])) <= 0.5, (name, icon)
                    assert abs(icon["y"] - icon["textTop"]) <= 0.5, (name, icon)
                assert abs(icon["width"] - icon["height"]) <= 0.5, (name, icon)
                if icon["wrapLabel"]:
                    for label in icon["labels"]:
                        assert label["width"] > 0 and label["x"] >= icon["x"] + icon["width"], (name, icon)
                        assert label["x"] + label["width"] <= window.width(), (name, icon)
                if icon["singleLine"] and not icon["wrapLabel"]:
                    labels = sorted(icon["labels"], key=lambda label: label["x"])
                    assert all(label["lines"] == 1 and label["width"] > 0 for label in labels), (name, icon)
                    assert all(left["x"] + left["width"] <= right["x"] for left, right in zip(labels, labels[1:], strict=False)), (name, icon)
                    assert all(label["x"] >= icon["x"] + icon["width"]
                               and label["x"] + label["width"] <= window.width() for label in labels), (name, icon)
                    for toggle in icon["switches"]:
                        assert labels[-1]["x"] + labels[-1]["width"] <= toggle["x"], (name, icon)
                        assert toggle["x"] + toggle["width"] <= window.width(), (name, icon)
                        assert abs(toggle["y"] + toggle["height"] / 2 - (icon["y"] + icon["height"] / 2)) <= 0.5, (name, icon)
            assert not errors, errors
            assert window.grabWindow().save(str(args.output / (name + ".png")))
            captures.append({"name": name, "icons": icons})
            return icons

        def app_settings():
            controller.clear_menus()
            controller.command("settings")

        def open_app_option(label):
            controller.choose(next(i for i, row in enumerate(controller.menus[-1]["options"]) if row["title"] == label))

        try:
            if args.surface == "system":
                controller.setPage("settings")
                capture("settings")
                for index, setting in enumerate(controller._items()):
                    controller.select(index)
                    capture("settings-" + setting["id"])
                selected = controller.navigation.index
                controller.setTheme("dark" if args.theme == "classic" else "classic")
                capture("settings-switched-theme")
                assert controller.navigation.index == selected
                controller.setTheme(args.theme)
                capture("settings-restored-theme")
                for item in ("language", "theme", "timezone", "wifi", "hotspot", "output", "microphone", "bluetooth", "volume", "shortcuts"):
                    while controller.modal:
                        controller.dispatch("back")
                    controller.select(next(i for i, row in enumerate(controller._items()) if row["id"] == item))
                    controller.dispatch("accept")
                    capture(item)
                    if item in ("timezone", "wifi", "hotspot"):
                        if item != "timezone":
                            position = next(i for i, row in enumerate(controller.modal["options"]) if row.get("action") == item + "-device")
                            controller.modal["index"] = position
                        controller.dispatch("accept")
                        capture(item + "-detail")
                        if item == "wifi":
                            controller.data["wifi"]["devices"][0]["scan"] = {"status": "scanning"}
                            controller._refresh_open_menu()
                            controller._publish()
                            capture("wifi-refreshed")
                            controller.chooseModal(next(i for i, row in enumerate(controller.modal["options"])
                                                        if row.get("action") == "wifi-connect"))
                            capture("wifi-network")
                            position = next(i for i, row in enumerate(controller.modal["options"])
                                            if row.get("action") == "wifi-autoconnect")
                            assert controller.modal["options"][position]["checked"] is True
                            owner = controller.modal["key"]
                            controller.chooseModal(position)
                            assert controller.modal["options"][position]["checked"] is False
                            assert controller.modal["key"] == owner and controller.modal["index"] == position
                            capture("wifi-auto-join-off")
                            with patch.object(controller.backend, "request"):
                                controller.chooseModal(position)
                            assert controller.modal["options"][position]["checked"] is False
                            assert "wifi_set_autoconnect" in controller.pending_system
                            capture("wifi-auto-join-applying")
                            controller.backend.operationFailed.emit("wifi_set_autoconnect", "Permission denied")
                            assert controller.modal["options"][position]["checked"] is False
                            capture("wifi-auto-join-failed")
                            controller._clear_toast()
                            controller.chooseModal(next(i for i, row in enumerate(controller.modal["options"])
                                                        if row.get("action") == "wifi-details"))
                            capture("wifi-network-details")
                            for _ in range(len(controller.modal["options"]) - 1):
                                controller.dispatch("down")
                            capture("wifi-network-details-last")
                        elif item == "hotspot":
                            original = deepcopy(controller.data["wifi"])
                            wifi = deepcopy(original)
                            device = wifi["devices"][0]
                            device["mode"] = "ap"
                            device["hotspot"].update(status="active", owned=True, configured=True)
                            device["addresses"]["ip"] = ["10.42.0.1", "fd00:1234:5678:90ab::1"]
                            controller.backend.updated.emit({"wifi": deepcopy(wifi)})
                            assert controller.modal["options"][0]["checked"] is True
                            capture("hotspot-active")
                            device["hotspot"]["status"] = "stopping"
                            controller.backend.updated.emit({"wifi": deepcopy(wifi)})
                            assert controller.modal["options"][0]["checked"] is True
                            assert controller.modal["options"][0]["disabled"] is True
                            capture("hotspot-stopping")
                            device["hotspot"].update(status="failed", message="Stopping denied. " * 6)
                            controller.backend.updated.emit({"wifi": deepcopy(wifi)})
                            assert controller.modal["options"][0]["checked"] is True
                            capture("hotspot-stop-failed")
                            device["hotspot"].update(status="external", owned=False, message="")
                            controller.backend.updated.emit({"wifi": deepcopy(wifi)})
                            assert controller.modal["options"][0]["checked"] is True
                            assert controller.modal["options"][0]["disabled"] is True
                            capture("hotspot-external")
                            controller.backend.updated.emit({"wifi": original})
                    if item == "shortcuts":
                        controller.chooseModal(0)
                        capture("shortcuts-group")
                        controller.chooseModal(0)
                        capture("shortcut-action")
                    if item == "bluetooth":
                        owner = controller.modal["key"]
                        position = next(i for i, row in enumerate(controller.modal["options"]) if row["id"] == "scan")
                        expression = QQmlExpression(QQmlEngine.contextForObject(window), window, f"""
                            JSON.stringify((function() {{
                                function findMenu(item) {{
                                    if (item.objectName === 'menuList') return item
                                    for (const child of item.children) {{
                                        const menu = findMenu(child)
                                        if (menu) return menu
                                    }}
                                }}
                                const row = findMenu(contentItem).itemAtIndex({position})
                                const point = row.mapToItem(contentItem, row.width / 2, row.height / 2)
                                return [Math.round(point.x), Math.round(point.y)]
                            }})())
                        """)
                        value, undefined = expression.evaluate()
                        assert not undefined and not expression.hasError(), expression.error().toString()
                        QTest.mouseClick(window, Qt.MouseButton.LeftButton, pos=QPoint(*json.loads(value)))
                        assert controller.modal["source"] == "bluetooth-search"
                        bluetooth = deepcopy(controller.data["bluetooth"])
                        long_name = "Studio Bluetooth Headphones – Wireless Noise Cancelling Headset, Second Edition"
                        nearby = next(device for device in bluetooth["devices"] if not device["paired"])
                        nearby["name"] = long_name
                        bluetooth["devices"].append({"id": "unnamed", "name": "Unnamed Bluetooth device", "address": "02:11:22:33:44:55",
                                                     "nameKnown": False, "paired": False, "connected": False})
                        controller.backend.updated.emit({"bluetooth": bluetooth})
                        icons = capture("bluetooth-search")
                        labels = [label for icon in icons for label in icon["labels"]]
                        assert any(label["text"] == long_name and label["lines"] > 1 and not label["truncated"] for label in labels)
                        assert any(label["text"] == "02:11:22:33:44:55" and not label["truncated"] for label in labels)
                        controller.chooseModal(next(i for i, row in enumerate(controller.modal["options"])
                                                    if row["action"] == "device"))
                        capture("bluetooth-device")
                        QTest.keyClick(window, Qt.Key.Key_Escape)
                        assert controller.modal["source"] == "bluetooth-search"
                        QTest.keyClick(window, Qt.Key.Key_Escape)
                        assert controller.modal["key"] == owner
                    if item == "output" and controller.data["audio"].get("cards"):
                        position = next(i for i, row in enumerate(controller.modal["options"])
                                        if row.get("id") == "audio-modes")
                        controller.chooseModal(position)
                        capture("audio-cards")
                        controller.chooseModal(0)
                        capture("audio-profiles")
                while controller.modal:
                    controller.dispatch("back")
                controller.dispatch("quick-settings")
                capture("quick-settings")
                position = next(i for i, row in enumerate(controller.modal["options"]) if row.get("id") == "ui-sounds")
                for _ in range(position):
                    controller.dispatch("down")
                capture("quick-settings-sounds")
                owner = controller.modal["key"]
                before = controller.modal["options"][position]["checked"]
                controller.dispatch("accept")
                assert controller.modal["key"] == owner and controller.modal["index"] == position
                assert controller.modal["options"][position]["checked"] is not before
                capture("quick-settings-sounds-toggled")
                controller.chooseModal(next(i for i, row in enumerate(controller.modal["options"])
                                            if row.get("action") == "power-menu"))
                capture("power-menu")
            elif args.surface == "terminal":
                controller.command("settings")
                capture("settings")
                old_size = controller.preferences.font_size
                controller.dispatch("down")
                controller.dispatch("accept")
                assert controller.preferences.font_size > old_size
            else:
                app_settings()
                capture("settings")
                if args.surface == "reader":
                    open_app_option("Reading layout")
                    capture("layout")
                    for label in ("Line spacing", "Font", "Content width", "Background"):
                        open_app_option(label)
                        capture(label.lower().replace(" ", "-"))
                        controller.dispatch("back")
                elif args.surface == "browser":
                    open_app_option("Page zoom: 100%")
                    capture("zoom")
                    controller.choose(3)
                    assert controller.zoom == 1.5
                    app_settings()
                    open_app_option("Interaction mode")
                    capture("interaction")
                elif args.surface == "emulator":
                    for label in ("ROM root", "Core management", "Create platform folders"):
                        app_settings()
                        open_app_option(label)
                        capture(label.lower().replace(" ", "-"))
                else:
                    open_app_option("Audio output")
                    capture("output")
                app_settings()
                # Scroll to the last settings item using the actual navigation path.
                for _ in range(len(controller.menus[-1]["options"]) - 1):
                    controller.dispatch("down")
                capture("settings-last")
            if coordinator:
                errors.extend(coordinator.errors)
            assert not errors, errors
            report = {"surface": args.surface, "language": args.language, "theme": args.theme,
                      "viewport": [args.width, args.height], "captures": captures, "qmlErrors": errors}
            (args.output / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2))
            print(json.dumps({"surface": args.surface, "captures": len(captures), "qmlErrors": errors}))
        finally:
            if coordinator:
                coordinator.close()
                application.sendPostedEvents(None, QEvent.Type.DeferredDelete)
            else:
                window.close()
                controller.close()
            delete(engine)
            application.processEvents()


if __name__ == "__main__":
    run()
