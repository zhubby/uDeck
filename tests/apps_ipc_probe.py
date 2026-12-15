"""[INPUT]: 依赖已安装启动器和独立 D-Bus 会话。
[OUTPUT]: 检查会话身份、已有实例转发与 Photo 解码插件。
[POS]: Debian 生命周期探针的独立进程。
[PROTOCOL]: Update this header on change, then check AGENTS.md
"""

import ast
import hashlib
import json
import os
import subprocess
import sys
import time
from pathlib import Path


def photo_samples(directory):
    from PySide6.QtCore import QSize
    from PySide6.QtGui import QImage

    from udeck.apps.photo.decode import decode
    from udeck.apps.photo.files import photo_item, photo_source

    source = photo_source(directory)
    image = QImage(120, 80, QImage.Format.Format_RGB32)
    image.fill(0xff337788)
    for suffix in ("jpg", "JPEG", "PNG", "bmp", "webp"):
        path = directory / ("sample." + suffix)
        assert image.save(str(path)), suffix
        frame = decode(photo_item(source, path), QSize(60, 40), crop=False, budget=1 << 20)
        assert frame.image.size() == QSize(60, 40)


def main(app, directory):
    directory.mkdir(parents=True, exist_ok=True)
    identifier = "io.github.zhubby.uDeck." + app.title()
    session = "udeck-package-ipc"
    service = identifier + ".Session_" + hashlib.sha256(("session:" + session).encode()).hexdigest()[:16]
    env = {**os.environ, "XDG_SESSION_ID": session,
           "XDG_CONFIG_HOME": str(directory / "config"), "XDG_DATA_HOME": str(directory / "data")}
    env.pop("DISPLAY", None)
    env.pop("WAYLAND_DISPLAY", None)
    launcher = ["udeck-app", "photo"] if app == "photo" else ["udeck-" + app]
    first, following = [], []
    if app == "photo":
        photo_samples(directory)
        first = [str(directory / "sample.jpg")]
        following = [str(directory / "sample.webp")]
    with (directory / "application.log").open("w") as log:
        process = subprocess.Popen([*launcher, *first, "--no-input", "--windowed", "--quit-after", "6"],
                                   env=env, stdout=log, stderr=log)
        try:
            deadline = time.monotonic() + 15
            while True:
                response = subprocess.run(
                    ["gdbus", "call", "--session", "--dest", service, "--object-path",
                     "/" + identifier.replace(".", "/"), "--method", identifier + ".Control.Diagnose"],
                    env=env, text=True, capture_output=True, timeout=5)
                if response.returncode == 0:
                    break
                assert process.poll() is None, (directory / "application.log").read_text()
                assert time.monotonic() < deadline, response.stderr
                time.sleep(0.1)
            report = json.loads(ast.literal_eval(response.stdout)[0])
            assert report["app"] == app and report["state"]["app"] == app
            assert report["qmlErrors"] == []
            if first:
                assert report["state"]["current"]["path"] == first[0]
            second = subprocess.run(["udeck-app", app, "--doctor"], env=env, text=True,
                                    capture_output=True, check=True, timeout=10)
            assert json.loads(second.stdout)["app"] == app
            subprocess.run([*launcher, *following, "--no-input", "--windowed"], env=env,
                           capture_output=True, check=True, timeout=10)
            if following:
                report = json.loads(subprocess.check_output([*launcher, "--doctor"], env=env, timeout=5))
                assert report["state"]["current"]["path"] == following[0]
                assert report["state"]["count"] == 0 and not report["qmlErrors"]
            assert process.poll() is None, "Second launcher replaced the running application"
            assert process.wait(timeout=15) == 0, (directory / "application.log").read_text()
        finally:
            if process.poll() is None:
                process.terminate()
                process.wait(timeout=10)
    print(json.dumps({"app": app, "service": service, "installedIPC": "passed"}))


if __name__ == "__main__":
    main(sys.argv[1], Path(sys.argv[2]))
