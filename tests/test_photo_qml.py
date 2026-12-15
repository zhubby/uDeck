"""[INPUT]: 依赖真实 Qt Quick 窗口、图库和临时图片。
[OUTPUT]: 检查网格、键盘、指针、视图切换和翻译。
[POS]: 两种窗口尺寸、语言和主题的端到端回归。
[PROTOCOL]: Update this header on change, then check AGENTS.md
"""

import time
from pathlib import Path

import pytest
from PySide6.QtCore import QCoreApplication, QPointF, Qt, QUrl
from PySide6.QtGui import QColor, QImage
from PySide6.QtQml import QQmlApplicationEngine
from PySide6.QtQuick import QQuickItem
from PySide6.QtQuickControls2 import QQuickStyle
from PySide6.QtTest import QTest
from shiboken6 import delete

import udeck
from udeck.apps.photo.images import PhotoProvider
from udeck.apps.runtime import make_controller
from udeck.core import ConfigStore
from udeck.icons import IconProvider


def wait_until(predicate):
    deadline = time.monotonic() + 4
    while not predicate() and time.monotonic() < deadline:
        QCoreApplication.processEvents()
        time.sleep(.005)
    assert predicate()


@pytest.mark.parametrize("width,height", [(1280, 720), (960, 600)])
@pytest.mark.parametrize("language", ["zh_CN", "en"])
@pytest.mark.parametrize("theme", ["classic", "dark"])
def test_photo_window(qt_application, tmp_path, monkeypatch, width, height, language, theme):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    if QQuickStyle.name() != "Basic":
        QQuickStyle.setStyle("Basic")
    config = ConfigStore(tmp_path / "settings.json")
    config.data["preferences"].update(language=language, theme=theme)
    config.save()
    folder = tmp_path / "Pictures"
    folder.mkdir()
    for i in range(18):
        image = QImage(160, 120, QImage.Format.Format_RGB32)
        image.fill(QColor.fromHsv(i * 20, 128, 180))
        assert image.save(str(folder / f"{i}.png"))
    c = make_controller("photo", tmp_path, tmp_path / "settings.json")
    c.isolated = True
    engine = QQmlApplicationEngine()
    engine.addImageProvider("desktop", IconProvider())
    engine.addImageProvider("photo", PhotoProvider(c.images))
    engine.rootContext().setContextProperty("controller", c)
    engine.rootContext().setContextProperty("windowed", True)
    errors = []
    engine.warnings.connect(lambda warnings: errors.extend(w.toString() for w in warnings))
    try:
        source = Path(udeck.__file__).parent / "apps/common/qml/Main.qml"
        engine.load(QUrl.fromLocalFile(str(source.resolve())))
        assert engine.rootObjects(), errors
        window = engine.rootObjects()[0]
        c.window = window
        window.resize(width, height)
        c.start()
        wait_until(lambda: window.findChild(QQuickItem, "photoGrid") and len(c.library.items) == 18)
        grid = window.findChild(QQuickItem, "photoGrid")
        tabs = window.findChild(QQuickItem, "appTabs")
        wait_until(lambda: grid.width() > 0 and grid.height() > 0)
        assert tabs.isVisible() and grid.property("columns") == c.columns == (5 if width == 1280 else 4)
        wait_until(lambda: all(r["cover"] for r in c.cardModel.entries[:c.columns * 3]))
        c._library_changed()
        wait_until(lambda: all(r["cover"] for r in c.cardModel.entries[:c.columns * 3]))
        c.select(c.library.items[2]["id"])
        for key in (Qt.Key_Return, Qt.Key_Right, Qt.Key_PageDown, Qt.Key_Return):
            QTest.keyClick(window, key)
        wait_until(lambda: c.photoView["url"] and c.photoView["zoom"] == 1.5)
        assert c.photoView["number"] == 5 and not tabs.isVisible()
        assert window.findChild(QQuickItem, "photoViewer").isVisible()
        QTest.keyClick(window, Qt.Key_F2)
        assert c.photoView["zoom"] == 1
        button = window.findChild(QQuickItem, "photoPrev")
        point = button.mapToScene(QPointF(button.width()/2, button.height()/2)).toPoint()
        QTest.mouseClick(window, Qt.LeftButton, Qt.NoModifier, point)
        wait_until(lambda: c.photoView["number"] == 4)
        QTest.keyClick(window, Qt.Key_Right)
        QTest.keyClick(window, Qt.Key_Escape)
        wait_until(lambda: grid.isVisible() and c.selectedIndex == 4)
        QTest.keyClick(window, Qt.Key_F3)
        assert c.menus
        QTest.keyClick(window, Qt.Key_Escape)
        QTest.keyClick(window, Qt.Key_A)
        assert not c.menus and c.page == "library" and c.selectedIndex == 4
        assert not errors, errors
    finally:
        c.close()
        delete(engine)
