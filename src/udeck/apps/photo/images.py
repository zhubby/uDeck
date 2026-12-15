"""[INPUT]: 读取视口、照片版本、解码器和双层缓存。
[OUTPUT]: 按优先级提交任务，发布图像地址并通知缩略图失效。
[POS]: 后台线程只读文件，主线程独占需求列表与发布状态。
[PROTOCOL]: Update this header on change, then check AGENTS.md
"""

import os
import threading
from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import QObject, QRunnable, QSize, QThreadPool, Signal
from PySide6.QtQuick import QQuickImageProvider

from .cache import FrameCache, ThumbnailCache
from .decode import decode
from .files import verify

PIXELS = 64 << 20


@dataclass(frozen=True)
class Request:
    row: dict
    box: QSize
    crop: bool
    temporary: bool
    prefetch: bool

    @property
    def key(self):
        return (self.row["id"], tuple(self.row["version"]), self.box.width(),
                self.box.height(), self.crop, self.temporary)


class DecodeJob(QRunnable):
    def __init__(self, request, cache, done):
        super().__init__()
        self.request, self.cache, self.done = request, cache, done
        self.cancel = threading.Event()

    def run(self):
        req = self.request
        try:
            frame = decode(req.row, req.box, crop=req.crop, budget=PIXELS,
                           cache=self.cache, cancelled=self.cancel.is_set)
            self.done.emit(self, frame, "")
        except (OSError, ValueError, OverflowError, MemoryError, RuntimeError) as exc:
            reason = str(exc)
            if reason not in ("format", "decoder", "too_large", "corrupt"):
                reason = "changed"
            self.done.emit(self, None, reason)


class PhotoImages(QObject):
    ready = Signal(str, str, object, str)
    expired = Signal(str, str)
    finished = Signal(object, object, str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.pool = QThreadPool(self)
        self.pool.setMaxThreadCount(1)
        root = Path(os.getenv("XDG_CACHE_HOME") or Path.home() / ".cache")
        self.cache = ThumbnailCache(root / "udeck/photo", 128 << 20)
        self.frames = FrameCache(PIXELS)
        self.published = {}
        self.requests = {}
        self.queue = []
        self.job = None
        self.serial = 0
        self.active = True
        self.finished.connect(self._finished)

    def grid(self, rows, first, last, columns, box):
        first, last = max(first, 0), min(last, len(rows) - 1)
        visible = range(first, last + 1)
        near = range(max(0, first - columns), min(len(rows), last + 1 + columns))
        self._replace([Request(rows[i], box, True, False, False) for i in visible] +
                      [Request(rows[i], box, True, False, True) for i in near if i not in visible])

    def viewer(self, rows, index, box, zoom, *, temporary=False):
        target = QSize(round(box.width() * zoom), round(box.height() * zoom))
        requests = [Request(rows[index], target, False, temporary, False)]
        requests.extend(Request(rows[i], box, False, temporary, True)
                        for i in (index - 1, index + 1) if 0 <= i < len(rows))
        self._replace(requests)

    def _replace(self, requests):
        self.requests = {r.key: r for r in requests if self.active or not r.prefetch}
        if self.job and self.job.request.key not in self.requests:
            self.job.cancel.set()
        self.queue = []
        for key, req in self.requests.items():
            entry = self.published.get(key)
            if entry and not self.frames.get(entry[0], promote=not req.prefetch).isNull():
                if not req.prefetch:
                    self._publish(req, *entry[:2])
            elif not self.job or self.job.cancel.is_set() or self.job.request.key != key:
                self.queue.append(req)
        self._start()

    def _start(self):
        if self.job is None and self.queue:
            req = self.queue.pop(0)
            cache = self.cache if req.crop and not req.temporary else None
            self.job = DecodeJob(req, cache, self.finished)
            self.pool.start(self.job)

    def _publish(self, req, token, size):
        try:
            verify(req.row)
        except (ValueError, OSError):
            self.frames.remove(token)
            self.published.pop(req.key, None)
            self.ready.emit(req.row["id"], "", QSize(), "changed")
            return
        self.ready.emit(req.row["id"], "image://photo/" + token, size, "")

    def _finished(self, job, frame, error):
        if job is not self.job:
            return
        self.job = None
        req = self.requests.get(job.request.key)
        if req and not job.cancel.is_set():
            if frame:
                self.serial += 1
                token = str(self.serial)
                stored = self.frames.put(token, frame.image, prefetch=req.prefetch)
                for key, (old_token, _, _) in list(self.published.items()):
                    if old_token not in self.frames.entries:
                        del self.published[key]
                        if key[4]:
                            self.expired.emit(key[0], "image://photo/" + old_token)
                if stored:
                    self.published[req.key] = token, frame.oriented, req.row["sourceId"]
                    if not req.prefetch:
                        self._publish(req, token, frame.oriented)
                elif not req.prefetch:
                    self.ready.emit(req.row["id"], "", QSize(), "too_large")
            elif not req.prefetch:
                self.ready.emit(req.row["id"], "", QSize(), error)
        self._start()

    def foreground(self, active):
        self.active = active
        if not active:
            self._replace([r for r in self.requests.values() if not r.prefetch])

    def discard(self, source_id):
        self._replace([r for r in self.requests.values() if r.row["sourceId"] != source_id])
        for key, (token, _, owner) in list(self.published.items()):
            if owner == source_id:
                self.frames.remove(token)
                del self.published[key]

    def clear(self):
        self._replace([])

    def clear_temporary(self):
        self.clear()
        for key, (token, _, _) in list(self.published.items()):
            if key[-1]:
                self.frames.remove(token)
                del self.published[key]

    def close(self):
        self.clear()
        self.pool.waitForDone()
        self.job = None
        self.published.clear()
        self.frames.clear()


class PhotoProvider(QQuickImageProvider):
    def __init__(self, images):
        super().__init__(QQuickImageProvider.ImageType.Image)
        self.images = images

    def requestImage(self, identifier, size, requested_size):
        image = self.images.frames.get(identifier)
        size.setWidth(image.width())
        size.setHeight(image.height())
        return image
