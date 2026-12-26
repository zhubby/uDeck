"""
[INPUT]: 依赖文件系统、文件类型图标与 GIO 回收站服务。
[OUTPUT]: 提供文件查询、名称校验、复制、移动与回收操作。
[POS]: 文件系统操作边界；内置打开策略由文件控制器决策。
[PROTOCOL]: Update this header on change, then check AGENTS.md
"""

import ctypes
import errno
import mimetypes
import os
import re
import shutil
import stat
import subprocess
import sys
import threading
import uuid
from datetime import datetime
from functools import lru_cache
from pathlib import Path

from .file_icons import file_icon
from .i18n import Msg, tr


class InvalidName(ValueError):
    pass


class CollisionError(FileExistsError):
    pass


_NATURAL_SPLIT = re.compile(r"(\d+)")


@lru_cache(maxsize=131072)
def _natural_sort_key(name):
    return tuple(int(part) if part.isdigit() else part.casefold()
                 for part in _NATURAL_SPLIT.split(name))


def rename_noreplace(source, target):
    library = ctypes.CDLL(None, use_errno=True)
    arguments = (os.fsencode(source), os.fsencode(target))
    if sys.platform == "linux" and hasattr(library, "renameat2"):
        function = library.renameat2
        function.argtypes = [ctypes.c_int, ctypes.c_char_p, ctypes.c_int, ctypes.c_char_p, ctypes.c_uint]
        result = function(-100, arguments[0], -100, arguments[1], 1)
    elif sys.platform == "darwin" and hasattr(library, "renamex_np"):
        function = library.renamex_np
        function.argtypes = [ctypes.c_char_p, ctypes.c_char_p, ctypes.c_uint]
        result = function(*arguments, 4)
    else:
        raise OSError(errno.ENOTSUP, tr(Msg.THIS_FILESYSTEM_DOES_NOT_SUPPORT_SAFE_RENAME_WITHOUT_OVERWRITING))
    if result:
        error = ctypes.get_errno()
        if error in (errno.EEXIST, errno.ENOTEMPTY):
            raise CollisionError(tr(Msg.AN_ITEM_WITH_THIS_NAME_EXISTS_NO_FILES_WERE_OVERWRITTEN))
        raise OSError(error, os.strerror(error), str(target))


def validate_name(name):
    if not name.strip() or name in (".", "..") or "/" in name or "\x00" in name:
        raise InvalidName(tr(Msg.THE_NAME_CANNOT_BE_EMPTY_OR_CONTAIN_PATH_SEPARATORS))
    return name


def natural_key(name):
    return list(_natural_sort_key(name))


def query_entries(entries, query="", sort="name", descending=False, kind="all"):
    query = query.casefold().strip()
    directories, regular = [], []
    for entry in entries:
        if query and query not in entry["name"].casefold():
            continue
        if kind != "all" and not entry.get("directory") and entry.get("kind") != kind:
            continue
        (directories if entry.get("directory") else regular).append(entry)
    def key(entry):
        name = _natural_sort_key(entry["name"])
        return (entry.get(sort, 0), name) if sort in ("size", "modified") else name
    directories.sort(key=key, reverse=descending)
    regular.sort(key=key, reverse=descending)
    return directories + regular


def available_name(directory, name):
    directory, name = Path(directory), validate_name(name)
    if not os.path.lexists(directory / name):
        return name
    suffix = Path(name).suffix
    stem = name[:-len(suffix)] if suffix else name
    number = 2
    while os.path.lexists(directory / f"{stem} ({number}){suffix}"):
        number += 1
    return f"{stem} ({number}){suffix}"


@lru_cache(maxsize=8192)
def file_kind(name, directory=False):
    mime = mimetypes.guess_type(name)[0] or "application/octet-stream"
    if Path(name).suffix.lower() == ".mobi":
        mime = "application/x-mobipocket-ebook"
    mime = {"audio/x-flac": "audio/flac", "audio/x-wav": "audio/wav"}.get(mime, mime)
    icon = file_icon(name, mime, directory)
    if directory:
        return "folder", "inode/directory", icon
    if mime.startswith(("audio/", "video/", "image/")):
        kind = mime.split("/")[0]
        return kind, mime, icon
    if mime in ("application/pdf", "application/epub+zip", "application/x-mobipocket-ebook"):
        return "book", mime, icon
    if (mime.startswith("text/") or Path(name).suffix.lower() in
            (".md", ".rst", ".log", ".json", ".jsonl", ".yaml", ".yml", ".toml", ".ini", ".conf", ".cfg",
             ".sh", ".bash", ".zsh", ".py", ".js", ".ts", ".xml", ".desktop", ".service")
            or name.lower() in ("makefile", "dockerfile", ".bashrc", ".zshrc", ".profile", ".gitignore", ".env")):
        return "text", mime, icon
    if Path(name).suffix.lower() in (".zip", ".tar", ".gz", ".xz", ".7z", ".rar"):
        return "archive", mime, icon
    return "other", mime, icon


class FileOperations:
    def list_directory(self, directory, show_hidden=False):
        directory = Path(directory)
        result = []
        with os.scandir(directory) as entries:
            for entry in entries:
                if not show_hidden and entry.name.startswith("."):
                    continue
                # ``DirEntry.path`` is already the exact string needed by the
                # result. Avoid constructing a Path for every directory item.
                path = entry.path
                try:
                    # Keep symlink entries as links. Following a directory link
                    # here would make the UI browse outside the selected folder
                    # and could turn a link into an apparent native directory.
                    is_directory = entry.is_dir(follow_symlinks=False)
                    information = entry.stat(follow_symlinks=False)
                    name = entry.name
                    symlink = entry.is_symlink()
                    identifier = path
                except OSError:
                    result.append({"id": str(path), "path": str(path), "name": entry.name,
                                   "directory": False, "subtitle": tr(Msg.INACCESSIBLE), "icon": "dialog-warning"})
                    continue
                size = information.st_size
                subtitle = tr(Msg.FOLDER) if is_directory else self.format_size(size)
                if symlink:
                    subtitle += tr(Msg.LINK_SUFFIX)
                kind, mime, icon = file_kind(name, is_directory)
                result.append({
                    "id": identifier, "path": identifier, "name": name,
                    "directory": is_directory, "subtitle": subtitle,
                    "icon": icon, "kind": kind, "mime": mime, "size": size,
                    "modified": information.st_mtime_ns,
                    "modifiedLabel": datetime.fromtimestamp(information.st_mtime).strftime("%Y-%m-%d %H:%M"),
                    "sizeLabel": "" if is_directory else self.format_size(size),
                    "symlink": symlink,
                })
        return query_entries(result)

    @staticmethod
    def format_size(size):
        for unit in ("B", "KiB", "MiB", "GiB", "TiB"):
            if size < 1024:
                return f"{size:.0f} {unit}" if unit == "B" else f"{size:.1f} {unit}"
            size /= 1024
        return f"{size:.1f} PiB"

    def mkdir(self, directory, name):
        target = Path(directory) / validate_name(name)
        if os.path.lexists(target):
            raise CollisionError(tr(Msg.AN_ITEM_WITH_THIS_NAME_ALREADY_EXISTS))
        target.mkdir()
        return target

    def rename(self, source, name):
        source = Path(source)
        target = source.parent / validate_name(name)
        if source == target:
            return target
        if os.path.lexists(target):
            raise CollisionError(tr(Msg.AN_ITEM_WITH_THIS_NAME_EXISTS_USE_A_DIFFERENT_NAME))
        rename_noreplace(source, target)
        return target

    def measure(self, sources, cancelled=None):
        cancelled = cancelled or threading.Event()
        total = {"bytes": 0, "files": 0}
        pending = [Path(source) for source in sources]
        while pending:
            if cancelled.is_set():
                raise InterruptedError(tr(Msg.OPERATION_CANCELLED))
            entry = pending.pop()
            information = entry.lstat()
            if stat.S_ISDIR(information.st_mode):
                pending.extend(entry.iterdir())
            else:
                if stat.S_ISREG(information.st_mode):
                    total["bytes"] += information.st_size
                total["files"] += 1
        return total

    def transfer(self, source, directory, move=False, replace=False, cancelled=None,
                 target_name=None, progress=None):
        source = Path(source)
        directory = Path(directory)
        target = directory / validate_name(target_name if target_name is not None else source.name)
        cancelled = cancelled or threading.Event()
        if source == target or (source.is_dir() and not source.is_symlink() and directory.resolve().is_relative_to(source.resolve())):
            raise ValueError(tr(Msg.CANNOT_COPY_TO_THE_SAME_LOCATION_OR_A_SUBFOLDER_OF_ITSELF))
        if os.path.lexists(target):
            if not replace:
                raise CollisionError(tr(Msg.THE_DESTINATION_EXISTS_OVERWRITE_THE_FILE_WITH_THE_SAME_NAME_PROMPT))
            if target.is_dir() and not target.is_symlink():
                raise ValueError(tr(Msg.CANNOT_OVERWRITE_A_FOLDER_RENAME_IT_FIRST))
        if cancelled.is_set():
            raise InterruptedError(tr(Msg.OPERATION_CANCELLED))
        if move:
            try:
                if replace and not (source.is_dir() and not source.is_symlink()):
                    os.replace(source, target)
                else:
                    rename_noreplace(source, target)
                return target
            except OSError as error:
                if error.errno != errno.EXDEV:
                    raise
        staging = directory / f".udeck-transfer-{uuid.uuid4().hex}"
        versions = {}

        def version(path):
            information = path.lstat()
            return (information.st_dev, information.st_ino, information.st_mode,
                    information.st_size, information.st_mtime_ns, information.st_ctime_ns)

        def copy_entry(origin, destination):
            if cancelled.is_set():
                raise InterruptedError(tr(Msg.OPERATION_CANCELLED))
            versions[origin] = version(origin)
            mode = versions[origin][2]
            if stat.S_ISLNK(mode):
                destination.symlink_to(os.readlink(origin))
                if progress:
                    progress({"bytes": 0, "files": 1, "path": str(origin)})
            elif stat.S_ISDIR(mode):
                destination.mkdir(mode=0o700)
                for child in origin.iterdir():
                    copy_entry(child, destination / child.name)
                shutil.copystat(origin, destination, follow_symlinks=False)
            elif stat.S_ISREG(mode):
                descriptor = os.open(origin, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
                with os.fdopen(descriptor, "rb") as reader:
                    information = os.fstat(reader.fileno())
                    if not stat.S_ISREG(information.st_mode) or information.st_ino != versions[origin][1]:
                        raise RuntimeError(tr(Msg.THE_SOURCE_FILE_CHANGED_COPY_CANCELLED))
                    writer_descriptor = os.open(destination, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
                    with os.fdopen(writer_descriptor, "wb") as writer:
                        while chunk := reader.read(1024 * 1024):
                            if cancelled.is_set():
                                raise InterruptedError(tr(Msg.OPERATION_CANCELLED))
                            writer.write(chunk)
                            if progress:
                                progress({"bytes": len(chunk), "files": 0, "path": str(origin)})
                shutil.copystat(origin, destination, follow_symlinks=False)
                if progress:
                    progress({"bytes": 0, "files": 1, "path": str(origin)})
            else:
                raise ValueError(tr(Msg.DEVICE_FILES_SOCKETS_AND_PIPES_CANNOT_BE_COPIED))

        try:
            copy_entry(source, staging)
            if cancelled.is_set():
                raise InterruptedError(tr(Msg.OPERATION_CANCELLED))
            if any(version(path) != original for path, original in versions.items()):
                raise RuntimeError(tr(Msg.THE_SOURCE_CHANGED_DURING_COPYING_SOURCE_FILES_WERE_KEPT_TRY_AGAIN))
            if replace and not (staging.is_dir() and not staging.is_symlink()):
                os.replace(staging, target)
            else:
                rename_noreplace(staging, target)
            if move:
                try:
                    if cancelled.is_set() or any(version(path) != original for path, original in versions.items()):
                        raise RuntimeError(tr(Msg.THE_SOURCE_CHANGED_OR_THE_OPERATION_WAS_CANCELLED))
                    self.trash(source)
                except Exception as error:
                    raise RuntimeError(tr(Msg.CROSS_FILESYSTEM_MOVE_SOURCE_KEPT, value0=error)) from error
            return target
        finally:
            if staging.is_dir() and not staging.is_symlink():
                shutil.rmtree(staging)
            elif os.path.lexists(staging):
                staging.unlink()

    def trash(self, path):
        self._gio("trash", path)

    def _gio(self, action, path):
        try:
            subprocess.run(["gio", action, "--", str(path)], check=True, capture_output=True,
                           text=True, errors="replace", timeout=30)
        except subprocess.CalledProcessError as error:
            reason = (error.stderr or "").strip() or tr(Msg.GIO_EXITED_WITH_STATUS_VALUE0, value0=error.returncode)
            raise RuntimeError(tr(Msg.SYSTEM_FILE_SERVICE_FAILED_VALUE0, value0=reason)) from error
