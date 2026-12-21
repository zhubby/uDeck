"""[INPUT]: 依赖临时目录和 Photo 文件校验。
[OUTPUT]: 检查自然排序、身份和读取过程的版本。
[POS]: 覆盖扫描与解码共享的文件边界。
[PROTOCOL]: Update this header on change, then check AGENTS.md
"""

import os

import pytest

from udeck.apps.common.library import DEFAULT_FOLDERS, EXTENSIONS, Source
from udeck.apps.photo.files import directory_fd, open_verified, ordered, photo_item, photo_source


def test_order_version_and_focus(tmp_path):
    assert DEFAULT_FOLDERS["photo"] == "Pictures"
    assert EXTENSIONS["photo"] == {".jpg", ".jpeg", ".png", ".webp", ".bmp"}
    source = Source.create(tmp_path)
    path = tmp_path / "IMG10.JPG"
    path.write_bytes(b"old")
    old = photo_item(source, path)
    other = tmp_path / "img2.png"
    other.write_bytes(b"record")
    assert ordered([old, photo_item(source, other)])[0]["relative"] == other.name
    with open_verified(old) as stream:
        assert stream.read() == b"old"
    other.replace(path)
    assert photo_item(source, path)["id"] == old["id"]
    with pytest.raises((OSError, ValueError)), open_verified(old):
        pytest.fail("读取了替换后的文件")


def test_reject_nonlocal_and_links(tmp_path):
    real = tmp_path / "real"
    real.mkdir()
    link = tmp_path / "link"
    link.symlink_to(real, target_is_directory=True)
    target = real / "img.jpg"
    target.touch()
    (tmp_path / "img.jpg").symlink_to(target)
    os.mkfifo(tmp_path / "pipe.png")
    with pytest.raises((ValueError, OSError)):
        photo_source(link)
    src = photo_source(tmp_path)
    for path in (link / target.name, tmp_path / target.name, tmp_path / "pipe.png",
                 tmp_path / "real/../img.jpg", tmp_path.parent / "img.png", real / "img.svg"):
        with pytest.raises((ValueError, OSError)):
            photo_item(src, path)


def test_changed_while_reading(tmp_path):
    path = tmp_path / "img.jpg"
    path.touch()
    row = photo_item(photo_source(tmp_path), path)
    with pytest.raises((ValueError, OSError)), open_verified(row):
        path.write_bytes(b"changed")


@pytest.mark.parametrize("reuse_root", [False, True])
@pytest.mark.parametrize("replacement", ["directory", "symlink"])
def test_parent_replaced_while_reading(tmp_path, reuse_root, replacement):
    album = tmp_path / "album"
    album.mkdir()
    path = album / "img.jpg"
    path.write_bytes(b"original")
    row = photo_item(photo_source(tmp_path), path)
    with directory_fd(tmp_path) as root:
        with pytest.raises((ValueError, OSError)), open_verified(row, root if reuse_root else None) as stream:
            assert stream.read() == b"original"
            moved = album.rename(tmp_path / "moved")
            if replacement == "symlink":
                album.symlink_to(moved, target_is_directory=True)
            else:
                album.mkdir()
                path.write_bytes(b"replacement")
