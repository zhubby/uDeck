"""
[INPUT]: 依赖 Qt 线程池、文件系统、ffprobe 和媒体封面提取器。
[OUTPUT]: 提供共享格式表、内容源身份、后台索引与封面更新。
[POS]: 内置应用的库扫描层；Files 共用格式表选择应用。
[PROTOCOL]: Update this header on change, then check AGENTS.md
"""

import hashlib
import json
import math
import os
import shutil
import subprocess
import threading
from dataclasses import asdict, dataclass
from pathlib import Path

from PySide6.QtCore import QObject, QRunnable, QThreadPool, Signal

from udeck.i18n import Msg, error_text, tr

from .media_cover import generate_media_cover, media_cover_dir

EXTENSIONS = {
    "photo": {".jpg", ".jpeg", ".png", ".webp", ".bmp"},
    "music": {".mp3", ".flac", ".ogg", ".opus", ".m4a", ".aac", ".wav", ".aiff"},
    "video": {".mp4", ".mkv", ".webm", ".mov", ".avi", ".m4v", ".ts"},
    "reader": {".txt", ".pdf", ".epub", ".mobi"},
    "emulator": {".gb", ".gbc", ".gba", ".sfc", ".smc", ".nes", ".cue", ".chd", ".pbp"},
}
DEFAULT_FOLDERS = {"music": "Music", "video": "Video", "reader": "Books", "photo": "Pictures"}
PLATFORMS = {".gb": "GB", ".gbc": "GB", ".gba": "GBA", ".sfc": "SNES",
             ".smc": "SNES", ".nes": "NES", ".cue": "PS1", ".chd": "PS1", ".pbp": "PS1"}


def _duration(value):
    try:
        duration = float(value or 0)
    except (TypeError, ValueError):
        return 0.0
    return duration if math.isfinite(duration) and duration >= 0 else 0.0


def _tag_text(value):
    return value.strip() if isinstance(value, str) else ""


@dataclass
class Source:
    id: str
    path: str
    device: int
    inode: int

    @classmethod
    def create(cls, path, identifier=None):
        path = Path(path).expanduser().resolve(strict=True)
        if not path.is_dir():
            raise ValueError(tr(Msg.CHOOSE_A_FOLDER))
        stat = path.stat()
        # The saved identity survives remounts; dev/inode are revalidated on reconnect.
        identifier = identifier or hashlib.sha256(
            f"{path}:{stat.st_dev}:{stat.st_ino}".encode()).hexdigest()[:24]
        return cls(identifier, str(path), stat.st_dev, stat.st_ino)

    def available(self):
        try:
            stat = Path(self.path).stat()
            return (stat.st_dev, stat.st_ino) == (self.device, self.inode)
        except OSError:
            return False

    def to_dict(self):
        return asdict(self)


def fingerprint(path, cancelled=lambda: False):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            if cancelled():
                raise OSError(tr(Msg.SCAN_CANCELLED))
            digest.update(chunk)
    return digest.hexdigest()


def probe(path, *, attached_pictures=False):
    if not shutil.which("ffprobe"):
        return {}
    stream_options = ["-show_entries", "stream_disposition=attached_pic"] if attached_pictures else []
    try:
        result = subprocess.run(["ffprobe", "-v", "error", "-show_format", "-show_chapters",
                                 *stream_options, "-of", "json", str(path)], capture_output=True, timeout=8)
        if result.returncode != 0:
            return {}
        value = json.loads(result.stdout)
        return value if isinstance(value, dict) else {}
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return {}


def scan(source, app, cancelled=lambda: False, metadata=False, cache=None, *, covers=None):
    items = []
    cache = cache or {}
    root = Path(source.path)
    if not source.available():
        raise OSError(tr(Msg.SOURCE_DISCONNECTED))
    extensions = EXTENSIONS[app]

    def visit(directory, relative_directory="", parent_name=None):
        """Yield regular supported files while retaining os.walk ordering.

        ``DirEntry`` keeps the directory lookup and file type information
        together. The old Path-based walk repeated a stat for every item and
        up to four more stats while looking for an adjacent cover image.
        Files are yielded before child directories, matching os.walk's
        ordering and preserving the 20,000-item cutoff behavior.
        """
        directory = os.fspath(directory)
        if parent_name is None:
            parent_name = Path(directory).name
        try:
            with os.scandir(directory) as iterator:
                entries = sorted(iterator, key=lambda entry: entry.name)
        except OSError:
            return

        names = {entry.name: entry for entry in entries}
        files, folders = [], []
        for entry in entries:
            try:
                if entry.is_symlink():
                    continue
                if entry.is_file(follow_symlinks=False):
                    files.append(entry)
                elif not entry.name.startswith(".") and entry.is_dir(follow_symlinks=False):
                    folders.append(entry)
            except OSError:
                continue

        for entry in files:
            if cancelled():
                raise InterruptedError
            name_path = Path(entry.name)
            suffix = name_path.suffix.lower()
            if suffix not in extensions:
                continue
            path_string = os.path.join(directory, entry.name)
            relative = os.path.join(relative_directory, entry.name) if relative_directory else entry.name
            try:
                file_stat = entry.stat(follow_symlinks=False)
                cached = cache.get(path_string, {})
                # A hand-edited or partially written index must behave like a
                # cache miss.  Scan workers run outside Qt's exception boundary,
                # so malformed cache values must never escape as AttributeError
                # or KeyError and leave the library permanently pending.
                if not isinstance(cached, dict):
                    cached = {}
                stamp = [file_stat.st_size, file_stat.st_mtime_ns]
                digest = cached.get("fingerprint") if cached.get("stamp") == stamp else None
                if not isinstance(digest, str) or not digest:
                    digest = fingerprint(Path(path_string), cancelled)
                identifier = hashlib.sha256(f"{source.id}/{relative}/{digest}".encode()).hexdigest()
                info = cached.get("metadata", {}) if cached.get("stamp") == stamp else {}
                if not isinstance(info, dict):
                    info = {}
                if metadata and app in ("music", "video") and (not info or (app == "music" and "streams" not in info)):
                    info = probe(path_string, attached_pictures=app == "music") or info
                if not isinstance(info, dict):
                    info = {}
                format_info = info.get("format", {})
                if not isinstance(format_info, dict):
                    format_info = {}
                raw_tags = format_info.get("tags", {})
                tags = ({str(k).lower(): v for k, v in raw_tags.items()}
                        if isinstance(raw_tags, dict) else {})
                cover_names = (name_path.with_suffix(".jpg").name, name_path.with_suffix(".png").name,
                               "cover.jpg", "folder.jpg")
                cover_entry = next((names.get(name) for name in cover_names
                                    if (names.get(name) is not None
                                        and not names[name].is_symlink()
                                        and names[name].is_file(follow_symlinks=False))), None)
                cover_path = os.path.join(directory, cover_entry.name) if cover_entry is not None else None
                if cover_path is None and covers is not None:
                    cached_cover = covers / (digest + ".jpg")
                    if cached_cover.is_file():
                        cover_path = os.fspath(cached_cover)
                title = _tag_text(tags.get("title")) or name_path.stem
                artist = _tag_text(tags.get("artist"))
                album = _tag_text(tags.get("album")) or parent_name
                items.append({"id": identifier, "sourceId": source.id, "path": path_string,
                              "relative": relative, "fingerprint": digest,
                              "stamp": [file_stat.st_size, file_stat.st_mtime_ns], "metadata": info,
                              "title": title, "artist": artist, "album": album,
                              "folder": directory, "format": suffix[1:].upper(),
                              "platform": PLATFORMS.get(suffix, ""),
                              "cover": Path(cover_path).as_uri() if cover_path else "",
                              "duration": _duration(format_info.get("duration", 0))})
            except (OSError, ValueError):
                continue
            if len(items) >= 20000:
                return True

        for entry in folders:
            if cancelled():
                raise InterruptedError
            if len(items) >= 20000:
                return True
            child = os.path.join(directory, entry.name)
            child_relative = os.path.join(relative_directory, entry.name) if relative_directory else entry.name
            if visit(child, child_relative, entry.name):
                return True
        return False

    try:
        visit(root)
    except InterruptedError:
        return []
    if not source.available():
        raise OSError(tr(Msg.SOURCE_DISCONNECTED))
    return sorted(items, key=lambda x: (x["album"].casefold(), x["relative"].casefold()))


class ScanSignals(QObject):
    done = Signal(int, str, list, object)
    covers = Signal(int, str, object)


class ScanTask(QRunnable):
    def __init__(self, generation, source, app, cancel, cache):
        super().__init__()
        self.generation, self.source, self.app = generation, source, app
        self.cancel, self.cache = cancel, cache
        self.cover_dir = media_cover_dir(app) if app in ("music", "video") else None
        self.signals = ScanSignals()

    def run(self):
        try:
            items, error = scan(self.source, self.app, self.cancel.is_set, True, self.cache, covers=self.cover_dir), ""
        except (OSError, ValueError) as exception:
            items, error = [], error_text(exception)
        self.signals.done.emit(self.generation, self.source.id, items, error)
        if self.cover_dir is not None and items and (ffmpeg := shutil.which("ffmpeg")):
            self.extract_covers(ffmpeg, items)

    def extract_covers(self, ffmpeg, items):
        batch = {}
        video = self.app == "video"
        for item in items:
            if self.cancel.is_set() or not self.source.available():
                return
            if item["cover"]:
                continue
            if not video and not any(stream.get("disposition", {}).get("attached_pic") == 1
                                     for stream in item["metadata"].get("streams", ())):
                continue
            target = self.cover_dir / (item["fingerprint"] + ".jpg")
            cover = generate_media_cover(ffmpeg, item, target, self.cancel.is_set, video=video)
            if cover is not None:
                batch[item["id"]] = cover.as_uri()
                if len(batch) == 8:
                    self.signals.covers.emit(self.generation, self.source.id, batch)
                    batch = {}
        if batch:
            self.signals.covers.emit(self.generation, self.source.id, batch)


class Library(QObject):
    changed = Signal()
    lost = Signal(str)
    create_source = staticmethod(Source.create)

    def __init__(self, app, state, parent=None):
        super().__init__(parent)
        self.app, self.state = app, state
        self.sources = []
        for value in state.data["sources"]:
            try:
                self.sources.append(Source(**value))
            except (TypeError, ValueError):
                continue
        self.items = state.data.get("index", [])
        if not isinstance(self.items, list):
            self.items = []
        self.generation, self.pending = 0, set()
        self.errors = {}
        self.cancel = threading.Event()
        self.tasks = []
        self.unavailable = set()

    def add(self, path):
        existing = next((s for s in self.sources if s.path == str(Path(path).expanduser().resolve())), None)
        source = self.create_source(path, existing.id if existing else None)
        if existing:
            self.sources.remove(existing)
        self.sources.append(source)
        self.state.data["sources"] = [s.to_dict() for s in self.sources]
        self.state.save()
        self.refresh()

    def refresh(self):
        self.cancel.set()
        self.cancel = threading.Event()
        self.generation += 1
        self.pending.clear()
        self.errors.pop("default-source", None)
        if not self.sources and self.app in DEFAULT_FOLDERS:
            try:
                source = self.create_source(Path.home() / DEFAULT_FOLDERS[self.app])
            except FileNotFoundError:
                pass
            except (OSError, ValueError) as error:
                self.errors["default-source"] = error_text(error)
            else:
                self.sources.append(source)
                self.state.data["sources"] = [source.to_dict()]
        self.check_sources()
        cache = {item["path"]: item for item in self.items}
        for source in self.sources:
            if not source.available():
                continue
            self.pending.add(source.id)
            task = self.make_task(source, cache)
            task.signals.done.connect(self._done)
            task.signals.covers.connect(self._covers)
            self.tasks.append(task)
            QThreadPool.globalInstance().start(task)
        self.changed.emit()

    def make_task(self, source, cache):
        return ScanTask(self.generation, source, self.app, self.cancel, cache)

    def _done(self, generation, source_id, items, error):
        self.tasks = [t for t in self.tasks if not (t.generation == generation and t.source.id == source_id)]
        if generation != self.generation or source_id in self.unavailable:
            return
        self.pending.discard(source_id)
        self.errors[source_id] = error
        if not error:
            self.items = [i for i in self.items if i["sourceId"] != source_id] + items
        self.state.set_index(self.items)
        try:
            self.state.save()
        except OSError as exception:
            self.errors[source_id] = error_text(exception)
        self.changed.emit()

    def _covers(self, generation, source_id, covers):
        if generation != self.generation or self.cancel.is_set() or source_id in self.unavailable:
            return
        self.items = [
            {**item, "cover": covers[item["id"]]} if item["id"] in covers else item
            for item in self.items
        ]
        self.changed.emit()

    def check_sources(self):
        for source in self.sources:
            if not source.available() and source.id not in self.unavailable:
                self.unavailable.add(source.id)
                self.pending.discard(source.id)
                self.lost.emit(source.id)
            elif source.available() and source.id in self.unavailable:
                self.unavailable.remove(source.id)
                self.changed.emit()

    def require(self, identifier):
        item = next((i for i in self.items if i["id"] == identifier), None)
        source = next((s for s in self.sources if item and s.id == item["sourceId"]), None)
        if not item or not source or not source.available() or not Path(item["path"]).is_file():
            raise OSError(tr(Msg.SOURCE_DISCONNECTED_RECONNECT_THE_FOLDER_IN_SOURCES))
        stat = Path(item["path"]).stat()
        if [stat.st_size, stat.st_mtime_ns] != item["stamp"] or Path(item["path"]).is_symlink():
            raise OSError(tr(Msg.THE_FILE_HAS_CHANGED_REFRESH_THE_LIBRARY_BEFORE_OPENING_IT))
        return item

    def close(self):
        self.cancel.set()
        self.generation += 1
