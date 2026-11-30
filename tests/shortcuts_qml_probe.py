"""
[INPUT]: 依赖真实快捷键弹窗、录制窗口与隔离配置。
[OUTPUT]: 验证快捷键单行布局、溢出滚动、只读帮助、录制与冲突。
[POS]: 快捷键设置的独立离屏探针，不写系统快捷键。
[PROTOCOL]: Update this header on change, then check AGENTS.md
"""

import argparse
import json
import tempfile
import time
from pathlib import Path

from PySide6.QtCore import QEventLoop, QObject, Qt, QTimer, QUrl
from PySide6.QtGui import QGuiApplication
from PySide6.QtQml import QQmlApplicationEngine, QQmlEngine, QQmlExpression
from PySide6.QtTest import QTest

from udeck import main
from udeck.controller import ShellController
from udeck.core import ConfigStore
from udeck.mock import MockBackend
from udeck.shortcut_recorder import ShortcutRecorder


def wait_until(predicate):
    deadline = time.monotonic() + 3
    while not predicate() and time.monotonic() < deadline:
        loop = QEventLoop()
        QTimer.singleShot(10, loop.quit)
        loop.exec()
    assert predicate()


def run():
    parser = argparse.ArgumentParser()
    parser.add_argument('output', type=Path)
    parser.add_argument('--width', type=int, default=1280)
    parser.add_argument('--height', type=int, default=720)
    parser.add_argument('--language', default='en')
    parser.add_argument('--theme', default='classic')
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    app = QGuiApplication([])
    app.setDesktopFileName('io.github.zhubby.uDeck')
    with tempfile.TemporaryDirectory() as directory:
        controller = ShellController(MockBackend(), config=ConfigStore(Path(directory) / 'settings.json'), mock=True)
        controller.setLanguage(args.language)
        controller.setTheme(args.theme)
        controller.setPage('settings')
        engine = QQmlApplicationEngine()
        errors, captures, bounds = [], [], []
        engine.warnings.connect(lambda values: errors.extend(value.toString() for value in values))
        engine.addImageProvider('desktop', main.IconProvider())
        for key, value in (('controller', controller), ('windowedPreview', True), ('headlessPreview', True)):
            engine.rootContext().setContextProperty(key, value)
        engine.load(QUrl.fromLocalFile(str(Path(main.__file__).parent / 'qml/Main.qml')))
        assert engine.rootObjects(), errors
        window = engine.rootObjects()[0]
        window.resize(args.width, args.height)
        recorder = ShortcutRecorder(controller, engine, window)
        controller.shortcut_recorder = recorder

        def choose(identifier):
            controller.chooseModal(next(i for i, value in enumerate(controller.modal['options']) if value['id'] == identifier))

        def wait_for_dialog():
            panel = window.findChild(QObject, 'dialogPanel')
            shade = window.findChild(QObject, 'modalShade')
            deadline, settled_since = time.monotonic() + 2, None
            while time.monotonic() < deadline:
                loop = QEventLoop()
                QTimer.singleShot(10, loop.quit)
                loop.exec()
                settled = (panel.property('geometryReady') and not panel.property('resizing')
                           and abs(panel.property('width') - panel.property('targetWidth')) < 0.1
                           and abs(panel.property('height') - panel.property('targetHeight')) < 0.1
                           and shade.property('opacity') >= 0.999)
                if not settled:
                    settled_since = None
                elif settled_since is None:
                    settled_since = time.monotonic()
                elif time.monotonic() - settled_since >= 0.04:
                    return
            raise AssertionError(('快捷键弹窗未达到稳定终态', panel.property('width'), panel.property('height'),
                                  panel.property('targetWidth'), panel.property('targetHeight')))

        def capture(name, target=None):
            target = target or window
            if target is window:
                wait_for_dialog()
            else:
                QTest.qWait(80)
            expression = QQmlExpression(QQmlEngine.contextForObject(target), target, '''
                JSON.stringify((function() {
                    const result = []
                    function visit(item) {
                        if (!item.visible) return
                        if (['dialogPanel', 'dialogContent', 'shortcutRecordingTitle', 'recordedShortcut'].includes(item.objectName)) {
                            const point = item.mapToItem(contentItem, 0, 0)
                            result.push({name: item.objectName, x: point.x, y: point.y, width: item.width, height: item.height})
                        }
                        for (const child of item.children) visit(child)
                    }
                    visit(contentItem)
                    return result
                })())
            ''')
            value, undefined = expression.evaluate()
            assert not undefined and not expression.hasError(), expression.error().toString()
            rectangles = json.loads(value)
            assert len(rectangles) == 2
            for rect in rectangles:
                assert rect['x'] >= 0 and rect['y'] >= 0, rect
                assert rect['x'] + rect['width'] <= target.width() + 1, rect
                assert rect['y'] + rect['height'] <= target.height() + 1, rect
            bounds.append({'capture': name, 'rectangles': rectangles})
            assert target.grabWindow().save(str(args.output / (name + '.png')))
            captures.append(name)

        try:
            controller.setPage('home')
            window.requestActivate()
            wait_until(lambda: window.isActive() and window.activeFocusItem() is not None)
            QTest.keyClick(window, Qt.Key_F1)
            assert controller.modal['source'] == 'quick-settings'
            QTest.keyClick(window, Qt.Key_Return)
            assert controller.modal['source'] == 'shortcut-help'
            capture('shortcut-help')
            menu = window.findChild(QObject, 'menuList')
            row = menu.property('currentItem')
            icons = []
            items = [row]
            while items:
                item = items.pop()
                if item.objectName() == 'inputPromptIcon' and item.isVisible():
                    icons.append(item)
                items.extend(item.childItems())
            assert {icon.property('keyId') for icon in icons} == {'keyboard_ctrl', 'keyboard_shift', 'keyboard_escape'}
            wait_until(lambda: all(icon.property('status') == 1 for icon in icons))
            title = row.findChild(QObject, 'settingOptionLabel')
            caps = row.findChild(QObject, 'shortcutBindingViewport')
            assert caps is not None
            assert caps.x() >= title.mapToItem(row, title.width(), 0).x()
            assert abs(caps.y() + caps.height() / 2 - row.height() / 2) < 1
            assert abs(title.mapToItem(row, 0, title.height() / 2).y() - row.height() / 2) < 1
            assert menu.property('contentHeight') > menu.property('height')
            last = len(controller.modal['options']) - 1
            for _ in range(last):
                QTest.keyClick(window, Qt.Key_Down)
            assert controller.modal['index'] == last
            wait_until(lambda: menu.property('contentY') > 0)
            QTest.keyClick(window, Qt.Key_Escape)
            assert controller.modal['source'] == 'quick-settings'
            assert controller.modal['options'][controller.modal['index']]['id'] == 'shortcut-help'
            QTest.keyClick(window, Qt.Key_Escape)
            assert controller.navigation.page == 'home' and not controller.modal

            controller._write_shortcut('console', ['C-S-Escape', *[f'C-A-S-W-F{n}' for n in range(5, 12)]])
            QTest.keyClick(window, Qt.Key_F1)
            QTest.keyClick(window, Qt.Key_Return)
            wait_for_dialog()
            scroll_state = QQmlExpression(QQmlEngine.contextForObject(menu), menu, '''
                (() => {
                    const caps = currentItem.children.find(item => item.objectName === "shortcutBindingViewport")
                    return JSON.stringify([caps.contentX, caps.contentWidth - caps.width])
                })()
            ''')
            _, scroll_limit = json.loads(scroll_state.evaluate()[0])
            assert scroll_limit > 0
            for _ in range(8):
                QTest.keyClick(window, Qt.Key_Right)
            assert json.loads(scroll_state.evaluate()[0])[0] == scroll_limit
            QTest.keyClick(window, Qt.Key_Left)
            assert json.loads(scroll_state.evaluate()[0])[0] < scroll_limit
            QTest.keyClick(window, Qt.Key_Escape)
            QTest.keyClick(window, Qt.Key_Escape)
            controller._write_shortcut('console', None)
            controller.setPage('settings')

            controller.activateSetting('shortcuts')
            capture('groups')
            choose('power')
            assert all(controller.modal['options'][index]['subtitle'].endswith(('Unbound', '未绑定')) for index in (2, 3, 4))
            capture('unbound-power-actions')
            controller.dispatch('back')
            choose('navigation')
            choose('terminal')
            capture('bindings')
            choose('0')
            assert recorder.window is not None
            capture('recording', recorder.window)
            QTest.keyClick(recorder.window, Qt.Key_VolumeUp)
            assert recorder.sequence == 'XF86AudioRaiseVolume'
            QTest.keyClick(recorder.window, Qt.Key_F24, Qt.ControlModifier)
            assert not recorder.sequence and recorder.error
            QTest.keyClick(recorder.window, Qt.Key_Z)
            assert not recorder.sequence and recorder.error
            QTest.keyClick(recorder.window, Qt.Key_P, Qt.ControlModifier | Qt.AltModifier)
            assert recorder.sequence == 'C-A-p'
            capture('recorded', recorder.window)
            QTest.keyClick(recorder.window, Qt.Key_Return)
            assert recorder.window is None and controller.modal['kind'] == 'confirm'
            assert ('全屏截图' if args.language == 'zh_CN' else 'Full-screen screenshot') in json.loads(controller.snapshotJson)['modal']['body']
            capture('conflict')
            controller.dispatch('right')
            controller.dispatch('accept')
            assert controller.shortcut_store.bindings()['terminal'] == ['C-A-p']
            assert controller.shortcut_store.bindings()['screenshot'] == ['Print']
            choose('clear')
            assert controller.shortcut_store.bindings()['terminal'] == []
            capture('cleared')
            choose('reset')
            assert controller.shortcut_store.bindings()['terminal'] == ['C-A-t']
            choose('0')
            QTest.keyClick(recorder.window, Qt.Key_Escape)
            assert recorder.window is None
            choose('add')
            assert recorder.timeout_timer.interval() == 15000
            recorder.timeout_timer.start(20)
            wait_until(lambda: recorder.window is None)
            assert recorder.window is None
            recorder.timeout_timer.setInterval(15000)
            choose('add')
            recorder.activeChanged(False)
            assert recorder.window is None
            controller.dispatch('back')
            controller.dispatch('back')
            choose('reset-all')
            capture('reset-confirmation')
            controller.dispatch('right')
            controller.dispatch('accept')
            assert controller.shortcut_store.overrides == {}
            assert not controller.backend.actions and not errors, errors
            report = {'qmlErrors': errors, 'captures': captures, 'bounds': bounds,
                      'language': args.language, 'theme': args.theme, 'viewport': [args.width, args.height]}
            (args.output / 'report.json').write_text(json.dumps(report, indent=2))
            print(json.dumps(report))
        finally:
            recorder.close()
            window.close()
            controller.close()
            del engine
            app.processEvents()


if __name__ == '__main__':
    run()
