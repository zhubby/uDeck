# 应用原生架构

## 进程与引擎

| 边界 | 当前实现 |
| --- | --- |
| 桌面与会话 | Python/PySide6、Qt Quick、labwc、会话 D-Bus |
| Music / Video | 共享 QtMultimedia 引擎，QML VideoOutput |
| Photo | 后台 QImageReader 解码，按版本向 QQuickImageProvider 发布 |
| Browser | QtWebEngine，独立持久 profile |
| Reader PDF | QtPdf |
| Reader TXT / EPUB / MOBI | 固定 Foliate、受限 loopback 服务、非持久 WebEngine profile |
| Emulator | QML 前端、受控 RetroArch、私有 stdin 通道 |
| Terminal | 私有 QMLTermWidget 插件，每个标签独立 PTY |

每个应用拥有稳定 app_id 和当前图形会话的 D-Bus 名称。
桌面负责固定模块启动、窗口激活和输入交接。
应用负责内容焦点、菜单、引擎与本地状态。
`common` 共享状态、索引和输入；`media` 共享媒体引擎。
列表、队列、网页标签、阅读位置和存档不并入桌面快照。

## 内容与异步状态

来源保存目录身份，项目使用来源、相对路径和内容指纹区分。
扫描由后台线程执行，携带请求代次与取消状态。
切换来源或关闭内容后，旧回执不能重新打开内容。
状态发布使用稳定 ID，重复引擎状态不重建视图。
外部文件以结构化绝对路径传入，不经 shell 解释。

Music 与 Video 通过会话协议协调播放所有权。
开始或恢复即暂停另一播放器，保留其位置和队列。
TS 的索引副本只用于播放，不替代原内容身份。
引擎、准备代次和暂停意图由当前请求共同约束。

## 照片

Photo 复用共享来源和索引。首批路径先发布，后台补齐指纹。
按来源成功提交索引，取消后恢复上次成功结果。
缩略图缓存位于 `$XDG_CACHE_HOME/udeck/photo/`，上限 128 MiB。
已解码帧缓存上限为 64 MiB。解码缓冲和显示纹理另占内存。
Files 请求先校验本地文件，再在后台枚举同级图片。临时列表与缩略图均不写盘。

## 浏览器与阅读器

Browser 保留站点数据，Reader 使用独立非持久 profile。
阅读器服务器只开放当前文档、固定渲染器和字体。
随机令牌与 CSP 限制书内脚本、外部资源、表单和对象。
MOBI 直接读取受限记录，不调用外部转换器。
上游固定版本与许可证见
[Reader 上游说明](../../../src/udeck/apps/reader/web/UPSTREAM.md)。

两者禁止未知协议分发给系统应用。
网页上传和颜色选择不打开系统选择器。
Qt Quick 确认与认证框仍在应用进程内执行。
Browser 的站点能力不代表任意网站都有可靠空间导航。

## 游戏与存档

核心只在独立进程探测，不在桌面中加载。
前端校验内容、核心、固件和受监管窗口后启动或激活。
RetroArch 通过 stdin 接收控制，不开放网络命令端口。
暂停、读档和退出依据引擎回执，不按固定延时声明成功。
游戏输入交给原生进程，前端只在菜单阶段接管。

即时存档按内容、核心及核心哈希隔离，SRAM 按内容与核心隔离。
原生导入导出保留 RetroArch 字节，历史快照发布后不可变。
云同步通过独立用户服务执行；并行进度保留冲突供选择。
完整存储、备份和恢复契约见[模拟器指南](../../apps/emulator.md)。

## 输入与资源

应用先确认手柄接管，再显示窗口和投递准备阶段输入。
方向、ABXY、L/R、轨迹球与普通键盘各有独立边界。
锁屏、失活、设备断开和窗口交接取消未完成的手势。
真实所有权和快捷键恢复见[输入指南](../../udeck/input.md)。

共享 QML 使用有限动效，后台与离屏状态停止不必要刷新。
Console 指标、音效流和封面任务遵循可见性与取消规则。
性能结论须在目标设备测量，不能从引擎选型推断。
源码、原生插件、安装包与物理体验分别验证，见[验证规范](../../udeck/validation.md)。

[PROTOCOL]: Update this header on change, then check AGENTS.md
