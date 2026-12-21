"""
[INPUT]: 依赖共享应用控制器、媒体引擎和会话 D-Bus。
[OUTPUT]: 提供播放权限、暂停交接、控件导航、相对定位与进度持久化。
[POS]: Music 与 Video 的共同控制层；由引擎报告播放状态。
[PROTOCOL]: Update this header on change, then check AGENTS.md
"""


from PySide6.QtCore import Property, QObject, Slot
from PySide6.QtDBus import QDBusConnection, QDBusConnectionInterface, QDBusServiceWatcher
from PySide6.QtMultimedia import QMediaPlayer

from udeck.apps.common.controller import AppController
from udeck.apps.common.state import PlayQueue
from udeck.i18n import Msg, tr
from udeck.sounds import interaction

from .engine import MediaEngine

PLAYBACK_SERVICE = "io.github.zhubby.uDeck.MediaPlayback"
SEEK_STEP_SECONDS = 10


class MediaController(AppController):
    player_commands = ("previous", "play-pause", "next")

    def __init__(self, app, directory=None, language_path=None):
        super().__init__(app, directory, language_path)
        self.media = MediaEngine(self)
        self.media.changed.connect(self.publish)
        self.media.ended.connect(self.end_file)
        self.media.failed.connect(self.playback_failed)
        self.queue = PlayQueue()
        self.queue.items = self.store.data["queue"]
        self.queue.repeat = self.store.data["preferences"].get("repeat", "off")
        self.queue.shuffle = bool(self.store.data["preferences"].get("shuffle", False))
        self.album = ""
        self.controls = self.player_commands.index("play-pause")
        self.controls_visible = True
        self.inactive = 0
        self.external_cues = []
        self.external_name = ""
        self.playback_watcher = None

    @Property(QObject, constant=True)
    def player(self):
        return self.media.player

    @Property(bool, constant=True)
    def softwareRendering(self):
        return self.media.software

    @Slot(float)
    def seek(self, seconds):
        self.media.seek(seconds)

    def seek_by_step(self, forward):
        self.inactive = 0
        delta = SEEK_STEP_SECONDS if forward else -SEEK_STEP_SECONDS
        self.media.seek(self.media.player.position() / 1000 + delta)

    def play(self, item, seconds=0, queued=False):
        item = self.library.require(item["id"])
        if not self.claim_playback():
            return
        self.prepare_play(item, seconds, queued)
        self.error, self.notice = "", ""
        self.save_position()
        self.current = dict(item)
        self.external_cues, self.external_name = [], ""
        self.clear_menus()
        if self.page != "player":
            self.enter("player")
        self.controls_visible = True
        self.inactive = 0
        self.media.load(item, seconds * 1000)
        self.store.remember(item["id"])
        self.persist()
        self.publish()

    def claim_playback(self):
        bus = QDBusConnection.sessionBus()
        if self.isolated or not bus.isConnected():
            return True
        if self.playback_watcher is None:
            self.playback_watcher = QDBusServiceWatcher(PLAYBACK_SERVICE, bus, parent=self)
            self.playback_watcher.serviceOwnerChanged.connect(self.playback_owner_changed)
        # The bus serializes requests, so simultaneous starts cannot both own playback.
        reply = bus.interface().registerService(
            PLAYBACK_SERVICE, QDBusConnectionInterface.ServiceQueueOptions.ReplaceExistingService,
            QDBusConnectionInterface.ServiceReplacementOptions.AllowReplacement)
        if (reply.isValid()
                and reply.value() == QDBusConnectionInterface.RegisterServiceReply.ServiceRegistered.value):
            return True
        self.playback_failed(tr(Msg.AUDIO_PLAYBACK_UNAVAILABLE))
        return False

    def playback_owner_changed(self, service, old_owner, new_owner):
        bus = QDBusConnection.sessionBus()
        # A delayed notification must not pause a newer playback request of our own.
        owner = bus.interface().serviceOwner(PLAYBACK_SERVICE)
        if owner.isValid() and owner.value() == bus.baseService():
            return
        self.media.pause()
        self.controls_visible = True
        self.save_position()
        self.attempt(self.persist)
        self.publish()

    def save_position(self):
        if (self.current and self.media.identifier == self.current["id"]
                and not self.media.loading and not self.media.player.errorString()):
            ended = self.media.player.mediaStatus() == QMediaPlayer.MediaStatus.EndOfMedia
            self.store.data["positions"][self.current["id"]] = 0 if ended else self.media.player.position() / 1000

    def poll(self):
        super().poll()
        self.save_position()
        self.inactive += 1
        controls_changed = self.update_controls()
        if self.inactive % 5 == 0:
            self.attempt(self.persist)
        if controls_changed:
            self.publish()

    def extra_state(self):
        return {"media": self.media.snapshot(), "control": self.controls,
                "controlsVisible": self.controls_visible, "repeat": self.queue.repeat,
                "repeatLabel": {"off": tr(Msg.OFF), "all": tr(Msg.ALL_TRACKS), "one": tr(Msg.CURRENT_TRACK)}[self.queue.repeat],
                "shuffle": self.queue.shuffle, "album": self.album,
                "subtitleText": self.subtitle_text(), "videoFrameRevision": self.media.frame_revision}

    @Slot(str)
    @interaction
    def dispatch(self, action):
        self.inactive = 0
        if self.page == "player" and not self.menus:
            if action in ("left", "right"):
                self.seek_by_step(action == "right")
            elif action in ("up", "down"):
                previous = self.controls
                self.controls = max(0, min(len(self.player_commands) - 1, self.controls + (-1 if action == "up" else 1)))
                if self.controls != previous:
                    self.feedback("navigate")
            elif action == "accept":
                if self.controls_visible:
                    self.command(self.player_commands[self.controls])
                self.controls_visible = True
            elif action in ("previous-tab", "next-tab"):
                self.command("previous" if action == "previous-tab" else "next")
            else:
                super().dispatch(action)
            if action != "accept":
                self.controls_visible = True
            self.publish()
            return
        super().dispatch(action)

    @Slot(str)
    @interaction
    def command(self, command):
        if command == "play-pause":
            if self.media.player.source().isEmpty():
                return
            self.feedback("accept")
            if self.media.player.mediaStatus() == QMediaPlayer.MediaStatus.EndOfMedia:
                self.notice = ""
            if self.media.snapshot()["playing"] or self.claim_playback():
                self.media.toggle()
        elif command in ("previous", "next"):
            self.feedback("accept")
            self.attempt(lambda: self.next_track(-1 if command == "previous" else 1))
        elif command in ("seek-backward", "seek-forward"):
            self.seek_by_step(command == "seek-forward")
        elif command == "now-playing" and self.current:
            if self.page != "player":
                self.enter("player")
        elif command == "hide-controls":
            self.controls_visible = False
            self.clear_menus()
        elif command == "seek":
            self.prompt(tr(Msg.POSITION_IN_SECONDS), lambda value: self.media.seek(float(value)))
        else:
            super().command(command)
        self.publish()

    def end_file(self):
        if self.current:
            self.store.data["positions"][self.current["id"]] = 0
        self.finished_playback()

    def playback_failed(self, text):
        self.error = tr(Msg.PLAYBACK_FAILED_ERROR, error=text)
        self.controls_visible = True
        self.publish()

    def output_menu(self):
        options = []
        for device in self.media.devices.audioOutputs():
            key = bytes(device.id()).hex()
            options.append(self.setting_option(device.description(), lambda key=key: self.change_output(key),
                                               "audio-card", navigate=False,
                                               current=device.id() == self.media.output.device().id()))
        self.menu(tr(Msg.AUDIO_OUTPUT), options, tr(Msg.CURRENT_OUTPUT_NAME, output=self.media.snapshot()["output"]), icon="audio-card")

    def change_output(self, identifier):
        self.media.set_output(identifier)
        self.pop_menu()

    def stop_source(self):
        self.save_position()
        self.attempt(self.persist)
        self.media.close()

    def persist(self):
        self.store.data["queue"] = self.queue.items
        self.store.data["preferences"].update(repeat=self.queue.repeat, shuffle=self.queue.shuffle)
        super().persist()

    def close(self):
        if self._closed:
            return
        self.save_position()
        super().close()
        self.media.close()
        if self.playback_watcher is not None:
            self.playback_watcher.serviceOwnerChanged.disconnect(self.playback_owner_changed)
            self.playback_watcher.setWatchedServices([])
            QDBusConnection.sessionBus().unregisterService(PLAYBACK_SERVICE)

    def open_item(self, identifier):
        self.play(self.library.require(identifier))

    def update_controls(self):
        return False

    def prepare_play(self, item, seconds, queued):
        pass

    def subtitle_text(self):
        return ""

    def settings_options(self):
        return [self.setting_option(tr(Msg.AUDIO_OUTPUT), self.output_menu, "audio-card", self.media.snapshot()["output"])]

    def library_options(self):
        return [(tr(Msg.SEARCH), lambda: self.prompt(tr(Msg.SEARCH_LIBRARY), self.search, self.filter)),
                (tr(Msg.SOURCES), self.sources_menu), (tr(Msg.REFRESH_LIBRARY), self.refresh)]

    def context(self):
        self.menu(tr(Msg.LIBRARY_ACTIONS), self.library_options())

def time_label(seconds):
    seconds = max(0, int(seconds))
    return f"{seconds // 60:02d}:{seconds % 60:02d}"
