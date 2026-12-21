import shutil
import subprocess
import wave

import pytest
from PySide6.QtCore import QEventLoop, QTimer

from udeck.apps.common.library import Source, scan
from udeck.apps.media.engine import MediaEngine
from udeck.apps.music.controller import MusicController
from udeck.apps.video.controller import VideoController
from udeck.i18n import Msg, render, tr


@pytest.fixture
def video(tmp_path):
    controller = VideoController(tmp_path / "state", tmp_path / "settings.json")
    controller.isolated = True
    try:
        yield controller
    finally:
        controller.close()


def test_video_end_reveals_controls_for_replay(video):
    video.current = {"id": "finished-video"}
    video.controls_visible = False

    video.end_file()

    assert video.snapshot()["controlsVisible"]
    assert video.notice == tr(Msg.PLAYBACK_FINISHED)
    assert video.store.data["positions"]["finished-video"] == 0


def test_media_poll_does_not_publish_when_only_position_persistence_changes(video, monkeypatch):
    published = []
    video.changed.connect(lambda: published.append(True))
    video.media.snapshot = lambda: {"playing": False}
    video.poll()
    video.poll()
    assert not published


def test_media_poll_publishes_once_when_video_controls_hide(video, monkeypatch):
    published = []
    video.changed.connect(lambda: published.append(True))
    video.page = "player"
    video.inactive = 4
    video.media.snapshot = lambda: {"playing": True}
    video.poll()
    assert len(published) == 1
    video.poll()
    assert len(published) == 1


def test_video_settings_ignore_the_legacy_music_resume_preference(video):
    video.store.data["preferences"]["resumeMusic"] = True

    video.settings()

    options = video.snapshot()["menu"]["options"]
    assert len(options) == 3
    assert all("checked" not in row for row in options)


def test_video_menu_displays_the_current_speed_after_returning_from_the_submenu(video):
    video.page = "player"
    video.dispatch("context")

    def speed_option():
        return next(row for row in video.snapshot()["menu"]["options"] if row["title"] == tr(Msg.SPEED))

    assert speed_option()["value"] == "1×"
    video.choose(video.snapshot()["menu"]["options"].index(speed_option()))
    rates = video.snapshot()["menu"]["options"]
    assert [row["title"] for row in rates if row.get("current")] == ["1×"]
    video.choose(next(index for index, row in enumerate(rates) if row["title"] == "1.5×"))

    assert speed_option()["value"] == "1.5×"


def test_video_transport_focus_reaches_both_seek_buttons_and_chapter_buttons(video, monkeypatch):
    calls = []
    monkeypatch.setattr(video.media.player, "position", lambda: 25000)
    monkeypatch.setattr(video.media, "seek", lambda seconds: calls.append(("seek", seconds)))
    monkeypatch.setattr(video, "next_track", lambda direction: calls.append(("chapter", direction)))
    video.page = "player"

    assert video.snapshot()["control"] == 2
    for action in ("up", "accept", "up", "accept", "down", "down", "down", "accept", "down", "accept"):
        video.dispatch(action)
    video.dispatch("left")
    video.dispatch("right")

    assert calls == [("seek", 15), ("chapter", -1), ("seek", 35), ("chapter", 1), ("seek", 15), ("seek", 35)]


@pytest.mark.parametrize("value", ["nan", "inf", "-inf", "1e309", "-1e309"])
def test_seek_rejects_nonfinite_input_and_keeps_the_prompt(video, value):
    video.command("seek")
    video.setDraft(value)
    prompt = video.menus[-1]

    video.submit(value)

    assert video.menus == [prompt] and prompt["draft"] == value
    assert render(tr(Msg.ENTER_A_FINITE_NUMBER)) in render(video.error)
    assert video.media.player.position() == 0


@pytest.mark.parametrize("seconds", [1e308, -1e308])
def test_seek_clamps_finite_values_before_integer_conversion(seconds):
    media = MediaEngine()
    try:
        media.seek(seconds)
        assert media.player.position() == 0
    finally:
        media.close()


def wait_for(condition, timeout=5):
    loop = QEventLoop()
    poll = QTimer()
    poll.setInterval(10)
    poll.timeout.connect(lambda: loop.quit() if condition() else None)
    deadline = QTimer()
    deadline.setSingleShot(True)
    deadline.timeout.connect(loop.quit)
    poll.start()
    deadline.start(int(timeout * 1000))
    try:
        if not condition():
            loop.exec()
        assert condition()
    finally:
        poll.stop()
        deadline.stop()


@pytest.mark.parametrize("app_class,extension", [(VideoController, ".mp4"), (MusicController, ".wav")])
def test_opening_healthy_media_clears_previous_playback_messages(tmp_path, app_class, extension):
    source = tmp_path / "source"
    source.mkdir()
    path = source / ("original" + extension)
    if extension == ".mp4":
        if not shutil.which("ffmpeg"):
            pytest.skip("ffmpeg is required for the original video fixture")
        subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
                        "-f", "lavfi", "-i", "color=c=blue:size=160x90:rate=10",
                        "-f", "lavfi", "-i", "anullsrc=r=16000:cl=mono", "-t", "2",
                        "-c:v", "libx264", "-preset", "ultrafast", "-c:a", "aac", str(path)],
                       check=True, capture_output=True, timeout=20)
    else:
        with wave.open(str(path), "wb") as stream:
            stream.setparams((1, 2, 16000, 0, "NONE", "not compressed"))
            stream.writeframes(b"\0\0" * 16000)
    controller = app_class(tmp_path / "state", tmp_path / "settings.json")
    controller.isolated = True
    try:
        folder = Source.create(source)
        controller.library.sources = [folder]
        controller.library.items = scan(folder, controller.app)
        controller.playback_failed("Previous file was damaged")
        controller.notice = tr(Msg.PLAYBACK_FINISHED)

        controller.open_item(controller.library.items[0]["id"])
        wait_for(lambda: controller.media.player.position() > 50)

        assert not controller.media.player.errorString()
        assert not controller.snapshot()["error"]
        assert not controller.snapshot()["notice"]
    finally:
        controller.close()
