"""[INPUT]: 依赖共享来源、后台扫描任务和照片版本校验。
[OUTPUT]: 逐批提供新增或变更的照片，完成后按来源发布索引。
[POS]: 仅持久图库使用，Files 临时目录不写入此处。
[PROTOCOL]: Update this header on change, then check AGENTS.md
"""

import hashlib
import os
import stat
from pathlib import Path

from PySide6.QtCore import QTimer, Signal

from udeck.apps.common.library import EXTENSIONS, Library, ScanSignals, ScanTask
from udeck.files import natural_key
from udeck.i18n import Msg, error_text, tr

from .files import directory_fd, open_verified, ordered, photo_item_from_stat, photo_source

LIMIT = 20_000


def candidates(source, cancelled, *, recursive=True):
    def visit(folder):
        with directory_fd(folder) as fd, os.scandir(fd) as entries:
            names = []
            for entry in entries:
                if cancelled():
                    raise InterruptedError
                if entry.is_dir(follow_symlinks=False):
                    if recursive and not entry.name.startswith("."):
                        names.append((entry.name + "/", None))
                elif Path(entry.name).suffix.lower() in EXTENSIONS["photo"]:
                    try:
                        st = entry.stat(follow_symlinks=False)
                    except OSError:
                        continue
                    if stat.S_ISREG(st.st_mode):
                        names.append((entry.name, st))
        for name, st in sorted(names, key=lambda value: (natural_key(value[0]), value[0])):
            if cancelled():
                raise InterruptedError
            if name.endswith("/"):
                yield from visit(folder / name)
            else:
                yield photo_item_from_stat(source, folder / name, st)

    yield from visit(Path(source.path))


def photo_digest(item, cancelled, root_fd=None):
    digest = hashlib.sha256()
    with open_verified(item, root_fd=root_fd) as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            if cancelled():
                raise InterruptedError
            digest.update(chunk)
    return digest.hexdigest()


def scan_photos(source, cancelled, cache, emit_batch, first_batch):
    rows, batch = [], []
    truncated = False
    for item in candidates(source, cancelled):
        if len(rows) == LIMIT:
            truncated = True
            break
        rows.append(item)
        saved = cache.get(item["path"])
        if not saved or saved["id"] != item["id"] or saved["version"] != item["version"]:
            batch.append(dict(item))
        if batch and (len(rows) == first_batch or len(batch) == 128):
            emit_batch(batch)
            batch = []
    if batch:
        emit_batch(batch)
    with directory_fd(Path(source.path)) as root_fd:
        root_stat = os.fstat(root_fd)
        if (root_stat.st_dev, root_stat.st_ino) != (source.device, source.inode):
            raise OSError(tr(Msg.SOURCE_DISCONNECTED))
        for item in rows:
            if cancelled():
                raise InterruptedError
            cached = cache.get(item["path"], {})
            same = cached.get("version") == item["version"]
            item["fingerprint"] = (same and cached.get("fingerprint")) or photo_digest(item, cancelled, root_fd)
    if not source.available():
        raise OSError(tr(Msg.SOURCE_DISCONNECTED))
    rows = ordered(rows)
    if truncated:
        rows[-1]["sourceTruncated"] = True
    return rows, truncated


class PhotoSignals(ScanSignals):
    batch = Signal(int, str, object)


class PhotoScanTask(ScanTask):
    def __init__(self, generation, source, cancel, cache, first_batch):
        super().__init__(generation, source, "photo", cancel, cache)
        self.signals = PhotoSignals()
        self.first_batch = first_batch

    def run(self):
        def publish(batch):
            self.signals.batch.emit(self.generation, self.source.id, batch)

        try:
            rows, _ = scan_photos(self.source, self.cancel.is_set, self.cache, publish, self.first_batch)
            error = ""
        except (OSError, ValueError, RecursionError) as exc:
            rows, error = [], error_text(exc) or tr(Msg.SCAN_CANCELLED)
        self.signals.done.emit(self.generation, self.source.id, rows, error)


class PhotoLibrary(Library):
    create_source = staticmethod(photo_source)

    def __init__(self, state, parent=None):
        super().__init__("photo", state, parent)
        self.first_batch = 15
        self.batches = {}
        self._batch_dirty = False
        self._batch_timer = QTimer(self)
        self._batch_timer.setSingleShot(True)
        self._batch_timer.setInterval(75)
        self._batch_timer.timeout.connect(self._flush_batches)
        self.lost.connect(self._discard)

    @property
    def truncated(self):
        return {r["sourceId"] for r in self.items if r.get("sourceTruncated")}

    def make_task(self, source, cache):
        task = PhotoScanTask(self.generation, source, self.cancel, cache, self.first_batch)
        task.signals.batch.connect(self._batch)
        return task

    def refresh(self):
        self._batch_timer.stop()
        self._batch_dirty = False
        self.batches.clear()
        super().refresh()

    def cancel_scan(self):
        self._batch_timer.stop()
        self._batch_dirty = False
        self.cancel.set()
        self.generation += 1
        self.pending.clear()
        self.batches.clear()
        self.changed.emit()

    def _discard(self, source_id):
        self.batches.pop(source_id, None)
        if not self.batches:
            self._batch_timer.stop()
            self._batch_dirty = False

    def _flush_batches(self):
        if self._batch_dirty:
            self._batch_dirty = False
            self.changed.emit()

    def _active(self, generation, source_id):
        if generation != self.generation or self.cancel.is_set() or source_id not in self.pending:
            return False
        self.check_sources()
        return source_id in self.pending and any(
            t.generation == generation and t.source.id == source_id and t.source in self.sources for t in self.tasks)

    def _batch(self, generation, source_id, batch):
        if self._active(generation, source_id):
            self.batches.setdefault(source_id, []).extend(batch)
            if not self._batch_timer.isActive() and not self._batch_dirty:
                self.changed.emit()
                self._batch_timer.start()
            else:
                self._batch_dirty = True

    def _done(self, generation, source_id, items, error):
        if not self._active(generation, source_id):
            self.tasks = [t for t in self.tasks if (t.generation, t.source.id) != (generation, source_id)]
            return
        self._batch_timer.stop()
        self._batch_dirty = False
        self._discard(source_id)
        super()._done(generation, source_id, items, error)

    def visible_rows(self, source_id=""):
        groups = {}
        for row in self.items:
            groups.setdefault(row["sourceId"], []).append(row)
        paths = {}
        for source in self.sources:
            if source.id in self.unavailable or (source_id and source.id != source_id):
                continue
            saved = groups.get(source.id, [])
            batch = self.batches.get(source.id, [])
            if saved and batch:
                merged = {r["path"]: r for r in saved}
                merged.update((r["path"], r) for r in batch)
                rows = ordered(merged.values())[:LIMIT]
            else:
                rows = batch or saved
            for row in rows:
                paths.setdefault(row["path"], row)
        return list(paths.values())

    def close(self):
        self._batch_timer.stop()
        self._batch_dirty = False
        super().close()
