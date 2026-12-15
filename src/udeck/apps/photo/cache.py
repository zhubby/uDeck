"""[INPUT]: 使用解码帧、文件版本和缩略图尺寸。
[OUTPUT]: 提供有界内存缓存和原子写入的缩略图缓存。
[POS]: 内存缓存供 Qt 取图，磁盘缓存仅由图库后台任务访问。
[PROTOCOL]: Update this header on change, then check AGENTS.md
"""

import hashlib
import os
import tempfile
from collections import OrderedDict
from pathlib import Path
from threading import RLock

from PySide6.QtGui import QImage, QImageReader


class FrameCache:
    def __init__(self, limit):
        self.limit = limit
        self.bytes_used = 0
        self.lock = RLock()
        self.entries = OrderedDict()

    def remove(self, key):
        with self.lock:
            if key in self.entries:
                self.bytes_used -= self.entries.pop(key)[0].sizeInBytes()

    def get(self, key, *, promote=False):
        with self.lock:
            if key not in self.entries:
                return QImage()
            self.entries.move_to_end(key)
            if promote:
                self.entries[key] = (self.entries[key][0], False)
            return QImage(self.entries[key][0])

    def clear(self):
        with self.lock:
            self.entries.clear()
            self.bytes_used = 0

    def put(self, key, image, *, prefetch):
        with self.lock:
            size = image.sizeInBytes()
            if size > self.limit:
                return False
            self.remove(key)
            while self.bytes_used + size > self.limit:
                victim = next((k for k, (_, low) in self.entries.items() if low), None)
                if victim is None:
                    if prefetch:
                        return False
                    victim = next(iter(self.entries))
                self.remove(victim)
            self.entries[key] = (image, prefetch)
            self.bytes_used += size
            return True


class ThumbnailCache:
    def __init__(self, root, limit):
        self.root, self.limit = root, limit
        self.sizes = None

    def path(self, item, transform, target):
        key = (item["id"], item["version"], transform, target.width(), target.height())
        return self.root / (hashlib.sha256(repr(key).encode()).hexdigest() + ".png")

    def _trim(self):
        while self.total > self.limit and self.sizes:
            path, size = next(iter(self.sizes.items()))
            path.unlink(missing_ok=True)
            self.sizes.pop(path)
            self.total -= size

    def load(self, path, target, budget):
        try:
            if self.sizes is None:
                files = [(p.stat().st_mtime_ns, p, p.stat().st_size) for p in self.root.glob("*.png")
                         if len(p.stem) == 64 and not p.is_symlink() and p.is_file()]
                self.sizes = OrderedDict((p, size) for _, p, size in sorted(files))
                self.total = sum(self.sizes.values())
                self._trim()
            if path in self.sizes and not path.is_symlink():
                reader = QImageReader(str(path), b"png")
                reader.setAutoDetectImageFormat(False)
                if reader.size() == target and target.width() * target.height() * 8 <= budget:
                    image = reader.read()
                    if not image.isNull() and image.sizeInBytes() <= budget:
                        self.sizes.move_to_end(path)
                        os.utime(path, follow_symlinks=False)
                        return image
        except OSError:
            pass
        return QImage()

    def store(self, path, image, cancelled):
        if self.sizes is None:
            return
        try:
            self.root.mkdir(mode=0o700, parents=True, exist_ok=True)
            with tempfile.NamedTemporaryFile(dir=self.root, delete=False) as tmp:
                stage = Path(tmp.name)
            try:
                if not image.save(str(stage), "PNG") or cancelled():
                    return
                size = stage.stat().st_size
                if size > self.limit:
                    return
                stage.replace(path)
                self.total += size - self.sizes.pop(path, 0)
                self.sizes[path] = size
                self._trim()
            finally:
                stage.unlink(missing_ok=True)
        except OSError:
            return
