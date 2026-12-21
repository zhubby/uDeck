# uDeck 回归测试

用能区分修复前后行为的用例覆盖用户场景和相关失败路径。按行为查找 `test_*.py` 入口，`*_probe.py` 由对应测试启动。共享的 `conftest.py` 在进程内复用 QApplication 并回收 Qt 对象。

## 运行与判断

例如验证 Files 临时看图和手柄返回时，可在仓库根目录运行以下命令。

```sh
rtk env QT_QPA_PLATFORM=offscreen uv run --locked --extra dev python tools/test-suite --output artifacts/photo-check tests/test_photo_external.py tests/test_photo_controller.py
```

每轮使用新输出目录。省略文件列表可运行全套回归。核对 `summary.json` 中失败、超时与跳过项，结合逐文件日志定位问题。修复后复验受影响的场景，保留原来的失败证据。

## 选择验证入口

- 输入和焦点交接见 `test_input.py`、`test_apps_native.py`。交互和动效用对应 Qt 探针检查过渡中途状态、改向和焦点恢复。
- 应用白名单和进程归属见 `test_apps_routing.py`、`test_windows.py`、`test_runtime_console_processes.py`。网页外部协议见 `test_browser_interactions.py`。
- 模拟器进程协议用 `test_emulator_engine.py` 的隔离前端，避免连接运行中的游戏。设备探针另行核实目标会话与内容范围。
- 发布清单与构建身份见 `test_release.py`、`test_build_info.py`。安装与卸载探针 `debian_package_probe.py` 只在一次性测试容器运行。原生终端需匹配的 Qt 插件。

证据边界见[验证规范](../docs/udeck/validation.md)。
