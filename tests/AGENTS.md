# tests/
> L2 | Parent: ../AGENTS.md

成员清单：

test_photo_files.py: 照片身份、排序和读取期间替换保护。
test_photo_library.py: 分批发布、撤销、合并与扫描上限。
test_photo_decode.py: 真实照片解码、方向与内存保护。
test_photo_images.py: 预取淘汰、临时缓存与快速切图回归。
test_photo_controller.py: 手柄导航、缩放和返回焦点。
test_photo_external.py: Files 临时打开、请求替换、断开与状态隔离。
test_photo_qml.py: 双尺寸、语言和主题的 Photo 窗口回归。

apps_motion_continuity_probe.py: 连续切页、编码封面 URL、身份与标题重选探针。
test_apps_motion_continuity.py: 共享应用动效的正常与减少动画回归入口。

navigation_continuity_probe.py: 等待实际滚动帧，验证独立桌面的切页重入、改向、设置刷新和补位轨迹。
test_navigation_continuity_qml.py: 双主题导航中途状态的离屏回归入口。

test_runtime_console_processes.py: 按应用采样的三种内存口径、失败隔离和 pidfd 终止身份回归。
test_runtime_console_apps.py: 轻量状态、受控引擎激活确认与原生存档退出回归。
test_runtime_console.py: 运行身份、过期状态、详情、退出与外部激活拒绝回归。
runtime_console_qml_probe.py: 等待稳定几何，验证三种内存口径、指标复用和详情输入。
test_runtime_console_qml.py: Console 详情交互、中英文与双主题尺寸回归。
motion_qml_probe.py: 零全量快照的选中项移动、焦点改向与弹窗隔离探针。
test_motion_qml.py: 双主题与减少动画的桌面短过渡回归。
motion_extended_probe.py: 补位、Toast、封面与共享应用输入的真实 Qt 探针。
test_motion_extended_qml.py: 完整动效的双主题与减少动画回归。
test_motion_measurement.py: 输入屏障、呈现分母、锁存、反向输入、长帧、电源预检和空闲重绘回归。
dialog_motion_continuity_probe.py: 加载退出内容、请求替换与尺寸中途关闭的真实 Qt 探针。
test_dialog_motion_continuity.py: 双主题与减少动画的弹窗连续性回归。

app_forwarding_probe.py: 独立进程探针，验证 app_forwarding 流程。
app_input_handoff_probe.py: 首次窗口等待交接、真实会话注册和默认可见回归。
app_lazy_surface_probe.py: 独立进程探针，验证 app_lazy_surface 流程。
app_settings_device_probe.py: 独立进程探针，验证 app_settings_device 流程。
apps_games_probe.py: 独立进程探针，验证 apps_games 流程。
apps_ipc_probe.py: 独立进程探针，验证 apps_ipc 流程。
apps_native_probe.py: 原生应用工作流、歌词同步与定位、网页生命周期及异步输入探针。
audio_qml_probe.py: 等待弹窗过渡结束，校验音频菜单布局、焦点和设备选择。
battery_qml_probe.py: 等待弹窗几何终态，验证电池测量刷新、文字与边界。
browser_interaction_probe.py: 网页缩放输入、协议零系统分发与原生选择器拒绝探针。
conftest.py: 共享离屏 QApplication 与 Qt 对象回收夹具。
console_qml_probe.py: 独立进程探针，验证 console_qml 流程。
cursor_qml_probe.py: Qt 坐标跟随、原始位移隔离、圆点动画与输入穿透探针。
native_cursor_probe.py: Reader 与双窗口终端入口的指针和原输入策略探针。
debian_package_probe.py: 独立进程探针，验证 debian_package 流程。
emulator_save_daemon_probe.py: 独立进程探针，验证 emulator_save_daemon 流程。
file_icons_probe.py: 独立进程探针，验证 file_icons 流程。
files_qml_probe.py: 文件网格、预览打开提示与确认键隔离的 Qt 探针。
game_fixtures.py: 测试夹具，为 game_fixtures 提供隔离数据。
games_device_probe.py: 独立进程探针，验证 games_device 流程。
games_inventory_probe.py: 独立进程探针，验证 games_inventory 流程。
games_qml_probe.py: 游戏菜单、标题、封面身份保留与坏图回退的 Qt 探针。
home_qml_probe.py: 独立进程探针，验证 home_qml 流程。
hotspot_device_probe.py: 独立进程探针，验证 hotspot_device 流程。
hotspot_nm_profile_probe.py: 独立进程探针，验证 hotspot_nm_profile 流程。
hotspot_qml_probe.py: 等待弹窗尺寸稳定，验证热点边界、密码输入与显示、图标和按键。
i18n_qml_probe.py: 独立进程探针，验证 i18n_qml 流程。
input_prompts_qml_probe.py: 独立进程探针，验证 input_prompts_qml 流程。
interface_sounds_qml_probe.py: 音效开关、快捷设置与离屏零播放线程的 QML 探针。
launch_qml_probe.py: 独立进程探针，验证 launch_qml 流程。
libretro_fixtures.py: 测试夹具，为 libretro_fixtures 提供隔离数据。
media_takeover_probe.py: 独立进程探针，验证 media_takeover 流程。
media_seek_probe.py: 长 GOP TS 续播、前后定位和解码画面保真探针。
test_media_seek.py: TS 定位画面、暂停意图、取消代次、空间与原文件保留回归。
mobi_fixture.py: 测试夹具，为 mobi_fixture 提供隔离数据。
native_shell_forward_probe.py: 独立进程探针，验证 native_shell_forward 流程。
native_terminal_appearance_probe.py: 独立进程探针，验证 native_terminal_appearance 流程。
native_terminal_probe.py: 独立进程探针，验证 native_terminal 流程。
network_files_web_probe.py: 独立进程探针，验证 network_files_web 流程。
reader_mobi_probe.py: 独立进程探针，验证 reader_mobi 流程。
reader_font_probe.py: 真实 TXT、EPUB、MOBI 的文楷加载、翻页及保存选择回归。
settings_icons_probe.py: 独立进程探针，验证设置图标、布局和蓝牙搜索点击。
settings_qml_probe.py: 等待过渡完成，校验设置、系统信息和按键测试布局。
sharing_qml_probe.py: 独立进程探针，验证 sharing_qml 流程。
test_sharing_daemon_polling.py: 关闭时零网络发现、启用后撤销检查和按需状态回归。
shortcuts_qml_probe.py: 验证快捷键单行布局、横向滚动、录制与冲突。
system_device_probe.py: 独立进程探针，验证 system_device 流程。
terminal_appearance_probe.py: 独立进程探针，验证 terminal_appearance 流程。
terminal_application_probe.py: 独立进程探针，验证 terminal_application 流程。
terminal_default_device_probe.py: 独立进程探针，验证 terminal_default_device 流程。
terminal_device_audit_probe.py: 独立进程探针，验证 terminal_device_audit 流程。
terminal_device_probe.py: 独立进程探针，验证 terminal_device 流程。
terminal_font_probe.py: 独立进程探针，验证 terminal_font 流程。
terminal_input_device_probe.py: 独立进程探针，验证 terminal_input_device 流程。
terminal_ipc_probe.py: 独立进程探针，验证 terminal_ipc 流程。
test_app_default_sources.py: 默认内容源、自定义源保留、视频封面优先级与缓存回归。
test_app_menu_icons.py: pytest 回归入口，验证 app_menu_icons 边界。
test_app_performance.py: pytest 回归入口，验证 app_performance 边界。
test_build_info.py: 构建来源冻结、内容哈希与运行时读取回归。
test_session_supervisor.py: 独立桌面进程的崩溃预算、终止与重启回归。
test_suite_runner.py: 逐文件测试调度、超时清理与证据保留回归。
test_app_settings.py: pytest 回归入口，验证 app_settings 边界。
test_apps_core.py: 库索引、内嵌封面、队列与网页地址回归。
test_apps_native.py: 首次窗口交接、应用引擎、菜单和翻译的集成回归。
test_apps_review.py: 应用文件索引等待、启动、游戏暂停与异步取消回归。
test_apps_routing.py: 手柄队列轮转、代次隔离、断线回退与受控窗口激活确认回归。
test_apps_saves.py: pytest 回归入口，验证 apps_saves 边界。
test_audio.py: 音频状态去重、设备切换与服务错误恢复回归。
test_audio_qml.py: 双尺寸、双语言和双主题的音频菜单回归。
test_backend.py: 系统后端、D-Bus 交互与 BlueZ 扫描生命周期回归。
test_battery.py: pytest 回归入口，验证 battery 边界。
test_battery_qml.py: pytest 回归入口，验证 battery_qml 边界。
test_browser_interactions.py: 网页输入、协议和文件/颜色选择器零系统分发回归。
test_cli.py: 设备诊断、快捷键重载与输入法命令路由回归。
test_compatibility.py: 输入交接、激活恢复、相对指针与外部返回拒绝回归。
test_console.py: 全局面板、内置焦点恢复与受控引擎归属撤销回归。
test_console_qml.py: pytest 回归入口，验证 console_qml 边界。
test_core.py: pytest 回归入口，验证 core 边界。
test_cursor.py: 桌面与内置窗口的圆点动画、焦点和输入策略回归。
test_directions.py: 方向连接筛选、启动按住隔离与修饰键释放回归。
test_display.py: 外屏复制、扩展、插拔、失败回退与偏好保存回归。
test_emulator_engine.py: 受控游戏配置和真实 QProcess 协议、背压与读档屏障回归。
test_emulator_game_info.py: pytest 回归入口，验证 emulator_game_info 边界。
test_emulator_migration.py: pytest 回归入口，验证 emulator_migration 边界。
test_emulator_platforms.py: pytest 回归入口，验证 emulator_platforms 边界。
test_emulator_playlist_browser.py: pytest 回归入口，验证 emulator_playlist_browser 边界。
test_emulator_playlist_library.py: 列表保留、封面工作线程、修订冲突和关闭后禁止重启回归。
test_emulator_playlists.py: pytest 回归入口，验证 emulator_playlists 边界。
test_emulator_save_daemon.py: pytest 回归入口，验证 emulator_save_daemon 边界。
test_emulator_save_management.py: pytest 回归入口，验证 emulator_save_management 边界。
test_emulator_save_sync.py: pytest 回归入口，验证 emulator_save_sync 边界。
test_emulator_save_ui.py: 存档菜单、同步状态与配置入口不启动外部流程回归。
test_emulator_thumbnails.py: 批量探测次数、封面更新、符号链接和下载重试边界回归。
test_file_icons.py: pytest 回归入口，验证 file_icons 边界。
test_files_controller.py: 音乐、视频和文档全格式关联、MIME 隔离与文件交互回归。
test_files_features.py: pytest 回归入口，验证 files_features 边界。
test_files_jobs.py: pytest 回归入口，验证 files_jobs 边界。
test_files_locations_trash.py: pytest 回归入口，验证 files_locations_trash 边界。
test_files_model_preview.py: pytest 回归入口，验证 files_model_preview 边界。
test_files_qml.py: pytest 回归入口，验证 files_qml 边界。
test_fonts.py: pytest 回归入口，验证 fonts 边界。
test_games_catalog.py: pytest 回归入口，验证 games_catalog 边界。
test_games_management.py: pytest 回归入口，验证 games_management 边界。
test_games_qml.py: pytest 回归入口，验证 games_qml 边界。
test_games_regressions.py: 目录、引擎退出与受控窗口确认回归。
test_home.py: 首页九个固定入口、Console 名称与焦点恢复回归。
test_agent.py: ACP、认证、历史、安装回退、顶栏、正式聊天与协议菜单回归。
test_agent_sessions.py: 会话切换、忙碌保护、草稿、手柄翻屏与协议菜单目标回归。
test_agent_submission.py: 自动重连单次发送、失败附件保留与关闭取消回归。
test_agent_timeline.py: 正式聊天过滤、有序活动刷新、回复后收起与原始记录保留回归。
test_agent_chat_qml.py: 双尺寸简洁会话栏、大字号聊天和动态活动收起回归。
test_agent_client_calls.py: ACP 文本文件权限、终端输出边界、表单与取消回归。
test_agent_session_rpc.py: ACP 会话方法、认证、分页和子会话权限回归。
test_home_qml.py: pytest 回归入口，验证 home_qml 边界。
test_hotspot.py: pytest 回归入口，验证 hotspot 边界。
test_hotspot_qml.py: pytest 回归入口，验证 hotspot_qml 边界。
test_hotspot_ui.py: pytest 回归入口，验证 hotspot_ui 边界。
test_i18n.py: pytest 回归入口，验证 i18n 边界。
test_i18n_qml.py: pytest 回归入口，验证 i18n_qml 边界。
test_input.py: 焦点前事件保留、启动按键隔离、交接重试与断线重连回归。
test_input_method.py: Fcitx 输入法组、延迟切换、主题切换与配置保留。
test_input_prompts.py: 正式按键资源许可、哈希、图片规格与缩放呈现回归。
test_interface_sounds.py: 语义音效限频、前台取消与播放线程连续性回归。
test_interface_audio.py: 单流复用、空闲暂停、PCM 短写和设备恢复回归。
test_interface_sounds_qml.py: pytest 回归入口，验证 interface_sounds_qml 边界。
test_key_test.py: pytest 回归入口，验证 key_test 边界。
test_key_test_device.py: sysfs 扫描筛选、设备路径复用、读取回退与按键去重回归。
test_key_test_full.py: pytest 回归入口，验证 key_test_full 边界。
test_launch.py: 启动反馈、窗口等待与应用加文件去重回归。
test_launch_controller.py: 内置应用白名单、异步文件参数和单实例转发回退回归。
test_launch_qml.py: pytest 回归入口，验证 launch_qml 边界。
test_login.py: pytest 回归入口，验证 login 边界。
test_media_takeover.py: pytest 回归入口，验证 media_takeover 边界。
test_network_files.py: pytest 回归入口，验证 network_files 边界。
test_network_files_client.py: pytest 回归入口，验证 network_files_client 边界。
test_network_files_edges.py: pytest 回归入口，验证 network_files_edges 边界。
test_network_files_lifecycle.py: pytest 回归入口，验证 network_files_lifecycle 边界。
test_network_files_ui.py: 共享菜单、后台查询边界与重复状态去重回归。
test_network_files_web.py: pytest 回归入口，验证 network_files_web 边界。
test_performance_tools.py: pytest 回归入口，验证 performance_tools 边界。
test_pointer.py: 指针归属、位移合帧、按钮顺序、丢帧与设备路径复用回归。
test_preflight.py: pytest 回归入口，验证 preflight 边界。
test_qml.py: pytest 回归入口，验证 qml 边界。
test_reader_layout.py: 默认文楷、偏好校验与阅读布局菜单回归。
test_reader_mobi.py: MOBI 记录、固定文楷资源与会话隔离回归。
test_release.py: 稳定版本、包元数据、构建环境边界和安装入口回归。
test_qml_cache.py: 相同时间戳的源码更新、缓存复用和环境覆盖回归。
test_safety.py: 复制、移动与回收失败的内容保留回归。
test_samba_install_guard.py: pytest 回归入口，验证 samba_install_guard 边界。
test_screenshot.py: pytest 回归入口，验证 screenshot 边界。
test_session_config.py: pytest 回归入口，验证 session_config 边界。
test_session_shortcuts.py: 快捷键备份、幂等写入与固定 Console 切换回归。
test_settings_menus.py: 设置作用域、菜单焦点、输入法回读与蓝牙搜索。
test_settings_qml.py: pytest 回归入口，验证 settings_qml 边界。
test_sharing_controls.py: pytest 回归入口，验证 sharing_controls 边界。
test_shortcut_controls.py: 快捷键设置、只读帮助、冲突转移、锁屏与动作分发回归。
test_shortcut_session.py: pytest 回归入口，验证 shortcut_session 边界。
test_shortcuts.py: 快捷键格式、持久化与固定内置命令回归。
test_shortcuts_qml.py: pytest 回归入口，验证 shortcuts_qml 边界。
test_smb_dbus.py: pytest 回归入口，验证 smb_dbus 边界。
test_smb_files.py: pytest 回归入口，验证 smb_files 边界。
test_sound_interactions.py: pytest 回归入口，验证 sound_interactions 边界。
test_system_info.py: pytest 回归入口，验证 system_info 边界。
test_system_status.py: 前台状态查询、后台暂停和应用诊断状态内容回归。
test_terminal_activation.py: pytest 回归入口，验证 terminal_activation 边界。
test_terminal_appearance.py: pytest 回归入口，验证 terminal_appearance 边界。
test_terminal_controller.py: pytest 回归入口，验证 terminal_controller 边界。
test_terminal_core.py: pytest 回归入口，验证 terminal_core 边界。
test_terminal_defaults.py: pytest 回归入口，验证 terminal_defaults 边界。
test_terminal_fonts.py: pytest 回归入口，验证 terminal_fonts 边界。
test_terminal_launchers.py: 固定模块启动、命令替换拒绝与桌面不可用时保留终端回归。
test_terminal_native.py: pytest 回归入口，验证 terminal_native 边界。
test_terminal_routing.py: pytest 回归入口，验证 terminal_routing 边界。
test_terminal_system_defaults.py: pytest 回归入口，验证 terminal_system_defaults 边界。
test_theme.py: pytest 回归入口，验证 theme 边界。
test_theme_qml.py: pytest 回归入口，验证 theme_qml 边界。
test_timezone.py: pytest 回归入口，验证 timezone 边界。
test_trackball.py: 桌面和应用共用的相对移动、倍率、点击与归属撤销回归。
test_ui.py: 桌面导航、模态操作与失败反馈回归。
test_ui_interactions.py: pytest 回归入口，验证 ui_interactions 边界。
test_video_playback.py: pytest 回归入口，验证 video_playback 边界。
test_video_subtitles.py: pytest 回归入口，验证 video_subtitles 边界。
test_virtual_input.py: 相对协议、事件时间、绝对边界与按键释放回归。
test_wifi.py: pytest 回归入口，验证 wifi 边界。
test_wifi_management.py: pytest 回归入口，验证 wifi_management 边界。
test_wifi_management_qml.py: pytest 回归入口，验证 wifi_management_qml 边界。
test_wifi_management_ui.py: pytest 回归入口，验证 wifi_management_ui 边界。
test_wifi_qml.py: pytest 回归入口，验证 wifi_qml 边界。
test_wifi_ui.py: pytest 回归入口，验证 wifi_ui 边界。
test_windows.py: 窗口身份、激活确认、外部拒绝与受控引擎进程复验回归。
test_wireless_status.py: pytest 回归入口，验证 wireless_status 边界。
test_wireless_status_qml.py: pytest 回归入口，验证 wireless_status_qml 边界。
theme_qml_probe.py: 稳定布局后的跨窗口主题、字体与滚动保留探针。
timezone_device_probe.py: 独立进程探针，验证 timezone_device 流程。
ui_interaction_probe.py: 独立进程探针，验证输入、播放控件与布局边界。
video_subtitle_probe.py: 独立进程探针，验证 video_subtitle 流程。
wifi_device_probe.py: 独立进程探针，验证 wifi_device 流程。
wifi_management_device_probe.py: 独立进程探针，验证 wifi_management_device 流程。
wifi_management_qml_probe.py: 等待弹窗几何稳定，验证网络菜单边界、密码输入与显示和焦点恢复。
wifi_qml_probe.py: 独立进程探针，验证 wifi_qml 流程。
wireless_status_qml_probe.py: 独立进程探针，验证 wireless_status_qml 流程。

进程协议测试使用隔离前端，不连接运行中的游戏。
设备探针需单独确认会话与内容边界。

[PROTOCOL]: Update this header on change, then check AGENTS.md
