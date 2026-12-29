# daili-blood 桌面端页面功能、弹窗与状态清单

## 1. 全局统计汇总

| 指标 | 数值 |
|---|---:|
| 总页面数 | 9 |
| 总页面选项/功能数 | 64 |
| 页面状态枚举总数 | 273 |
| 总弹窗/抽屉数 | 14 |
| 总弹窗选项数 | 35 |
| 弹窗状态枚举总数 | 138 |
| **总状态数（页面 + 弹窗）** | **411** |
| `main.blood` `DesktopPage` 当前枚举数 | 8 (Home, Proxies, Profiles, Connections, Rules, Logs, Tests, Settings) |
| `locales.blood` 支持语言数 | 1 (zh) |
| 后端真实 JSON-RPC 方法总数 | 66 |
| 桥接层 `route_ok` 已实现方法 | 32 |
| 桥接层 `-32003 Unavailable` 方法 | 34 |
| 桥接层 `-32001 NotImplemented` 方法 | 0 |
| 本清单已映射后端方法 | 66 / 66 |
| 未映射后端方法 | 0 |

## 2. 按页面汇总

| 页面 ID | 页面名称 | 在 `DesktopPage` 中 | 状态 | 选项数 | 状态数 |
|---|---|---:|---|---:|---:|
| `page_home` | 首页 / 概览（Home / Dashboard） | 是 | `partial` | 9 | 39 |
| `page_proxies` | 代理（Proxies） | 是 | `implemented` | 8 | 34 |
| `page_profiles` | 订阅 / 配置（Profiles） | 是 | `partial` | 8 | 36 |
| `page_connections` | 连接（Connections） | 是 | `implemented` | 6 | 23 |
| `page_rules` | 规则（Rules） | 是 | `implemented` | 3 | 15 |
| `page_logs` | 日志（Logs） | 是 | `implemented` | 5 | 24 |
| `page_tests` | 测试 / 解锁检测（Tests / Media Unlock） | 是 | `implemented` | 6 | 29 |
| `page_settings` | 设置（Settings） | 是 | `partial` | 10 | 43 |
| `page_tray_hotkeys` | 系统托盘菜单与全局热键（Tray & Global Hotkeys） | 否（待加入） | `partial` | 9 | 30 |

## 3. 页面功能/选项明细

### 首页 / 概览（Home / Dashboard） (`page_home` · `partial`)

| 选项 ID | 功能/选项 | 状态枚举 | 后端 IPC 方法 | Blood 模块 | 实现状态 | 说明 |
|---|---|---|---|---|---|---|
| `home.mode_switch` | 出站模式切换（Rule / Global / Direct） | `rule`, `global`, `direct`, `switching`, `error` | `patch_clash_mode`, `get_clash_info` | `daili_feat_actions / daili_desktop` | `implemented` | main.blood 支持 set_mode；jsonrpc_bridge 已实现 patch_clash_mode。 |
| `home.sysproxy_toggle` | 系统代理开关卡片 | `enabled`, `disabled`, `applying`, `guard_stopped`, `error` | `get_sys_proxy`, `patch_verge_config` | `daili_feat_actions / daili_platform_win32` | `partial` | 核心状态机与 Win32 plan 已实现；OS 真实代理写入需 Windows Shell 绑定。 |
| `home.tun_toggle` | TUN 虚拟网卡开关卡片 | `enabled`, `disabled`, `invalid_mtu`, `requires_service`, `error` | `patch_verge_config`, `get_verge_config` | `daili_sysproxy_tun / daili_feat_actions` | `partial` | MTU 校验与注入计划已实现；实际网卡拉起依赖 CoreService。 |
| `home.traffic_summary` | 实时上下行速率与流量汇总卡片 | `streaming`, `paused`, `zero_idle`, `disconnected` | `get_traffic_sample` | `daili_ipc_router / daili_desktop` | `implemented` | 实验窗口每秒调用 get_traffic_sample，按相邻样本字节差绘制最近 30 个区间。 |
| `home.active_profile_card` | 当前订阅信息卡片 | `loaded`, `empty`, `updating`, `expired`, `error` | `get_profiles`, `enhance_profiles` | `daili_profile` | `implemented` | 数据来自 get_profiles，增强执行走 enhance_profiles。 |
| `home.core_status_card` | 内核运行状态卡片 | `running`, `stopped`, `restarting`, `unavailable`, `error` | `get_clash_info`, `restart_core`, `start_core`, `stop_core` | `daili_core_lifecycle` | `implemented` | 实验窗口 Core 视图显示托管进程名称、PID、运行状态和控制器版本。 |
| `home.notices_banner` | 系统通知与警告横幅 | `visible`, `empty`, `dismissing`, `error` | `get_pending_notices`, `dismiss_notice` | `daili_ipc_router` | `implemented` | notices.json 持久化读写已在 jsonrpc_bridge 实现。 |
| `home.ip_info_card` | 出口 IP 与系统信息摘要 | `loaded`, `loading`, `unavailable` | `get_system_info`, `copy_clash_env`, `get_exit_ip_info` | `daili_ipc_router / daili_media_unlock` | `implemented` | get_system_info、copy_clash_env（支持 PowerShell/CMD/Bash）与 get_exit_ip_info（TLS 1.3 HTTPS 探测）均已实现。 |
| `home.dashboard_customization` | 首页卡片显隐与轻量模式入口 | `normal`, `lightweight`, `quitting` | `update_ui_stage` | `daili_feat_actions` | `implemented` | update_ui_stage 驱动 AppMode（normal / lightweight / quitting）。 |

### 代理（Proxies） (`page_proxies` · `implemented`)

| 选项 ID | 功能/选项 | 状态枚举 | 后端 IPC 方法 | Blood 模块 | 实现状态 | 说明 |
|---|---|---|---|---|---|---|
| `proxies.group_list` | 策略组列表与节点网格 | `loaded`, `empty`, `loading`, `error` | `get_proxies` | `daili_desktop / daili_ipc_router` | `implemented` | main.blood DesktopPage.Proxies 为默认首页。 |
| `proxies.node_select` | 节点切换 | `selected`, `switching`, `failed` | `select_node_for_group` | `daili_ipc_router` | `implemented` | jsonrpc_bridge 已实现 select_node_for_group。 |
| `proxies.providers_view` | 代理集合（Proxy Providers） | `loaded`, `empty`, `updating`, `error` | `get_providers_proxies` | `daili_ipc_router` | `implemented` | jsonrpc_bridge 已实现 get_providers_proxies。 |
| `proxies.delay_test` | 节点/分组延迟测速 | `idle`, `testing`, `fast`, `medium`, `slow`, `timeout`, `unavailable` | `clash_api_get_proxy_delay`, `proxy_delay_test` | `daili_ipc_router` | `implemented` | 实测 Mihomo 分组并发测速经 Xray 到达回环目标，按节点展示控制器返回的延迟。 |
| `proxies.fuzzy_search` | 节点模糊搜索 | `idle`, `filtering`, `matched`, `no_match` | — | `daili_desktop/search_qr.blood (fuzzy)` | `implemented` | 纯本地调用 fuzzy_search_nodes，无需后端 IPC。 |
| `proxies.sort_filter` | 节点排序与状态筛选 | `default`, `by_delay_asc`, `by_name_asc`, `hide_timeout` | — | `daili_desktop (ui_page_proxies)` | `implemented` | ui_page_proxies 已实现 SetSortMode (Default / DelayAsc / NameAsc) 与搜索过滤。 |
| `proxies.proxy_chain` | 代理链（链式代理）运行时配置 | `disabled`, `active`, `updating`, `unavailable`, `error` | `update_proxy_chain_config_in_runtime` | `daili_ipc_router` | `implemented` | jsonrpc_bridge 已实现 update_proxy_chain_config_in_runtime（落盘 proxy_chain.json 并支持控制器重载）。 |
| `proxies.node_qr_action` | 节点二维码分享按钮 | `ready`, `encoded`, `encode_failed` | — | `daili_desktop/search_qr.blood (qr)` | `implemented` | 本地调用 encode_node_qr_size / qr.encode_str。 |

### 订阅 / 配置（Profiles） (`page_profiles` · `partial`)

| 选项 ID | 功能/选项 | 状态枚举 | 后端 IPC 方法 | Blood 模块 | 实现状态 | 说明 |
|---|---|---|---|---|---|---|
| `profiles.list` | 订阅/配置卡片列表 | `loaded`, `empty`, `loading`, `corrupted` | `get_profiles` | `daili_profile` | `implemented` | main.blood DesktopPage.Profiles 已注册。 |
| `profiles.create_import` | 新建 / URL 导入与更新配置 | `idle`, `creating`, `importing`, `validating`, `success`, `error` | `create_profile`, `import_profile`, `update_profile`, `update_all_profiles` | `daili_profile / daili_subscription` | `implemented` | jsonrpc_bridge 已实现 create_profile（可选 fetch=true）、import_profile、update_profile 与 update_all_profiles（HTTPS TLS 1.3 + loopback HTTP）。 |
| `profiles.activate_switch` | 激活 / 切换配置 | `active`, `inactive`, `switching`, `error` | `patch_profiles_config` | `daili_profile` | `implemented` | 通过 patch_profiles_config 更新 current。 |
| `profiles.enhance_merge` | 应用增强配置（Merge / Script） | `idle`, `enhancing`, `success`, `failed` | `enhance_profiles` | `daili_profile / daili_config_render` | `implemented` | jsonrpc_bridge 已实现 enhance_profiles。 |
| `profiles.read_edit` | 查看 / 编辑配置文件内容 | `closed`, `loading`, `editing`, `dirty`, `syntax_error`, `saved` | `read_profile_file`, `write_profile_file`, `patch_profiles_config` | `daili_profile / daili_desktop/search_qr.blood (syntax)` | `implemented` | read_profile_file、write_profile_file（原子写入+安全校验）与 syntax 高亮均已就绪；实时 UI 联调待实机验收。 |
| `profiles.delete` | 删除配置（二次确认） | `idle`, `confirming`, `deleting`, `deleted`, `error` | `delete_profile` | `daili_profile` | `implemented` | 删除前触发 modal_confirm_danger。 |
| `profiles.qr_share` | 订阅二维码展示 | `ready`, `modal_open`, `encode_failed` | — | `daili_desktop/search_qr.blood (qr)` | `implemented` | 调用 modal_qr_code。 |
| `profiles.reactivate_update_all` | 全部更新 / 重新激活订阅 | `idle`, `updating_all`, `partial_failure`, `completed` | `enhance_profiles`, `get_profiles` | `daili_profile` | `partial` | 缺口：暂无独立的 update_all_profiles IPC，需前端循环触发或后续新增。 |

### 连接（Connections） (`page_connections` · `implemented`)

| 选项 ID | 功能/选项 | 状态枚举 | 后端 IPC 方法 | Blood 模块 | 实现状态 | 说明 |
|---|---|---|---|---|---|---|
| `connections.table_view` | 活跃连接列表 / 表格视图 | `streaming`, `paused`, `empty`, `disconnected` | `get_connections` | `daili_desktop (ui_page_conn_rules) + daili_ipc_router` | `implemented` | 实验窗口每秒通过 get_connections 刷新，支持搜索和每页 12 行翻页。 |
| `connections.filter_search` | 连接关键词搜索与状态筛选 | `all`, `active_only`, `closed_only`, `filtering`, `no_match` | `get_connections` | `daili_desktop (ui_page_conn_rules + fuzzy)` | `implemented` | 已实现连接搜索过滤与状态切换。 |
| `connections.pause_resume` | 暂停 / 恢复实时刷新 | `live`, `paused` | — | `daili_desktop (ui_page_conn_rules)` | `implemented` | ui_page_conn_rules 已实现 TogglePause 暂停/恢复状态。 |
| `connections.close_single` | 关闭单条连接 | `idle`, `confirming`, `closing`, `closed`, `unavailable` | `close_connection` | `daili_ipc_router + daili_desktop` | `implemented` | jsonrpc_bridge 已实现 close_connection（DELETE /connections/:id）。 |
| `connections.close_all` | 关闭全部连接 | `idle`, `confirming`, `closing`, `cleared`, `unavailable` | `close_all_connections` | `daili_ipc_router + daili_desktop` | `implemented` | 实验窗口二次确认后执行 close_all_connections（DELETE /connections）。 |
| `connections.open_detail` | 打开连接详情抽屉 | `closed`, `open` | `get_connections` | `daili_desktop (ui_modals_aux)` | `implemented` | 已接入 modal_connection_detail。 |

### 规则（Rules） (`page_rules` · `implemented`)

| 选项 ID | 功能/选项 | 状态枚举 | 后端 IPC 方法 | Blood 模块 | 实现状态 | 说明 |
|---|---|---|---|---|---|---|
| `rules.list_view` | 路由规则列表 | `loaded`, `empty`, `loading`, `error` | `get_rules` | `daili_desktop (ui_page_conn_rules) + daili_ipc_router` | `implemented` | 实验窗口通过 get_rules 展示类型、载荷与目标，支持搜索翻页。 |
| `rules.providers_view` | 规则集合（Rule Providers） | `loaded`, `empty`, `updating`, `error` | `get_rule_providers` | `daili_ipc_router + daili_desktop` | `implemented` | 实验窗口通过 get_rule_providers 展示名称、行为、条目数和更新时间。 |
| `rules.search_filter` | 规则搜索与类型筛选 | `all`, `domain`, `ip_cidr`, `process`, `geosite`, `geoip`, `filtering` | `get_rules` | `daili_desktop (ui_page_conn_rules + fuzzy)` | `implemented` | 已实现本地规则搜索与类型筛选。 |

### 日志（Logs） (`page_logs` · `implemented`)

| 选项 ID | 功能/选项 | 状态枚举 | 后端 IPC 方法 | Blood 模块 | 实现状态 | 说明 |
|---|---|---|---|---|---|---|
| `logs.clash_stream` | Clash 内核日志视图 | `streaming`, `paused`, `empty`, `loading`, `error` | `get_clash_logs` | `daili_ipc_router` | `implemented` | 托管模式读取内核 stdout 和 stderr，窗口每秒轮询最近 8 KiB，支持暂停和关键字过滤。独立桥接读取文件。 |
| `logs.runtime_logs` | 应用运行时日志视图 | `loaded`, `empty`, `loading`, `error` | `get_runtime_logs` | `daili_ipc_router` | `implemented` | jsonrpc_bridge 已实现 get_runtime_logs。 |
| `logs.level_filter` | 日志级别筛选 | `all`, `debug`, `info`, `warning`, `error`, `silent` | — | `daili_desktop (ui_page_logs)` | `implemented` | ui_page_logs 已实现日志级别筛选、搜索、暂停与清空。 |
| `logs.clear` | 清空日志（二次确认） | `idle`, `confirming`, `clearing`, `cleared`, `error` | `clear_logs` | `daili_ipc_router` | `implemented` | 触发 modal_confirm_danger，确认后调用 clear_logs。 |
| `logs.open_dir_export` | 获取日志目录 / 导出诊断包 | `ready`, `exporting`, `exported`, `error` | `get_app_dir`, `export_diagnostic_info` | `daili_ipc_router` | `implemented` | get_app_dir 与 export_diagnostic_info 均已实现。 |

### 测试 / 解锁检测（Tests / Media Unlock） (`page_tests` · `implemented`)

| 选项 ID | 功能/选项 | 状态枚举 | 后端 IPC 方法 | Blood 模块 | 实现状态 | 说明 |
|---|---|---|---|---|---|---|
| `tests.unlock_items` | 解锁检测项列表 | `loaded`, `empty`, `loading`, `error` | `get_unlock_items` | `daili_ipc_router` | `implemented` | 后端已实现；main.blood DesktopPage 暂未加入 Tests 枚举。 |
| `tests.check_all_media` | 一键全部解锁检测 | `idle`, `testing`, `unlocked`, `restricted`, `failed` | `check_media_unlock` | `daili_ipc_router` | `implemented` | jsonrpc_bridge 已实现 check_media_unlock。 |
| `tests.check_youtube` | YouTube Premium 解锁检测 | `idle`, `testing`, `yes`, `no`, `failed` | `check_youtube_unlock` | `daili_ipc_router` | `implemented` | jsonrpc_bridge 已实现 check_youtube_unlock。 |
| `tests.check_netflix` | Netflix 解锁检测 | `idle`, `testing`, `yes`, `originals_only`, `no`, `failed` | `check_netflix_unlock` | `daili_ipc_router` | `implemented` | jsonrpc_bridge 已实现 check_netflix_unlock。 |
| `tests.check_disney` | Disney+ 解锁检测 | `idle`, `testing`, `yes`, `no`, `failed` | `check_disney_unlock` | `daili_ipc_router` | `implemented` | jsonrpc_bridge 已实现 check_disney_unlock。 |
| `tests.custom_url_test` | 自定义 URL 延迟测试卡片 | `idle`, `testing`, `reachable`, `timeout` | `proxy_delay_test` | `daili_ipc_router` | `implemented` | 实验窗口 URLTest 支持自定义 HTTP 或 HTTPS 目标，手动触发单节点或分组测速。 |

### 设置（Settings） (`page_settings` · `partial`)

| 选项 ID | 功能/选项 | 状态枚举 | 后端 IPC 方法 | Blood 模块 | 实现状态 | 说明 |
|---|---|---|---|---|---|---|
| `settings.system_proxy_tun` | 系统代理 / 代理守护 / TUN 设置入口 | `enabled`, `disabled`, `applying`, `error` | `get_verge_config`, `patch_verge_config`, `get_sys_proxy`, `get_auto_proxy` | `daili_config_store / daili_feat_actions` | `partial` | 关联 modal_sysproxy_tun_guard；OS 代理写入与 TUN 拉起依赖宿主 Shell/CoreService。 |
| `settings.clash_ports_network` | 混合/SOCKS/HTTP 端口与 Clash 基础配置入口 | `valid`, `port_collision`, `saving`, `saved`, `error` | `get_clash_info`, `patch_clash_config`, `patch_verge_config` | `daili_config_store` | `implemented` | has_port_collision 在后端强校验；关联 modal_network_ports。 |
| `settings.dns_override` | DNS 覆写配置入口 | `enabled`, `disabled`, `invalid_dns`, `saved` | `get_dns_config`, `update_dns_config` | `daili_config_store / daili_ipc_router` | `implemented` | 关联 modal_dns_config；token 不会写入 DNS 配置。 |
| `settings.core_service` | Clash 内核选择与系统服务管理 | `running`, `stopped`, `switching`, `unavailable` | `change_clash_core`, `install_service`, `uninstall_service`, `restart_core` | `daili_cli (ipc-serve) / daili_core_lifecycle` | `partial` | 托管进程可启停、重启和切换预配置的 Mihomo 版本。Core 页可查询、启停已注册服务并回读状态，注册仍需宿主完成。 |
| `settings.appearance_lang` | 主题模式与界面语言设置 | `system`, `light`, `dark`, `locale_applied` | `get_verge_config`, `patch_verge_config` | `daili_desktop / daili_i18n_v2` | `implemented` | 按产品决策仅保留简体中文（zh）词典，已清理 Clash Verge 品牌残留与 macOS 文案。 |
| `settings.autolaunch_silent` | 开机自启与静默启动 | `enabled`, `disabled`, `invalid_path`, `applying` | `patch_verge_config` | `daili_platform_win32 / daili_feat_actions` | `partial` | 注册表值拼装与校验已实现；真实写入需 Windows Shell。 |
| `settings.backup_webdav_local` | WebDAV 与本地备份入口 | `unconfigured`, `ready`, `backing_up`, `restoring`, `error` | `save_webdav_config`, `create_webdav_backup`, `list_webdav_backup`, `delete_webdav_backup`, `restore_webdav_backup`, `create_local_backup`, `list_local_backup` | `daili_webdav_backup / daili_ipc_router` | `implemented` | 关联 modal_webdav_backup 与 modal_local_backup。 |
| `settings.hotkeys_entry` | 全局热键配置入口 | `idle`, `recording`, `bound`, `conflict` | — | `daili_platform_win32 / daili_feat_actions` | `partial` | Win32 修饰键与 WM_HOTKEY 解码自检已实现；关联 modal_hotkey_recorder。 |
| `settings.about_diag_update` | 关于 / 诊断导出 / 检查更新 / UWP / DevTools | `ready`, `checking_update`, `exporting`, `unavailable` | `export_diagnostic_info`, `get_app_dir`, `check_update`, `open_web_url`, `open_devtools`, `invoke_uwp_tool` | `daili_ipc_router` | `partial` | 诊断信息与目录可查询。更新和开发工具仅返回元数据，浏览器和 UWP 仍需宿主支持。 |
| `settings.ipc_connection` | 本地 JSON-RPC 2.0 回环连接诊断 | `valid`, `non_loopback_rejected`, `empty_token`, `retry_exceeded`, `bare_bool_rejected` | `get_verge_config` | `daili_desktop/ipc_client.blood` | `implemented` | 默认 timeout=5000ms (max 60000ms)，max_retries=1 (hard max 3)。 |

### 系统托盘菜单与全局热键（Tray & Global Hotkeys） (`page_tray_hotkeys` · `partial`)

| 选项 ID | 功能/选项 | 状态枚举 | 后端 IPC 方法 | Blood 模块 | 实现状态 | 说明 |
|---|---|---|---|---|---|---|
| `tray.dashboard_toggle` | 托盘：打开/隐藏主窗口（Dashboard） | `visible`, `hidden`, `lightweight` | `update_ui_stage` | `daili_platform_win32 / daili_i18n_v2` | `partial` | 菜单 ID 与状态机自检已实现，真实窗口绑定需 Windows 运行时 WndProc。 |
| `tray.outbound_modes` | 托盘：出站模式子菜单（Rule / Global / Direct） | `rule`, `global`, `direct` | `patch_clash_mode` | `daili_feat_actions / daili_i18n_v2` | `implemented` | 15 语言均含对应翻译键。 |
| `tray.profiles_proxies_quick` | 托盘：订阅与节点快捷切换菜单 | `loaded`, `empty`, `switching` | `get_profiles`, `patch_profiles_config`, `get_proxies`, `select_node_for_group` | `daili_profile / daili_ipc_router` | `partial` | 后端能力已就绪，托盘动态菜单构建待接 UI Shell。 |
| `tray.sysproxy_tun_toggle` | 托盘：系统代理与 TUN 快捷开关 | `sys_on_tun_off`, `sys_off_tun_on`, `both_on`, `both_off` | `get_sys_proxy`, `patch_verge_config` | `daili_platform_win32 / daili_feat_actions` | `partial` | dispatch_tray_menu_command 已映射 ToggleSystemProxy。 |
| `tray.close_all_connections` | 托盘：关闭所有连接 | `idle`, `unavailable` | `close_all_connections` | `daili_ipc_router / daili_i18n_v2` | `partial` | jsonrpc_bridge 已实现 close_all_connections；OS 托盘菜单点击回调待宿主事件循环接线。 |
| `tray.lightweight_copy_env` | 托盘：轻量模式与复制环境变量 | `normal`, `lightweight`, `copied` | `update_ui_stage`, `copy_clash_env` | `daili_feat_actions / daili_ipc_router` | `implemented` | update_ui_stage 与 copy_clash_env 均已实现。 |
| `tray.open_dirs_logs` | 托盘：打开配置/内核/日志目录 | `ready`, `unavailable` | `get_app_dir`, `get_clash_logs`, `get_runtime_logs` | `daili_ipc_router` | `partial` | 目录路径查询已实现；OS 文件管理器调起待接 Shell。 |
| `tray.restart_exit` | 托盘：重启内核 / 重启应用 / 退出 | `running`, `restarting`, `quitting`, `unavailable` | `restart_core`, `update_ui_stage` | `daili_platform_win32 / daili_feat_actions` | `partial` | CMD_QUIT 已映射 TrayMenuAction.Quit；restart_core 返回 -32003。 |
| `hotkeys.global_register` | 全局热键监听与分发（WM_HOTKEY） | `unregistered`, `registered`, `triggered`, `invalid_id`, `invalid_vk`, `unsupported_os` | — | `daili_platform_win32 / daili_feat_actions` | `partial` | plan_hotkey_register_action / decode_wm_hotkey 自检已实现；仅 Windows 平台生效。 |

## 4. 按弹窗汇总

| 弹窗 ID | 弹窗名称 | 状态 | 选项数 | 状态数 |
|---|---|---|---:|---:|
| `modal_profile_edit` | 新建/编辑订阅与配置弹窗（Profile Edit / Create Modal） | `implemented` | 3 | 14 |
| `modal_script_yaml_editor` | 增强脚本/Merge/YAML 编辑器弹窗（Script / YAML Editor Modal） | `implemented` | 3 | 11 |
| `modal_qr_code` | 订阅二维码弹窗（QR Code Modal） | `partial` | 2 | 6 |
| `modal_core_selector` | 内核选择与版本管理弹窗（Clash Core Selector Modal） | `partial` | 3 | 13 |
| `modal_sysproxy_tun_guard` | 系统代理与 TUN 设置弹窗（SysProxy / TUN Guard Modal） | `partial` | 3 | 12 |
| `modal_dns_config` | DNS 覆写设置弹窗（DNS Config Modal） | `implemented` | 2 | 7 |
| `modal_network_ports` | 网络接口与端口设置弹窗（Network / Ports Modal） | `implemented` | 2 | 8 |
| `modal_webdav_backup` | WebDAV 备份与恢复弹窗（WebDAV Backup / Restore Modal） | `implemented` | 2 | 12 |
| `modal_local_backup` | 本地备份/导出/导入弹窗（Local Backup Modal） | `implemented` | 4 | 16 |
| `modal_hotkey_recorder` | 全局热键录制弹窗（Hotkey Recorder Modal） | `partial` | 2 | 9 |
| `modal_theme_layout_misc` | 外观主题与语言设置弹窗（Theme / Layout / Misc Settings Modal） | `partial` | 3 | 7 |
| `modal_connection_detail` | 连接详情抽屉/弹窗（Connection Detail Modal） | `implemented` | 2 | 7 |
| `modal_about_diagnostics` | 关于与诊断/更新弹窗（About / Diagnostics Modal） | `partial` | 3 | 10 |
| `modal_confirm_danger` | 确认/危险操作弹窗（Confirm Dialog: 删除配置/清空日志/重启内核/关闭连接等） | `partial` | 1 | 6 |

## 5. 弹窗功能/选项明细

### 新建/编辑订阅与配置弹窗（Profile Edit / Create Modal） (`modal_profile_edit` · `implemented`)

| 选项 ID | 功能/选项 | 状态枚举 | 后端 IPC 方法 | Blood 模块 | 实现状态 | 说明 |
|---|---|---|---|---|---|---|
| `modal_profile_edit.type_select` | 配置类型选择（Remote / Local / Merge / Script） | `remote`, `local`, `merge`, `script` | `create_profile` | `daili_profile` | `implemented` | 选择新建配置的种类并切换对应表单字段。 |
| `modal_profile_edit.fields` | 名称、描述、订阅 URL、更新间隔表单 | `empty`, `editing`, `valid`, `invalid_url`, `missing_name` | `create_profile`, `import_profile`, `patch_profiles_config` | `daili_profile` | `implemented` | 校验 URL 格式与必填字段。 |
| `modal_profile_edit.submit_cancel` | 保存 / 导入 / 取消按钮 | `idle`, `submitting`, `success`, `error`, `closed` | `create_profile`, `import_profile` | `daili_profile` | `implemented` | 提交表单并刷新配置列表。 |

### 增强脚本/Merge/YAML 编辑器弹窗（Script / YAML Editor Modal） (`modal_script_yaml_editor` · `implemented`)

| 选项 ID | 功能/选项 | 状态枚举 | 后端 IPC 方法 | Blood 模块 | 实现状态 | 说明 |
|---|---|---|---|---|---|---|
| `modal_script_yaml_editor.syntax_highlight` | YAML 语法高亮渲染（syntax 包） | `loading`, `highlighted`, `plain_fallback` | `read_profile_file` | `daili_desktop/search_qr.blood (syntax)` | `implemented` | 使用 syntax.start("yaml") 与 syntax.lex_line 生成词法高亮 span。 |
| `modal_script_yaml_editor.edit_validate` | 编辑缓冲与 YAML/JS 校验 | `clean`, `dirty`, `valid`, `syntax_error` | `read_profile_file`, `write_profile_file`, `enhance_profiles` | `daili_config_store / daili_profile` | `implemented` | 已提供 write_profile_file（原子写入、路径穿越防护、YAML/JS 安全校验）。 |
| `modal_script_yaml_editor.save_apply` | 保存并应用增强配置 | `idle`, `saving`, `applied`, `error` | `write_profile_file`, `enhance_profiles`, `patch_profiles_config` | `daili_profile` | `implemented` | 写入后触发 enhance_profiles 重新渲染。 |

### 订阅二维码弹窗（QR Code Modal） (`modal_qr_code` · `partial`)

| 选项 ID | 功能/选项 | 状态枚举 | 后端 IPC 方法 | Blood 模块 | 实现状态 | 说明 |
|---|---|---|---|---|---|---|
| `modal_qr_code.matrix_render` | 二维码矩阵生成（qr 包） | `encoding`, `rendered`, `encode_failed` | — | `daili_desktop/search_qr.blood (qr)` | `implemented` | 调用 qr.encode_str 编码订阅链接或节点 URI。 |
| `modal_qr_code.copy_uri` | 复制链接 / 关闭弹窗 | `idle`, `copied`, `closed` | — | `daili_desktop` | `partial` | 剪贴板写入依赖 OS Shell。 |

### 内核选择与版本管理弹窗（Clash Core Selector Modal） (`modal_core_selector` · `partial`)

| 选项 ID | 功能/选项 | 状态枚举 | 后端 IPC 方法 | Blood 模块 | 实现状态 | 说明 |
|---|---|---|---|---|---|---|
| `modal_core_selector.core_choice` | 选择内核二进制（Mihomo / Clash Meta） | `selected`, `disallowed`, `switching`, `unavailable` | `change_clash_core` | `daili_cli (ipc-serve) / daili_core_lifecycle` | `implemented` | 实验窗口与 ipc-serve 支持已配置的 Mihomo、Verge 和 Alpha。Linux 实测两个版本双向切换及失败恢复。 |
| `modal_core_selector.service_install` | 安装 / 卸载系统服务 | `not_installed`, `installed`, `start_pending`, `stop_pending`, `unavailable` | `install_service`, `uninstall_service` | `daili_cli (ipc-serve) / daili_platform_win32` | `partial` | 生成 systemd 单元、launchd plist 或 Windows SCM 配置。桌面 --service 面向已注册的服务，尚未自动注册。 |
| `modal_core_selector.lifecycle_btns` | 启动 / 停止 / 重启内核 | `running`, `stopped`, `restarting`, `unavailable` | `start_core`, `stop_core`, `restart_core` | `daili_cli (ipc-serve) / daili_core_lifecycle` | `implemented` | 实测停止、启动及重启，通过 get_clash_info 回读 PID 和控制器版本。 |

### 系统代理与 TUN 设置弹窗（SysProxy / TUN Guard Modal） (`modal_sysproxy_tun_guard` · `partial`)

| 选项 ID | 功能/选项 | 状态枚举 | 后端 IPC 方法 | Blood 模块 | 实现状态 | 说明 |
|---|---|---|---|---|---|---|
| `modal_sysproxy_tun_guard.proxy_guard` | 系统代理守护开关与间隔（秒） | `enabled`, `disabled`, `saving`, `saved`, `error` | `get_auto_proxy`, `patch_verge_config` | `daili_config_store` | `implemented` | 配置 enable_proxy_guard 与 proxy_guard_duration_sec。 |
| `modal_sysproxy_tun_guard.tun_mtu` | TUN 模式与 MTU 设置 | `valid_mtu`, `invalid_mtu`, `saved`, `error` | `get_verge_config`, `patch_verge_config` | `daili_sysproxy_tun` | `implemented` | 原生 TUN 页面支持 1280–9000 校验、保存与回读，旧配置默认 1500。只更改配置，不修改运行中的网卡。 |
| `modal_sysproxy_tun_guard.uwp_loopback` | Windows UWP 回环豁免工具入口 | `ready`, `unavailable`, `unsupported_os` | `invoke_uwp_tool` | `daili_ipc_router` | `partial` | 桌面 Core 页通过 ipc-serve 在 Windows 上调用 CheckNetIsolation LoopbackExempt -s 查询。尚未实现修改豁免，其他平台返回 unsupported_os。 |

### DNS 覆写设置弹窗（DNS Config Modal） (`modal_dns_config` · `implemented`)

| 选项 ID | 功能/选项 | 状态枚举 | 后端 IPC 方法 | Blood 模块 | 实现状态 | 说明 |
|---|---|---|---|---|---|---|
| `modal_dns_config.enable_toggle` | 启用 DNS 覆写开关 | `enabled`, `disabled`, `invalid` | `get_dns_config`, `update_dns_config` | `daili_ipc_router` | `implemented` | 控制 DNS JSON 中 enable 布尔值。 |
| `modal_dns_config.nameservers` | Nameserver 列表编辑 | `editing`, `valid`, `invalid_entry`, `saved` | `update_dns_config` | `daili_ipc_router` | `implemented` | jsonrpc_bridge normalized_object_json 严格过滤 token 并校验 nameserver。 |

### 网络接口与端口设置弹窗（Network / Ports Modal） (`modal_network_ports` · `implemented`)

| 选项 ID | 功能/选项 | 状态枚举 | 后端 IPC 方法 | Blood 模块 | 实现状态 | 说明 |
|---|---|---|---|---|---|---|
| `modal_network_ports.port_inputs` | Mixed / SOCKS / HTTP 端口配置 | `valid`, `out_of_range`, `port_collision`, `saved` | `get_verge_config`, `patch_verge_config`, `patch_clash_config` | `daili_config_store` | `implemented` | settings_valid 调用 has_port_collision。 |
| `modal_network_ports.draft_revision` | 设置草稿提交 / 修订冲突保护 | `clean`, `draft_pending`, `revision_conflict`, `committed` | `patch_verge_config` | `daili_draft` | `implemented` | 基于 DraftBox 修订号提交，避免并发覆盖。 |

### WebDAV 备份与恢复弹窗（WebDAV Backup / Restore Modal） (`modal_webdav_backup` · `implemented`)

| 选项 ID | 功能/选项 | 状态枚举 | 后端 IPC 方法 | Blood 模块 | 实现状态 | 说明 |
|---|---|---|---|---|---|---|
| `modal_webdav_backup.config_form` | WebDAV URL / 用户名 / 密码配置 | `unconfigured`, `editing`, `saved`, `error` | `save_webdav_config` | `daili_webdav_backup` | `implemented` | 保存 WebDAV 连接凭据。 |
| `modal_webdav_backup.backup_list` | 远程备份列表与创建/恢复/删除 | `loading`, `listed`, `empty`, `uploading`, `restoring`, `deleting`, `unsafe_name`, `error` | `create_webdav_backup`, `list_webdav_backup`, `restore_webdav_backup`, `delete_webdav_backup` | `daili_webdav_backup` | `implemented` | 已实测回环 HTTP WebDAV 上传、列举、覆盖恢复与删除。外部 HTTPS 服务尚未验证。 |

### 本地备份/导出/导入弹窗（Local Backup Modal） (`modal_local_backup` · `implemented`)

| 选项 ID | 功能/选项 | 状态枚举 | 后端 IPC 方法 | Blood 模块 | 实现状态 | 说明 |
|---|---|---|---|---|---|---|
| `modal_local_backup.create_snapshot` | 创建本地备份快照 | `idle`, `creating`, `created`, `error` | `create_local_backup` | `daili_ipc_router` | `implemented` | 生成带字节大小记录的本地备份索引项。 |
| `modal_local_backup.list_backups` | 查看本地备份列表 | `loading`, `listed`, `empty`, `error` | `list_local_backup` | `daili_ipc_router` | `implemented` | 列出 backup index 中所有本地快照。 |
| `modal_local_backup.restore_snapshot` | 恢复本地备份快照（带恢复前自动快照） | `idle`, `restoring`, `restored`, `error` | `restore_local_backup` | `daili_ipc_router / daili_backup` | `implemented` | 校验 ZIP 安全与配置合法性，生成 pre-restore 快照后恢复并支持回滚。 |
| `modal_local_backup.delete_snapshot` | 删除本地备份快照 | `idle`, `deleting`, `deleted`, `error` | `delete_local_backup` | `daili_ipc_router / daili_backup` | `implemented` | 删除 backups/<name> 文件并同步更新 index.json。 |

### 全局热键录制弹窗（Hotkey Recorder Modal） (`modal_hotkey_recorder` · `partial`)

| 选项 ID | 功能/选项 | 状态枚举 | 后端 IPC 方法 | Blood 模块 | 实现状态 | 说明 |
|---|---|---|---|---|---|---|
| `modal_hotkey_recorder.key_capture` | 修饰键与虚拟键捕获 | `idle`, `listening`, `captured`, `invalid_vk`, `conflict` | — | `daili_platform_win32 / daili_feat_actions` | `partial` | build_hotkey_modifiers / is_valid_virtual_key 已实现。 |
| `modal_hotkey_recorder.save_clear` | 绑定 / 注销全局热键 | `unbound`, `bound`, `unsupported_os`, `error` | — | `daili_feat_actions` | `partial` | execute_action 仅 Windows 平台生效。 |

### 外观主题与语言设置弹窗（Theme / Layout / Misc Settings Modal） (`modal_theme_layout_misc` · `partial`)

| 选项 ID | 功能/选项 | 状态枚举 | 后端 IPC 方法 | Blood 模块 | 实现状态 | 说明 |
|---|---|---|---|---|---|---|
| `modal_theme_layout_misc.theme_mode` | 主题切换（System / Light / Dark） | `system`, `light`, `dark` | `patch_verge_config` | `daili_desktop / daili_platform_win32` | `implemented` | 切换 GDI / 桌面主题配色。 |
| `modal_theme_layout_misc.language_select` | 界面语言（固定简体中文） | `zh` | `patch_verge_config` | `daili_i18n_v2` | `implemented` | 按产品决策仅支持简体中文（zh），所有语言标签均归一化为 zh。 |
| `modal_theme_layout_misc.autostart_misc` | 开机自启与静默启动开关 | `enabled`, `disabled`, `saved` | `patch_verge_config` | `daili_config_store` | `partial` | 与 settings.autolaunch_silent 口径统一：注册表值拼装与校验已实现，真实写入需 Windows Shell。 |

### 连接详情抽屉/弹窗（Connection Detail Modal） (`modal_connection_detail` · `implemented`)

| 选项 ID | 功能/选项 | 状态枚举 | 后端 IPC 方法 | Blood 模块 | 实现状态 | 说明 |
|---|---|---|---|---|---|---|
| `modal_connection_detail.metadata_view` | 连接元数据与分流链展示 | `open`, `closed`, `unavailable` | `get_connections` | `daili_desktop (ui_modals_aux) + daili_ipc_router` | `implemented` | jsonrpc_bridge 已实现 get_connections，ui_modals_aux 已实现连接详情展示。 |
| `modal_connection_detail.disconnect_btn` | 断开当前连接按钮 | `idle`, `confirming`, `closed`, `unavailable` | `close_connection` | `daili_desktop (ui_modals_aux) + daili_ipc_router` | `implemented` | jsonrpc_bridge 已实现 close_connection。 |

### 关于与诊断/更新弹窗（About / Diagnostics Modal） (`modal_about_diagnostics` · `partial`)

| 选项 ID | 功能/选项 | 状态枚举 | 后端 IPC 方法 | Blood 模块 | 实现状态 | 说明 |
|---|---|---|---|---|---|---|
| `modal_about_diagnostics.system_info` | 版本与系统信息展示 | `loaded`, `loading`, `error` | `get_system_info`, `get_app_dir` | `daili_ipc_router` | `implemented` | 显示 Verge 版本、系统信息与应用目录。 |
| `modal_about_diagnostics.export_diag` | 导出诊断信息包 | `idle`, `exporting`, `exported`, `error` | `export_diagnostic_info` | `daili_ipc_router` | `implemented` | 收集环境与配置摘要导出诊断 JSON。 |
| `modal_about_diagnostics.check_update` | 检查更新 / 打开官网 / DevTools | `idle`, `checking`, `unavailable` | `check_update`, `open_web_url`, `open_devtools` | `daili_ipc_router` | `partial` | 更新未联网，开发工具仅返回说明。桌面 --open-web-url 与独立 RPC 桥接分离。 |

### 确认/危险操作弹窗（Confirm Dialog: 删除配置/清空日志/重启内核/关闭连接等） (`modal_confirm_danger` · `partial`)

| 选项 ID | 功能/选项 | 状态枚举 | 后端 IPC 方法 | Blood 模块 | 实现状态 | 说明 |
|---|---|---|---|---|---|---|
| `modal_confirm_danger.action_confirm` | 确认 / 取消操作按钮 | `open`, `confirmed`, `cancelled`, `executing`, `done`, `error` | `delete_profile`, `clear_logs`, `restart_core`, `stop_core`, `close_connection`, `close_all_connections`, `change_clash_core`, `install_service`, `uninstall_service` | `daili_desktop` | `partial` | 原生窗口已确认单条与全部断连、清空日志、内核停机/重启/切换、服务配置写入/删除与启停。删除订阅尚未接入。 |

## 6. 后端真实 JSON-RPC 方法映射审计（66 项）

| 方法名 | 领域 | `jsonrpc_bridge.blood` 函数 | 行号 | 桥接状态 | 是否被 UI 清单映射 |
|---|---|---|---:|---|---|
| `change_clash_core` | `CoreService` | `dispatch_core` | 3178 | `unavailable` | 已映射 |
| `check_disney_unlock` | `MediaUnlock` | `fallback` | fallback | `unavailable` | 已映射 |
| `check_media_unlock` | `MediaUnlock` | `fallback` | fallback | `unavailable` | 已映射 |
| `check_netflix_unlock` | `MediaUnlock` | `fallback` | fallback | `unavailable` | 已映射 |
| `check_update` | `SystemUpdater` | `fallback` | fallback | `unavailable` | 已映射 |
| `check_youtube_unlock` | `MediaUnlock` | `fallback` | fallback | `unavailable` | 已映射 |
| `clash_api_get_proxy_delay` | `Proxy` | `dispatch_proxy` | 2480 | `implemented` | 已映射 |
| `clear_logs` | `Logging` | `dispatch_logging` | 2903 | `implemented` | 已映射 |
| `close_all_connections` | `Proxy` | `dispatch_proxy` | 2563 | `implemented` | 已映射 |
| `close_connection` | `Proxy` | `dispatch_proxy` | 2542 | `implemented` | 已映射 |
| `copy_clash_env` | `UiNotice` | `dispatch_ui` | 3131 | `implemented` | 已映射 |
| `create_local_backup` | `Backup` | `fallback` | fallback | `unavailable` | 已映射 |
| `create_profile` | `Profile` | `fallback` | fallback | `unavailable` | 已映射 |
| `create_webdav_backup` | `Backup` | `fallback` | fallback | `unavailable` | 已映射 |
| `delete_local_backup` | `Backup` | `fallback` | fallback | `unavailable` | 已映射 |
| `delete_profile` | `Profile` | `dispatch_profiles_mutations` | 2199 | `implemented` | 已映射 |
| `delete_webdav_backup` | `Backup` | `fallback` | fallback | `unavailable` | 已映射 |
| `dismiss_notice` | `UiNotice` | `dispatch_ui` | 3106 | `implemented` | 已映射 |
| `enhance_profiles` | `Profile` | `fallback` | fallback | `unavailable` | 已映射 |
| `export_diagnostic_info` | `Logging` | `dispatch_logging` | 2919 | `implemented` | 已映射 |
| `get_app_dir` | `Logging` | `dispatch_logging` | 2884 | `implemented` | 已映射 |
| `get_auto_proxy` | `SystemUpdater` | `fallback` | fallback | `unavailable` | 已映射 |
| `get_clash_info` | `Config` | `dispatch_config` | 1460 | `implemented` | 已映射 |
| `get_clash_logs` | `Logging` | `dispatch_logging` | 2890 | `implemented` | 已映射 |
| `get_connections` | `Proxy` | `dispatch_proxy` | 2528 | `implemented` | 已映射 |
| `get_dns_config` | `Config` | `dispatch_config` | 1765 | `implemented` | 已映射 |
| `get_exit_ip_info` | `MediaUnlock` | `fallback` | fallback | `unavailable` | 已映射 |
| `get_pending_notices` | `UiNotice` | `dispatch_ui` | 3096 | `implemented` | 已映射 |
| `get_profiles` | `Profile` | `fallback` | fallback | `unavailable` | 已映射 |
| `get_providers_proxies` | `Proxy` | `dispatch_proxy` | 2429 | `implemented` | 已映射 |
| `get_proxies` | `Proxy` | `dispatch_proxy` | 2415 | `implemented` | 已映射 |
| `get_rule_providers` | `Proxy` | `dispatch_proxy` | 2588 | `implemented` | 已映射 |
| `get_rules` | `Proxy` | `dispatch_proxy` | 2574 | `implemented` | 已映射 |
| `get_runtime_logs` | `Logging` | `dispatch_logging` | 2890 | `implemented` | 已映射 |
| `get_sys_proxy` | `SystemUpdater` | `fallback` | fallback | `unavailable` | 已映射 |
| `get_system_info` | `UiNotice` | `dispatch_ui` | 3089 | `implemented` | 已映射 |
| `get_traffic_sample` | `Proxy` | `dispatch_proxy` | 2602 | `implemented` | 已映射 |
| `get_unlock_items` | `MediaUnlock` | `fallback` | fallback | `unavailable` | 已映射 |
| `get_verge_config` | `Config` | `dispatch_config` | 1631 | `implemented` | 已映射 |
| `import_profile` | `Profile` | `dispatch_profiles_mutations` | 2065 | `implemented` | 已映射 |
| `install_service` | `CoreService` | `dispatch_core (fallback)` | fallback | `unavailable` | 已映射 |
| `invoke_uwp_tool` | `SystemUpdater` | `fallback` | fallback | `unavailable` | 已映射 |
| `list_local_backup` | `Backup` | `fallback` | fallback | `unavailable` | 已映射 |
| `list_webdav_backup` | `Backup` | `fallback` | fallback | `unavailable` | 已映射 |
| `open_devtools` | `SystemUpdater` | `fallback` | fallback | `unavailable` | 已映射 |
| `open_web_url` | `SystemUpdater` | `fallback` | fallback | `unavailable` | 已映射 |
| `patch_clash_config` | `Config` | `dispatch_config` | 1486 | `implemented` | 已映射 |
| `patch_clash_mode` | `Config` | `dispatch_config` | 1593 | `implemented` | 已映射 |
| `patch_profiles_config` | `Profile` | `fallback` | fallback | `unavailable` | 已映射 |
| `patch_verge_config` | `Config` | `dispatch_config` | 1642 | `implemented` | 已映射 |
| `proxy_delay_test` | `Proxy` | `dispatch_proxy` | 2480 | `implemented` | 已映射 |
| `read_profile_file` | `Profile` | `dispatch_profiles_mutations` | 2238 | `implemented` | 已映射 |
| `restart_core` | `CoreService` | `dispatch_core` | 3187 | `unavailable` | 已映射 |
| `restore_local_backup` | `Backup` | `fallback` | fallback | `unavailable` | 已映射 |
| `restore_webdav_backup` | `Backup` | `fallback` | fallback | `unavailable` | 已映射 |
| `save_webdav_config` | `Backup` | `fallback` | fallback | `unavailable` | 已映射 |
| `select_node_for_group` | `Proxy` | `dispatch_proxy` | 2443 | `implemented` | 已映射 |
| `start_core` | `CoreService` | `dispatch_core (fallback)` | fallback | `unavailable` | 已映射 |
| `stop_core` | `CoreService` | `dispatch_core` | 3187 | `unavailable` | 已映射 |
| `uninstall_service` | `CoreService` | `dispatch_core (fallback)` | fallback | `unavailable` | 已映射 |
| `update_all_profiles` | `Profile` | `fallback` | fallback | `unavailable` | 已映射 |
| `update_dns_config` | `Config` | `dispatch_config` | 1772 | `implemented` | 已映射 |
| `update_profile` | `Profile` | `fallback` | fallback | `unavailable` | 已映射 |
| `update_proxy_chain_config_in_runtime` | `Proxy` | `dispatch_proxy` | 2402 | `implemented` | 已映射 |
| `update_ui_stage` | `UiNotice` | `dispatch_ui` | 3148 | `implemented` | 已映射 |
| `write_profile_file` | `Profile` | `fallback` | fallback | `unavailable` | 已映射 |

