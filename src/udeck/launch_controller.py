"""
[INPUT]: 依赖内置应用白名单、启动状态机与会话 D-Bus。
[OUTPUT]: 提供内置应用的文件启动、单实例转发与失败反馈。
[POS]: 桌面启动编排；复用原生应用输入交接协议。
[PROTOCOL]: Update this header on change, then check AGENTS.md
"""

import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from PySide6.QtCore import QTimer
from PySide6.QtDBus import QDBusConnection, QDBusMessage, QDBusPendingCallWatcher

from .app_routing import native_app_id, object_path, service_name
from .i18n import Msg, error_text, tr
from .launch import LaunchTracker
from .mock import mock_apps


class LaunchControls:
    def _application_entries(self):
        if self.mock:
            return mock_apps()
        if hasattr(self.catalog, "native_entries"):
            return self.catalog.native_entries()
        return self.catalog.entries()

    @staticmethod
    def _native_applications(entries):
        return [entry for entry in entries if native_app_id(entry.get("id"))]

    def _restore_app_category(self):
        if self.category != "All" and not any(entry["category"] == self.category for entry in self.applications):
            self.category = "All"

    def _init_loading(self, defer_startup):
        self.startup = {"active": defer_startup, "phase": "preparing" if defer_startup else "complete"}
        self.launches = LaunchTracker()
        self.app_launch = self.launches.snapshot()
        self.launch_executor = ThreadPoolExecutor(max_workers=2, thread_name_prefix="udeck-launch")
        self._launch_closing = False
        self._launch_calls = set()
        self.launchFinished.connect(self._launch_finished)
        self.startupLoaded.connect(self._startup_loaded)
        self.launch_timer = QTimer(self)
        self.launch_timer.setInterval(50)
        self.launch_timer.timeout.connect(self._advance_launches)

    def _startup_frame(self):
        if not self.startup["active"] or self._launch_closing:
            return
        if self.startup["phase"] == "preparing":
            self.startup["phase"] = "scanning"
            QTimer.singleShot(0, self._load_startup)
        elif self.startup["phase"] == "ready":
            self.startup = {"active": False, "phase": "complete"}
            self._publish()

    def _load_startup(self):
        if self._launch_closing:
            return

        def complete(future):
            try:
                result = (future.result(), None)
            except Exception as error:
                result = ([], error)
            if not self._launch_closing:
                self.startupLoaded.emit(result)

        self.launch_executor.submit(self._application_entries).add_done_callback(complete)

    def _complete_startup(self, result):
        if self._launch_closing:
            return
        entries, error = result
        self.applications = self._native_applications(entries)
        self._restore_app_category()
        self.startup["phase"] = "ready"
        if error:
            self.notify(tr(Msg.COULD_NOT_READ_THE_APPLICATION_LIST_ERROR, error=error_text(error)))
        if not self.mock:
            self._browse(Path.home())
        self._publish()

    def _window_observable(self):
        return self.mock or bool(self.window_service and self.window_service.available)

    def _refresh_launch(self):
        self.app_launch = self.launches.snapshot()
        if self.launches.requests:
            if not self.launch_timer.isActive():
                self.launch_timer.start()
        else:
            self.launch_timer.stop()

    def _start_application(self, item, files=()):
        if self._launch_closing:
            return
        app_id = native_app_id(item.get("id"))
        if app_id is None or (app_id.endswith(".Terminal") and files):
            self.notify(tr(Msg.EXTERNAL_APPLICATIONS_DISABLED))
            return
        files = tuple(str(Path(path).absolute()) for path in files)
        token, created = self.launches.begin(item, observable=self._window_observable(), files=files)
        self._refresh_launch()
        self._publish()
        if not created:
            return
        if self.mock:
            self.config.remember(item["id"])
            self.launches.submitted(token)

            def preview_finished():
                if not self._launch_closing:
                    self.launches.finish(token)
                    self._refresh_launch()
                    self._publish()

            QTimer.singleShot(650, self, preview_finished)
            return

        if self._forward_application(item, token, files):
            return
        self._submit_application(item, token, files)

    def _forward_application(self, item, token, files=()):
        app_id = native_app_id(item.get('id'))
        if app_id is None:
            return False
        bus = QDBusConnection.sessionBus()
        if not bus.isConnected():
            return False
        payload = json.dumps({'files': files, 'command': ''})
        if app_id.endswith('.Terminal'):
            from .terminal.core import parse_launch

            payload = parse_launch([])[0].to_json()
        message = QDBusMessage.createMethodCall(service_name(app_id), object_path(app_id),
                                                app_id + '.Control', 'Open')
        message.setArguments([payload])
        watcher = QDBusPendingCallWatcher(bus.asyncCall(message, 2000), self)
        self._launch_calls.add(watcher)

        def finished(*_args):
            if watcher not in self._launch_calls:
                return
            self._launch_calls.remove(watcher)
            reply = watcher.reply()
            watcher.deleteLater()
            if self._launch_closing:
                return
            if reply.type() == QDBusMessage.MessageType.ErrorMessage:
                if reply.errorName() in ('org.freedesktop.DBus.Error.ServiceUnknown',
                                         'org.freedesktop.DBus.Error.NameHasNoOwner'):
                    self._submit_application(item, token, files)
                    return
                error = RuntimeError(reply.errorMessage())
            elif len(reply.arguments()) != 1 or not isinstance(reply.arguments()[0], str):
                error = RuntimeError('Invalid application response')
            else:
                error = RuntimeError(reply.arguments()[0]) if reply.arguments()[0] else None
            self.launchFinished.emit((token, item['id'], error))

        watcher.finished.connect(finished)
        if watcher.isFinished():
            QTimer.singleShot(0, finished)
        return True

    def _submit_application(self, item, token, files=()):

        def complete(future):
            try:
                future.result()
                error = None
            except Exception as failure:
                error = failure
            if not self._launch_closing:
                self.launchFinished.emit((token, item["id"], error))

        def launch():
            if files:
                return self.catalog.launch(item["id"], files)
            return self.catalog.launch(item["id"])

        self.launch_executor.submit(launch).add_done_callback(complete)

    def _complete_launch(self, result):
        if self._launch_closing:
            return
        token, identifier, error = result
        notice = None
        if error:
            notice = self.launches.fail(token, error)
        else:
            self.launches.submitted(token)
            try:
                self.config.remember(identifier)
            except OSError as failure:
                notice = tr(Msg.THE_OPERATION_COMPLETED_BUT_STATUS_COULD_NOT_BE_UPDATED_VALUE0, value0=failure)
        self._refresh_launch()
        if notice:
            self.notify(notice)
        else:
            self._publish()

    def _advance_launches(self):
        previous = self.app_launch
        notices = self.launches.advance(observable=self._window_observable())
        self._refresh_launch()
        if notices:
            for notice in notices:
                self.notify(notice)
        elif previous != self.app_launch:
            self._publish()

    def _dismiss_launch(self):
        self.launches.dismiss()
        self._refresh_launch()
        self._publish()

    def _close_loading(self):
        self._launch_closing = True
        self.launch_timer.stop()
        self.launches.requests.clear()
        self.launches.dismiss()
        for watcher in self._launch_calls:
            watcher.deleteLater()
        self._launch_calls.clear()
        self.launch_executor.shutdown(wait=False, cancel_futures=True)
