"""[INPUT]: 依赖来源身份、共享格式表和本地文件描述符。
[OUTPUT]: 提供稳定照片标识、版本校验、自然排序和只读流。
[POS]: 图库和临时浏览共用的文件访问边界。
[PROTOCOL]: Update this header on change, then check AGENTS.md
"""

import hashlib
import os
import stat
from contextlib import contextmanager
from pathlib import Path

from udeck.apps.common.library import EXTENSIONS, Source
from udeck.files import natural_key
from udeck.i18n import Msg, tr


def ordered(rows):
    return sorted(rows, key=lambda row: (natural_key(row["relative"]), row["relative"]))


def file_version(st):
    return [st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns, st.st_ctime_ns]


@contextmanager
def directory_fd(path):
    if not path.is_absolute() or ".." in path.parts:
        raise ValueError(tr(Msg.CHOOSE_A_LOCAL_FILE))
    flags = os.O_DIRECTORY | os.O_RDONLY | os.O_NOFOLLOW
    fd = os.open("/", flags)
    try:
        for part in path.parts[1:]:
            child = os.open(part, flags, dir_fd=fd)
            os.close(fd)
            fd = child
        yield fd
    finally:
        os.close(fd)


def photo_source(path, identifier=None):
    root = Path(path).expanduser()
    with directory_fd(root) as fd:
        st = os.fstat(fd)
        source = Source.create(root, identifier)
        if (source.path, source.device, source.inode) != (str(root), st.st_dev, st.st_ino):
            raise ValueError(tr(Msg.SOURCE_DISCONNECTED))
        return source


def photo_item(source, path):
    root = Path(source.path)
    relative = str(path.relative_to(root))
    if path.suffix.lower() not in EXTENSIONS["photo"] or ".." in path.parts:
        raise ValueError(tr(Msg.UNSUPPORTED_FILE_FORMAT_NAME, name=path.name))
    with directory_fd(path.parent) as fd:
        st = os.stat(path.name, dir_fd=fd, follow_symlinks=False)
    if not stat.S_ISREG(st.st_mode) or not source.available():
        raise ValueError(tr(Msg.FILE_CHANGED_REFRESH_BEFORE_PREVIEWING))
    return {"id": hashlib.sha256(os.fsencode(source.id + "/" + relative)).hexdigest(),
            "sourceId": source.id, "root": source.path, "device": source.device, "inode": source.inode,
            "path": str(path), "relative": relative, "title": path.stem, "format": path.suffix[1:].upper(),
            "stamp": [st.st_size, st.st_mtime_ns], "version": file_version(st), "fingerprint": ""}


def verify(item):
    source = Source(item["sourceId"], item["root"], item["device"], item["inode"])
    current = photo_item(source, Path(item["path"]))
    if any(current[k] != item[k] for k in ("version", "relative", "id", "format")):
        raise ValueError(tr(Msg.FILE_CHANGED_REFRESH_BEFORE_PREVIEWING))


@contextmanager
def open_verified(item):
    verify(item)
    path = Path(item["path"])
    with directory_fd(path.parent) as parent:
        fd = os.open(path.name, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW, dir_fd=parent)
        with os.fdopen(fd, "rb") as stream:
            st = os.fstat(fd)
            if not stat.S_ISREG(st.st_mode) or file_version(st) != item["version"]:
                raise ValueError(tr(Msg.FILE_CHANGED_REFRESH_BEFORE_PREVIEWING))
            yield stream
            if file_version(os.fstat(fd)) != item["version"]:
                raise ValueError(tr(Msg.FILE_CHANGED_REFRESH_BEFORE_PREVIEWING))
            verify(item)
