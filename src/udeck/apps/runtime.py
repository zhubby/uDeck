"""
[INPUT]: 依赖应用控制器、库扫描、共享圆点、Qt Quick 和会话 D-Bus。
[OUTPUT]: 提供交接显示、临时看图、指针、系统状态诊断与退出请求。
[POS]: 应用共用运行层；输入释放和游戏暂停先于前台显示。
[PROTOCOL]: Update this header on change, then check AGENTS.md
"""

import json
import os
import sys
import tempfile
import time
from pathlib import Path

from PySide6.QtCore import QObject, Qt, QTimer, QUrl, Slot
from PySide6.QtDBus import QDBusConnection, QDBusInterface, QDBusMessage, QDBusPendingCallWatcher
from PySide6.QtQml import QQmlApplicationEngine
from PySide6.QtQuick import QQuickWindow  # noqa: F401
from PySide6.QtWidgets import QApplication
from shiboken6 import delete

from udeck.app_routing import APP_IDS, object_path, service_name
from udeck.apps import __version__
from udeck.apps.common.library import EXTENSIONS
from udeck.build_info import snapshot as build_snapshot
from udeck.core import ConfigStore
from udeck.cursor import PointerCursor
from udeck.i18n import Msg, tr
from udeck.icons import IconProvider
from udeck.performance import StartupTrace
from udeck.qml_cache import configure_qml_cache
from udeck.sounds import InterfaceSounds


def present_after_input_handoff(bus, app_id, parent, present, *, prepare=None):
    message = QDBusMessage.createMethodCall('io.github.zhubby.uDeck', '/io/github/zhubby/uDeck',
                                            'io.github.zhubby.uDeck.Control', 'PrepareNativeApp')
    message.setArguments([app_id])
    watcher = QDBusPendingCallWatcher(bus.asyncCall(message, 1000), parent)
    completed = False

    def finished(_watcher):
        nonlocal completed
        if completed:
            return
        completed = True
        try:
            if prepare and not watcher.isError() and watcher.reply().arguments() == [True]:
                prepare(present)
            else:
                present()
        finally:
            watcher.deleteLater()

    watcher.finished.connect(finished)
    if watcher.isFinished():
        finished(watcher)


def make_controller(app, directory=None, language_path=None):
    if app == "photo":
        from udeck.apps.photo.controller import PhotoController

        return PhotoController(directory, language_path)
    if app == "agent":
        from udeck.apps.agent.controller import AgentController

        return AgentController(directory, language_path)
    if app == "music":
        from udeck.apps.music.controller import MusicController

        return MusicController(directory, language_path)
    if app == "video":
        from udeck.apps.video.controller import VideoController

        return VideoController(directory, language_path)
    if app == "browser":
        from udeck.apps.browser.controller import BrowserController

        return BrowserController(directory, language_path)
    if app == "reader":
        from udeck.apps.reader.controller import ReaderController

        return ReaderController(directory, language_path)
    if app == "emulator":
        from udeck.apps.emulator.controller import EmulatorController

        return EmulatorController(directory, language_path)
    raise ValueError(f"Unknown uDeck application: {app}")


class AppControl(QObject):
    def __init__(self, controller, show, errors, started, trace=None):
        super().__init__()
        self.controller, self.show = controller, show
        self.errors, self.started = errors, started
        self._pending_file_open = None
        controller.closed.connect(self._clear_pending_file_open)
        controller.scanCancelled.connect(self._clear_pending_file_open)
        self.trace = trace or StartupTrace(started=started)

    def _clear_pending_file_open(self):
        if self._pending_file_open is not None:
            library, ready = self._pending_file_open
            self._pending_file_open = None
            library.changed.disconnect(ready)
            library.lost.disconnect(ready)

    @Slot(str, result=str)
    def Open(self, payload):
        try:
            request = json.loads(payload)
            if (not isinstance(request, dict)
                    or (request.get("command") is not None and not isinstance(request["command"], str))
                    or not isinstance(request.get("files", []), list)
                    or not all(isinstance(value, str) for value in request.get("files", []))):
                raise ValueError("Expected an object with a command string and a list of file paths")
            command = request.get("command")
            if (not command and not request.get("files") and self.controller.app == "emulator"
                    and self.controller.engine.running()):
                command = "pause-game"
            if command:
                self.controller.command(command)
            if request.get("files"):
                self.open_files(request["files"])
            elif self.controller.app == "photo" and not self.controller.external:
                self.controller.start()
            # A covered Wayland game may stop servicing its command loop.
            # The emulator presents its menu after RetroArch confirms the pause.
            if command != "pause-game":
                self.trace.request_activation()
                self.show()
            return ""
        except (ValueError, OSError, RuntimeError) as error:
            return str(error)

    def open_files(self, files):
        controller = self.controller
        if controller.app == "agent" and files:
            raise ValueError("Select an Agent working directory in the application")
        if controller.app == "browser":
            for url in files:
                controller.openLink(url)
            return
        if not files:
            return
        self._clear_pending_file_open()
        if controller.app == "photo":
            controller.open_external(files[0])
            return
        paths = []
        for value in files:
            url = QUrl(value)
            if url.scheme() and not url.isLocalFile():
                raise ValueError(tr(Msg.CHOOSE_A_LOCAL_FILE))
            paths.append(Path(url.toLocalFile() if url.isLocalFile() else value).expanduser().resolve(strict=True))
        for path in paths:
            if not path.is_file():
                raise ValueError(tr(Msg.CHOOSE_A_FILE))
            if controller.app != "emulator" and path.suffix.lower() not in EXTENSIONS[controller.app]:
                raise ValueError(tr(Msg.UNSUPPORTED_FILE_FORMAT_NAME, name=path.name))
        if controller.app == "emulator":
            controller.accept_file_paths(paths)
        added = False
        for path in paths:
            if not any(Path(s.path) in path.parents for s in controller.library.sources):
                controller.library.add(path.parent)
                added = True
        wanted = str(paths[0])
        library = controller.library

        def fail(error):
            self._clear_pending_file_open()

            def report():
                raise OSError(error)

            controller.attempt(report)

        def ready(*_arguments):
            if controller._closed:
                self._clear_pending_file_open()
                return
            sources = [source for source in library.sources if Path(source.path) in paths[0].parents]
            if not sources or not any(source.available() for source in sources):
                fail(tr(Msg.SOURCE_DISCONNECTED_RECONNECT_THE_FOLDER_IN_SOURCES))
                return
            item = next((item for item in library.items if item["path"] == wanted), None)
            if item:
                self._clear_pending_file_open()
                controller.attempt(lambda: controller.open_item(item["id"]))
                controller.publish()
            elif controller.app != "emulator" and not any(source.id in library.pending for source in sources):
                error = next((library.errors.get(source.id) for source in sources if library.errors.get(source.id)), "")
                fail(error or tr(Msg.FILE_NOT_FOUND_IN_LIBRARY_NAME, name=paths[0].name))

        try:
            if not added and controller.app != "emulator" and not any(item["path"] == wanted for item in library.items):
                library.refresh()
            self._pending_file_open = library, ready
            library.changed.connect(ready)
            library.lost.connect(ready)
            ready()
        except (OSError, ValueError, RuntimeError):
            self._clear_pending_file_open()
            raise

    @Slot(result=str)
    def Diagnose(self):
        window = self.controller.window
        status = window.property("systemStatus") if window else None
        status_bar = window.findChild(QObject, "statusBar") if window else None
        rendered_status = status_bar.property("snapshot") if status_bar else None
        if hasattr(rendered_status, "toVariant"):
            rendered_status = rendered_status.toVariant()
        return json.dumps({"app": self.controller.app, "version": __version__,
                           "build": build_snapshot(),
                           "uptime": round(time.monotonic() - self.started, 2),
                           "qmlErrors": self.errors,
                           "performance": self.trace.snapshot(),
                           "returnToHome": self.controller.return_trace.snapshot(),
                           "windowActive": bool(window and window.isActive()),
                           "systemStatus": status.snapshot if status else {},
                           "renderedSystemStatus": rendered_status or {},
                           "state": (self.controller.diagnostic_state() if self.controller.app == "agent"
                                     else json.loads(self.controller.snapshotJson))}, ensure_ascii=False)

    @Slot(int, bool)
    def Route(self, generation, enabled):
        if self.controller.inputs:
            self.controller.inputs.route(generation, enabled)

    @Slot(result=str)
    def RuntimeInfo(self):
        return json.dumps(self.controller.runtimeInfo(), ensure_ascii=False)

    @Slot(result=str)
    def RequestQuit(self):
        try:
            self.controller.requestQuit()
            return ""
        except (ValueError, OSError, RuntimeError) as error:
            return str(error)

    @Slot(int, str)
    def Shoulder(self, generation, action):
        if self.controller.inputs:
            self.controller.inputs.shoulder(generation, action)

    @Slot(str, result=str)
    def Action(self, action):
        self.controller.command(action)
        return ""


def main(argv=None, *, options=None, trace=None):
    from .main import parse_options

    trace = trace or StartupTrace()
    trace.mark('runtimeImported')
    options = options or parse_options(argv)
    os.environ.setdefault("QT_QUICK_CONTROLS_STYLE", "Basic")
    configure_qml_cache()
    if os.environ.get("QT_QPA_PLATFORM") == "offscreen":
        os.environ.setdefault("QT_QUICK_BACKEND", "software")
    if options.app in ("browser", "reader"):
        from PySide6.QtWebEngineQuick import QtWebEngineQuick

        QtWebEngineQuick.initialize()
    application = QApplication(["udeck-" + options.app])
    trace.mark('qtReady')
    application.setApplicationName(APP_IDS[options.app])
    application.setDesktopFileName(APP_IDS[options.app])
    application.setOrganizationName("uDeck")
    application.setQuitOnLastWindowClosed(False)
    bus = QDBusConnection.sessionBus()
    app_id = APP_IDS[options.app]
    service, path, interface = service_name(app_id), object_path(app_id), app_id + ".Control"
    remote = QDBusInterface(service, path, interface, bus)
    if not options.isolated and remote.isValid():
        result = remote.call("Diagnose" if options.doctor else "Open", *([] if options.doctor else [
            json.dumps({"files": options.files, "command": options.command or ""})]))
        if result.type() == QDBusMessage.MessageType.ErrorMessage:
            print(result.errorMessage(), file=sys.stderr)
            return 1
        response = result.arguments()[0] if result.arguments() else ""
        if response:
            print(response, file=sys.stdout if options.doctor else sys.stderr)
        return 0 if options.doctor or not response else 1
    if options.doctor:
        print(json.dumps({"app": options.app, "running": False}))
        return 0
    if options.command == "pause-game":
        print("No uDeck game session is running", file=sys.stderr)
        return 1
    registered = not options.isolated and bus.isConnected() and bus.registerService(service)
    if not options.isolated and not registered:
        from udeck.ipc_client import forward_existing

        try:
            if forward_existing(app_id, json.dumps({'files': options.files, 'command': options.command or ''})) is not None:
                return 0
        except RuntimeError as error:
            print(str(error), file=sys.stderr)
            return 1
        print("Cannot register the graphical session service; launch from the desktop", file=sys.stderr)
        return 1
    temporary = tempfile.TemporaryDirectory(prefix="udeck-app-preview-") if options.isolated and not options.data_dir else None
    directory = options.data_dir or (Path(temporary.name) if temporary else None)
    language_path = Path(directory) / "settings.json" if options.isolated else None
    if options.language and language_path:
        config = ConfigStore(language_path)
        config.data["preferences"]["language"] = options.language
        config.save()
    controller = make_controller(options.app, directory, language_path)
    trace.mark('controllerReady')
    controller.isolated = options.isolated
    if options.language:
        controller.language = options.language
    engine = QQmlApplicationEngine()
    engine.addImageProvider("desktop", IconProvider())
    if options.app == "photo":
        from udeck.apps.photo.images import PhotoProvider

        controller.library.first_batch = 12 if options.width < 1100 else 15
        engine.addImageProvider("photo", PhotoProvider(controller.images))
    if options.app in ("music", "video"):
        from udeck.apps.media.engine import FrameImages

        engine.addImageProvider("video", FrameImages(controller))
    if options.app == "reader":
        from udeck.apps.reader.controller import PdfImages

        engine.addImageProvider("pdf", PdfImages(controller))
    errors = []
    engine.warnings.connect(lambda warnings: errors.extend(w.toString() for w in warnings))
    engine.rootContext().setContextProperty("controller", controller)
    engine.rootContext().setContextProperty("windowed", options.windowed or options.isolated)
    engine.setInitialProperties({'presentationReady': options.isolated})
    engine.load(QUrl.fromLocalFile(str(Path(__file__).parent / "common/qml/Main.qml")))
    if not engine.rootObjects():
        controller.close()
        return 2
    window = engine.rootObjects()[0]
    trace.mark('qmlReady')
    window.frameSwapped.connect(trace.frame_swapped)
    window.activeChanged.connect(lambda: trace.active_changed(window.isActive()))
    window.activeChanged.connect(lambda: controller.return_trace.mark('focusReleased')
                                 if not window.isActive() else None)
    try:
        trace.graphics_api = window.rendererInterface().graphicsApi().name
    except (AttributeError, RuntimeError):
        pass
    window.setWidth(max(800, options.width))
    window.setHeight(max(500, options.height))
    controller.window = window
    if options.app == "photo":
        window.activeChanged.connect(lambda: controller.foreground(window.isActive()))
        controller.foreground(window.isActive())
    system_status = None
    if not options.isolated and bus.isConnected():
        from ..system_status import SystemStatus

        system_status = SystemStatus(bus, window)
        window.setProperty("systemStatus", system_status)
    sounds = InterfaceSounds(controller.config_path, window, silent=os.environ.get("QT_QPA_PLATFORM") == "offscreen")
    controller.soundRequested.connect(sounds.request)
    def present():
        window.setProperty('presentationReady', True)
        window.showNormal() if options.windowed or options.isolated else window.showFullScreen()
        window.raise_()
        window.requestActivate()
        window.requestUpdate()
        trace.active_changed(window.isActive())
        message = QDBusMessage.createMethodCall("io.github.zhubby.uDeck", "/io/github/zhubby/uDeck",
                                                "io.github.zhubby.uDeck.Control", "ActivateNativeApp")
        message.setArguments([app_id])
        if not options.isolated:
            bus.asyncCall(message)

    activation_generation = 0

    def show():
        nonlocal activation_generation
        activation_generation += 1
        generation = activation_generation
        if options.isolated:
            present()
        else:
            def current_present():
                if generation == activation_generation and not controller._closed:
                    present()

            def prepare(ready):
                if generation == activation_generation and not controller._closed and controller.inputs:
                    controller.inputs.prepare_foreground(ready)
                else:
                    ready()

            present_after_input_handoff(bus, app_id, window, current_present, prepare=prepare)

    controller.present.connect(show)
    controller.closed.connect(application.quit)
    if not options.isolated and not options.no_input and sys.platform == "linux":
        from udeck.apps.common.input import AppInput

        controller.inputs = AppInput(controller, app_id, ConfigStore().data["input"])
        window.activeChanged.connect(lambda: controller.inputs.set_foreground(window.isActive()))
        controller.inputs.set_foreground(window.isActive())
    application.setOverrideCursor(Qt.CursorShape.BlankCursor)
    pointer_cursor = PointerCursor(window, gamepad=controller.inputs.gamepad if controller.inputs else None)
    window.setProperty("pointerCursor", pointer_cursor)
    control = AppControl(controller, show, errors, time.monotonic(), trace)
    if registered:
        bus.registerObject(path, interface, control, QDBusConnection.RegisterOption.ExportAllSlots)
    for source in options.source:
        controller.attempt(lambda source=source: controller.library.add(source))
    if controller.library:
        controller.library.changed.connect(lambda: trace.mark('libraryReady') if not controller.library.pending else None)
    if options.app == "photo" and options.files:
        controller.attempt(lambda: control.open_files(options.files))
        if controller.external is None:
            controller.start()
    else:
        controller.start()
        if options.files:
            controller.attempt(lambda: control.open_files(options.files))
    if options.command:
        controller.command(options.command)
    show()
    def smoke():
        for index in range(len(controller.tabs())):
            controller.setTab(index)
            for action in ("down", "right", "up", "left", "context", "back", "quick-settings", "back"):
                controller.dispatch(action)
        controller.setTab(0)
        print(json.dumps({"smoke": "failed" if errors else "passed", "qmlErrors": errors,
                           "app": options.app, "appId": application.desktopFileName(),
                           "title": window.title()}, ensure_ascii=False), flush=True)
    if options.smoke_test:
        QTimer.singleShot(1200, smoke)
    if options.screenshot:
        def capture():
            options.screenshot.parent.mkdir(parents=True, exist_ok=True)
            if not window.grabWindow().save(str(options.screenshot)):
                errors.append("Screenshot failed")
        QTimer.singleShot(1700, capture)
    if options.quit_after or options.smoke_test:
        QTimer.singleShot(int((options.quit_after or 2.5) * 1000), application.quit)
    result = application.exec()
    pointer_cursor.close()
    sounds.close()
    # Destroy engine views before their Python controllers and media/PDF objects.
    controller.close()
    window.setProperty("allowClose", True)
    window.close()
    # Delete the QObject tree even while Python closures retain window wrappers.
    # WebEngine's profile must finish shutdown before isolated state is removed.
    delete(engine)
    application.restoreOverrideCursor()
    if registered:
        bus.unregisterObject(path)
        bus.unregisterService(service)
    if temporary:
        temporary.cleanup()
    return 2 if errors else result


def music():
    return main(["music", *sys.argv[1:]])


def video():
    return main(["video", *sys.argv[1:]])


def browser():
    return main(["browser", *sys.argv[1:]])


def reader():
    return main(["reader", *sys.argv[1:]])


def emulator():
    return main(["emulator", *sys.argv[1:]])


if __name__ == "__main__":
    raise SystemExit(main())
