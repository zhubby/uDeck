"""[INPUT]: 依赖快捷键 QML 探针、离屏 Qt 与隔离配置。
[OUTPUT]: 验证双尺寸、双主题和双语言下的帮助弹窗与快捷键录制。
[POS]: 快捷键界面的独立进程回归入口。
[PROTOCOL]: Update this header on change, then check AGENTS.md
"""

import json
import os
import subprocess
import sys

import pytest


@pytest.mark.parametrize(('width', 'height'), [(1280, 720), (960, 600)])
@pytest.mark.parametrize(('language', 'theme'), [('en', 'classic'), ('en', 'dark'), ('zh_CN', 'classic'), ('zh_CN', 'dark')])
def test_shortcut_menus_and_real_recorder_events(tmp_path, width, height, language, theme):
    result = subprocess.run([sys.executable, 'tests/shortcuts_qml_probe.py', str(tmp_path), '--width', str(width),
                             '--height', str(height), '--language', language, '--theme', theme],
                            env={**os.environ, 'QT_QPA_PLATFORM': 'offscreen', 'QT_QUICK_BACKEND': 'software',
                                 'QT_QUICK_CONTROLS_STYLE': 'Basic'},
                            capture_output=True, text=True, timeout=30)
    assert result.returncode == 0, result.stdout + result.stderr
    report = json.loads(result.stdout)
    assert report['qmlErrors'] == [] and len(report['captures']) == 9
    assert 'shortcut-help' in report['captures']
