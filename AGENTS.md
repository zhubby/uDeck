# uDeck

## 目标与交付
让用户在 Debian 13 和 labwc 上用 uConsole 物理按键操作桌面与内置应用。按请求交付可用改动和能复现预期行为的验证证据。模块入口见 [源码索引](src/udeck/AGENTS.md)，行为或接口变化时同步受影响的说明。旧文件头中的 `[PROTOCOL]` 仅作历史注记。

## 产品边界
- 界面只启动和激活内置应用，启动命令固定到 uDeck 模块。保留受控 RetroArch、锁屏和系统授权组件。
- 网页禁用系统协议处理器。用户在终端显式执行的命令独立于应用路由。
- 版本以 `src/udeck/__init__.py` 为准，标签和 Debian 版本与之匹配。push 和 PR 做源码检查，仅发布 Release 时构建并分发 arm64 制品。

## 验收
- Shell 命令使用 `rtk` 前缀，需原始输出时用 `rtk proxy`。开发环境使用 uv 0.13.7、Python 3.13.18 和锁定的 PySide6 6.8.3。
- 按影响范围验证。测试前设置 `QT_QPA_PLATFORM=offscreen`，多文件回归用 `tools/test-suite` 隔离 Qt 进程。文档改动检查路径和引用。
- 按[验证规范](docs/udeck/validation.md)分别记录源码检查、设备安装与物理按键验收。只报告实际执行的结果。命令见[开发指南](docs/udeck/development.md)。
