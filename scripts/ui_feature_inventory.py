#!/usr/bin/env python3
"""Executable page, modal, option, state, and IPC coverage inventory for daili-blood desktop UI.

Aligns Clash Verge Rev desktop capabilities with real backend routes and modules
inspected read-only from the configured daili-blood repository root.
"""

from __future__ import annotations

import argparse
import json
import os
import pathlib
import re
import sys
from collections import Counter
from typing import Any

DEFAULT_REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent / "daili-blood"

VALID_STATUSES = {"implemented", "partial", "planned"}
VALID_BRIDGE_STATUSES = {"implemented", "unavailable", "not_implemented"}


class InventoryCheckError(RuntimeError):
    """Raised when one or more inventory consistency gate checks fail."""

    def __init__(self, errors: list[str]) -> None:
        self.errors = errors
        super().__init__(f"{len(errors)} inventory check(s) failed")


def resolve_repo_root(cli_repo_root: str | None = None) -> pathlib.Path:
    if cli_repo_root:
        return pathlib.Path(cli_repo_root).expanduser().resolve()
    env_root = os.environ.get("DAILI_BLOOD_ROOT")
    if env_root:
        return pathlib.Path(env_root).expanduser().resolve()
    return DEFAULT_REPO_ROOT


def repo_paths(repo_root: pathlib.Path) -> dict[str, pathlib.Path]:
    return {
        "ipc_router": repo_root / "core/ipc-router/src/ipc_router.blood",
        "jsonrpc_bridge": repo_root / "core/ipc-router/src/jsonrpc_bridge.blood",
        "feat_actions": repo_root / "core/feat-actions/src/feat_actions.blood",
        "locales": repo_root / "core/i18n-v2/src/locales.blood",
        "desktop_main": repo_root / "ui/desktop/src/main.blood",
    }


def opt(
    opt_id: str,
    name: str,
    description: str,
    states: list[str],
    backend_ipc: list[str],
    blood_module: str,
    status: str,
    notes: str = "",
) -> dict[str, Any]:
    return {
        "id": opt_id,
        "name": name,
        "description": description,
        "states": states,
        "backend_ipc": backend_ipc,
        "blood_module": blood_module,
        "status": status,
        "notes": notes,
    }


PAGES: list[dict[str, Any]] = [
    {
        "id": "page_home",
        "key": "home",
        "name": "首页 / 概览（Home / Dashboard）",
        "in_desktop_page_enum": True,
        "status": "partial",
        "options": [
            opt(
                "home.mode_switch",
                "出站模式切换（Rule / Global / Direct）",
                "顶部快捷切换 Clash 出站模式并持久化 active_mode。",
                ["rule", "global", "direct", "switching", "error"],
                ["patch_clash_mode", "get_clash_info"],
                "daili_feat_actions / daili_desktop",
                "implemented",
                "main.blood 支持 set_mode；jsonrpc_bridge 已实现 patch_clash_mode。",
            ),
            opt(
                "home.sysproxy_toggle",
                "系统代理开关卡片",
                "一键开关系统代理并显示监听端口（127.0.0.1:mixed_port）。",
                ["enabled", "disabled", "applying", "guard_stopped", "error"],
                ["get_sys_proxy", "patch_verge_config"],
                "daili_feat_actions / daili_platform_win32",
                "partial",
                "核心状态机与 Win32 plan 已实现；OS 真实代理写入需 Windows Shell 绑定。",
            ),
            opt(
                "home.tun_toggle",
                "TUN 虚拟网卡开关卡片",
                "显示 TUN 启用状态与 MTU 校验结果，切换 TUN 模式。",
                ["enabled", "disabled", "invalid_mtu", "requires_service", "error"],
                ["patch_verge_config", "get_verge_config"],
                "daili_sysproxy_tun / daili_feat_actions",
                "partial",
                "MTU 校验与注入计划已实现；实际网卡拉起依赖 CoreService。",
            ),
            opt(
                "home.traffic_summary",
                "实时上下行速率与流量汇总卡片",
                "展示当前上传/下载速率、总流量与折线趋势。",
                ["streaming", "paused", "zero_idle", "disconnected"],
                ["get_traffic_sample"],
                "daili_ipc_router / daili_desktop",
                "implemented",
                "实验窗口每秒调用 get_traffic_sample，按相邻样本字节差绘制最近 30 个区间。",
            ),
            opt(
                "home.active_profile_card",
                "当前订阅信息卡片",
                "展示激活配置名称、更新时间、剩余流量与快捷更新按钮。",
                ["loaded", "empty", "updating", "expired", "error"],
                ["get_profiles", "enhance_profiles"],
                "daili_profile",
                "implemented",
                "数据来自 get_profiles，增强执行走 enhance_profiles。",
            ),
            opt(
                "home.core_status_card",
                "内核运行状态卡片",
                "展示 Clash/Mihomo 运行状态、内核名称与版本、重启入口。",
                ["running", "stopped", "restarting", "unavailable", "error"],
                ["get_clash_info", "restart_core", "start_core", "stop_core"],
                "daili_core_lifecycle",
                "implemented",
                "实验窗口 Core 视图显示托管进程名称、PID、运行状态和控制器版本。",
            ),
            opt(
                "home.notices_banner",
                "系统通知与警告横幅",
                "展示待处理通知（如代理守护停止、内核冲突）并支持忽略。",
                ["visible", "empty", "dismissing", "error"],
                ["get_pending_notices", "dismiss_notice"],
                "daili_ipc_router",
                "implemented",
                "notices.json 持久化读写已在 jsonrpc_bridge 实现。",
            ),
            opt(
                "home.ip_info_card",
                "出口 IP 与系统信息摘要",
                "展示系统信息、出口 IP 检测与快捷环境复制入口。",
                ["loaded", "loading", "unavailable"],
                ["get_system_info", "copy_clash_env", "get_exit_ip_info"],
                "daili_ipc_router / daili_media_unlock",
                "implemented",
                "get_system_info、copy_clash_env（支持 PowerShell/CMD/Bash）与 get_exit_ip_info（TLS 1.3 HTTPS 探测）均已实现。",
            ),
            opt(
                "home.dashboard_customization",
                "首页卡片显隐与轻量模式入口",
                "切换进入轻量模式（仅托盘运行）及 UI 阶段状态同步。",
                ["normal", "lightweight", "quitting"],
                ["update_ui_stage"],
                "daili_feat_actions",
                "implemented",
                "update_ui_stage 驱动 AppMode（normal / lightweight / quitting）。",
            ),
        ],
    },
    {
        "id": "page_proxies",
        "key": "proxies",
        "name": "代理（Proxies）",
        "in_desktop_page_enum": True,
        "status": "implemented",
        "options": [
            opt(
                "proxies.group_list",
                "策略组列表与节点网格",
                "展示所有代理策略组（Selector/URLTest/Fallback/LoadBalance）及成员节点。",
                ["loaded", "empty", "loading", "error"],
                ["get_proxies"],
                "daili_desktop / daili_ipc_router",
                "implemented",
                "main.blood DesktopPage.Proxies 为默认首页。",
            ),
            opt(
                "proxies.node_select",
                "节点切换",
                "在指定策略组中选择目标代理节点。",
                ["selected", "switching", "failed"],
                ["select_node_for_group"],
                "daili_ipc_router",
                "implemented",
                "jsonrpc_bridge 已实现 select_node_for_group。",
            ),
            opt(
                "proxies.providers_view",
                "代理集合（Proxy Providers）",
                "展示外部代理集合及节点明细。",
                ["loaded", "empty", "updating", "error"],
                ["get_providers_proxies"],
                "daili_ipc_router",
                "implemented",
                "jsonrpc_bridge 已实现 get_providers_proxies。",
            ),
            opt(
                "proxies.delay_test",
                "节点/分组延迟测速",
                "对单个节点或整个策略组发起 URL 延迟测试。",
                ["idle", "testing", "fast", "medium", "slow", "timeout", "unavailable"],
                ["clash_api_get_proxy_delay", "proxy_delay_test"],
                "daili_ipc_router",
                "implemented",
                "实测 Mihomo 分组并发测速经 Xray 到达回环目标，按节点展示控制器返回的延迟。",
            ),
            opt(
                "proxies.fuzzy_search",
                "节点模糊搜索",
                "按名称模糊匹配过滤节点列表。",
                ["idle", "filtering", "matched", "no_match"],
                [],
                "daili_desktop/search_qr.blood (fuzzy)",
                "implemented",
                "纯本地调用 fuzzy_search_nodes，无需后端 IPC。",
            ),
            opt(
                "proxies.sort_filter",
                "节点排序与状态筛选",
                "按默认/延迟/名称排序，支持隐藏不可用节点。",
                ["default", "by_delay_asc", "by_name_asc", "hide_timeout"],
                [],
                "daili_desktop (ui_page_proxies)",
                "implemented",
                "ui_page_proxies 已实现 SetSortMode (Default / DelayAsc / NameAsc) 与搜索过滤。",
            ),
            opt(
                "proxies.proxy_chain",
                "代理链（链式代理）运行时配置",
                "在运行时更新链式代理节点组合。",
                ["disabled", "active", "updating", "unavailable", "error"],
                ["update_proxy_chain_config_in_runtime"],
                "daili_ipc_router",
                "implemented",
                "jsonrpc_bridge 已实现 update_proxy_chain_config_in_runtime（落盘 proxy_chain.json 并支持控制器重载）。",
            ),
            opt(
                "proxies.node_qr_action",
                "节点二维码分享按钮",
                "从节点卡片打开二维码弹窗分享 URI。",
                ["ready", "encoded", "encode_failed"],
                [],
                "daili_desktop/search_qr.blood (qr)",
                "implemented",
                "本地调用 encode_node_qr_size / qr.encode_str。",
            ),
        ],
    },
    {
        "id": "page_profiles",
        "key": "profiles",
        "name": "订阅 / 配置（Profiles）",
        "in_desktop_page_enum": True,
        "status": "partial",
        "options": [
            opt(
                "profiles.list",
                "订阅/配置卡片列表",
                "列出本地与远程订阅配置，标识当前激活项。",
                ["loaded", "empty", "loading", "corrupted"],
                ["get_profiles"],
                "daili_profile",
                "implemented",
                "main.blood DesktopPage.Profiles 已注册。",
            ),
            opt(
                "profiles.create_import",
                "新建 / URL 导入与更新配置",
                "支持新建空白配置、从订阅 URL/文件导入，以及单条/批量远程订阅拉取更新。",
                ["idle", "creating", "importing", "validating", "success", "error"],
                ["create_profile", "import_profile", "update_profile", "update_all_profiles"],
                "daili_profile / daili_subscription",
                "implemented",
                "jsonrpc_bridge 已实现 create_profile（可选 fetch=true）、import_profile、update_profile 与 update_all_profiles（HTTPS TLS 1.3 + loopback HTTP）。",
            ),
            opt(
                "profiles.activate_switch",
                "激活 / 切换配置",
                "切换当前生效的订阅并触发配置覆写。",
                ["active", "inactive", "switching", "error"],
                ["patch_profiles_config"],
                "daili_profile",
                "implemented",
                "通过 patch_profiles_config 更新 current。",
            ),
            opt(
                "profiles.enhance_merge",
                "应用增强配置（Merge / Script）",
                "合并全局与单配置的覆写/脚本并重新渲染。",
                ["idle", "enhancing", "success", "failed"],
                ["enhance_profiles"],
                "daili_profile / daili_config_render",
                "implemented",
                "jsonrpc_bridge 已实现 enhance_profiles。",
            ),
            opt(
                "profiles.read_edit",
                "查看 / 编辑配置文件内容",
                "读取与原子保存 YAML/Script 文件内容并拉起语法高亮编辑器。",
                ["closed", "loading", "editing", "dirty", "syntax_error", "saved"],
                ["read_profile_file", "write_profile_file", "patch_profiles_config"],
                "daili_profile / daili_desktop/search_qr.blood (syntax)",
                "implemented",
                "read_profile_file、write_profile_file（原子写入+安全校验）与 syntax 高亮均已就绪；实时 UI 联调待实机验收。",
            ),
            opt(
                "profiles.delete",
                "删除配置（二次确认）",
                "删除指定订阅配置并防止误删当前激活项。",
                ["idle", "confirming", "deleting", "deleted", "error"],
                ["delete_profile"],
                "daili_profile",
                "implemented",
                "删除前触发 modal_confirm_danger。",
            ),
            opt(
                "profiles.qr_share",
                "订阅二维码展示",
                "生成并展示订阅链接/节点 URI 的二维码。",
                ["ready", "modal_open", "encode_failed"],
                [],
                "daili_desktop/search_qr.blood (qr)",
                "implemented",
                "调用 modal_qr_code。",
            ),
            opt(
                "profiles.reactivate_update_all",
                "全部更新 / 重新激活订阅",
                "批量刷新所有远程订阅并触发通知。",
                ["idle", "updating_all", "partial_failure", "completed"],
                ["enhance_profiles", "get_profiles"],
                "daili_profile",
                "partial",
                "缺口：暂无独立的 update_all_profiles IPC，需前端循环触发或后续新增。",
            ),
        ],
    },
    {
        "id": "page_connections",
        "key": "connections",
        "name": "连接（Connections）",
        "in_desktop_page_enum": True,
        "status": "implemented",
        "options": [
            opt(
                "connections.table_view",
                "活跃连接列表 / 表格视图",
                "展示目标地址、协议、规则、代理链、上传/下载与时长。",
                ["streaming", "paused", "empty", "disconnected"],
                ["get_connections"],
                "daili_desktop (ui_page_conn_rules) + daili_ipc_router",
                "implemented",
                "实验窗口每秒通过 get_connections 刷新，支持搜索和每页 12 行翻页。",
            ),
            opt(
                "connections.filter_search",
                "连接关键词搜索与状态筛选",
                "按主机、IP、进程名、代理组过滤活跃或已关闭连接。",
                ["all", "active_only", "closed_only", "filtering", "no_match"],
                ["get_connections"],
                "daili_desktop (ui_page_conn_rules + fuzzy)",
                "implemented",
                "已实现连接搜索过滤与状态切换。",
            ),
            opt(
                "connections.pause_resume",
                "暂停 / 恢复实时刷新",
                "冻结当前连接快照以便排查问题。",
                ["live", "paused"],
                [],
                "daili_desktop (ui_page_conn_rules)",
                "implemented",
                "ui_page_conn_rules 已实现 TogglePause 暂停/恢复状态。",
            ),
            opt(
                "connections.close_single",
                "关闭单条连接",
                "断开选中的单条活跃连接。",
                ["idle", "confirming", "closing", "closed", "unavailable"],
                ["close_connection"],
                "daili_ipc_router + daili_desktop",
                "implemented",
                "jsonrpc_bridge 已实现 close_connection（DELETE /connections/:id）。",
            ),
            opt(
                "connections.close_all",
                "关闭全部连接",
                "一键断开当前所有活跃连接（弹出确认）。",
                ["idle", "confirming", "closing", "cleared", "unavailable"],
                ["close_all_connections"],
                "daili_ipc_router + daili_desktop",
                "implemented",
                "实验窗口二次确认后执行 close_all_connections（DELETE /connections）。",
            ),
            opt(
                "connections.open_detail",
                "打开连接详情抽屉",
                "点击任意连接行查看完整元数据与分流链。",
                ["closed", "open"],
                ["get_connections"],
                "daili_desktop (ui_modals_aux)",
                "implemented",
                "已接入 modal_connection_detail。",
            ),
        ],
    },
    {
        "id": "page_rules",
        "key": "rules",
        "name": "规则（Rules）",
        "in_desktop_page_enum": True,
        "status": "implemented",
        "options": [
            opt(
                "rules.list_view",
                "路由规则列表",
                "展示当前生效规则的类型、载荷、目标策略与命中次数。",
                ["loaded", "empty", "loading", "error"],
                ["get_rules"],
                "daili_desktop (ui_page_conn_rules) + daili_ipc_router",
                "implemented",
                "实验窗口通过 get_rules 展示类型、载荷与目标，支持搜索翻页。",
            ),
            opt(
                "rules.providers_view",
                "规则集合（Rule Providers）",
                "展示外部规则集名称、行为模式、条目数与更新时间。",
                ["loaded", "empty", "updating", "error"],
                ["get_rule_providers"],
                "daili_ipc_router + daili_desktop",
                "implemented",
                "实验窗口通过 get_rule_providers 展示名称、行为、条目数和更新时间。",
            ),
            opt(
                "rules.search_filter",
                "规则搜索与类型筛选",
                "按 DOMAIN / IP-CIDR / PROCESS-NAME 等规则类型筛选与模糊搜索。",
                ["all", "domain", "ip_cidr", "process", "geosite", "geoip", "filtering"],
                ["get_rules"],
                "daili_desktop (ui_page_conn_rules + fuzzy)",
                "implemented",
                "已实现本地规则搜索与类型筛选。",
            ),
        ],
    },
    {
        "id": "page_logs",
        "key": "logs",
        "name": "日志（Logs）",
        "in_desktop_page_enum": True,
        "status": "implemented",
        "options": [
            opt(
                "logs.clash_stream",
                "Clash 内核日志视图",
                "展示内核运行日志，支持按级别过滤与自动滚动。",
                ["streaming", "paused", "empty", "loading", "error"],
                ["get_clash_logs"],
                "daili_ipc_router",
                "implemented",
                "托管模式读取内核 stdout 和 stderr，窗口每秒轮询最近 8 KiB，支持暂停和关键字过滤。独立桥接读取文件。",
            ),
            opt(
                "logs.runtime_logs",
                "应用运行时日志视图",
                "切换查看 daili 自身运行时日志。",
                ["loaded", "empty", "loading", "error"],
                ["get_runtime_logs"],
                "daili_ipc_router",
                "implemented",
                "jsonrpc_bridge 已实现 get_runtime_logs。",
            ),
            opt(
                "logs.level_filter",
                "日志级别筛选",
                "按 debug / info / warning / error / silent 过滤日志。",
                ["all", "debug", "info", "warning", "error", "silent"],
                [],
                "daili_desktop (ui_page_logs)",
                "implemented",
                "ui_page_logs 已实现日志级别筛选、搜索、暂停与清空。",
            ),
            opt(
                "logs.clear",
                "清空日志（二次确认）",
                "清空本地日志文件并刷新视图。",
                ["idle", "confirming", "clearing", "cleared", "error"],
                ["clear_logs"],
                "daili_ipc_router",
                "implemented",
                "触发 modal_confirm_danger，确认后调用 clear_logs。",
            ),
            opt(
                "logs.open_dir_export",
                "获取日志目录 / 导出诊断包",
                "查询应用目录并导出诊断信息。",
                ["ready", "exporting", "exported", "error"],
                ["get_app_dir", "export_diagnostic_info"],
                "daili_ipc_router",
                "implemented",
                "get_app_dir 与 export_diagnostic_info 均已实现。",
            ),
        ],
    },
    {
        "id": "page_tests",
        "key": "tests",
        "name": "测试 / 解锁检测（Tests / Media Unlock）",
        "in_desktop_page_enum": True,
        "status": "implemented",
        "options": [
            opt(
                "tests.unlock_items",
                "解锁检测项列表",
                "获取所有预设的流媒体与 AI 服务解锁检测项。",
                ["loaded", "empty", "loading", "error"],
                ["get_unlock_items"],
                "daili_ipc_router",
                "implemented",
                "后端已实现；main.blood DesktopPage 暂未加入 Tests 枚举。",
            ),
            opt(
                "tests.check_all_media",
                "一键全部解锁检测",
                "批量运行所有流媒体解锁探测。",
                ["idle", "testing", "unlocked", "restricted", "failed"],
                ["check_media_unlock"],
                "daili_ipc_router",
                "implemented",
                "jsonrpc_bridge 已实现 check_media_unlock。",
            ),
            opt(
                "tests.check_youtube",
                "YouTube Premium 解锁检测",
                "单项检测 YouTube 区域与 Premium 支持。",
                ["idle", "testing", "yes", "no", "failed"],
                ["check_youtube_unlock"],
                "daili_ipc_router",
                "implemented",
                "jsonrpc_bridge 已实现 check_youtube_unlock。",
            ),
            opt(
                "tests.check_netflix",
                "Netflix 解锁检测",
                "单项检测 Netflix 原创/非原创解锁状态。",
                ["idle", "testing", "yes", "originals_only", "no", "failed"],
                ["check_netflix_unlock"],
                "daili_ipc_router",
                "implemented",
                "jsonrpc_bridge 已实现 check_netflix_unlock。",
            ),
            opt(
                "tests.check_disney",
                "Disney+ 解锁检测",
                "单项检测 Disney+ 解锁区域。",
                ["idle", "testing", "yes", "no", "failed"],
                ["check_disney_unlock"],
                "daili_ipc_router",
                "implemented",
                "jsonrpc_bridge 已实现 check_disney_unlock。",
            ),
            opt(
                "tests.custom_url_test",
                "自定义 URL 延迟测试卡片",
                "类似 Clash Verge Rev 的 Tests 页自定义站点测速。",
                ["idle", "testing", "reachable", "timeout"],
                ["proxy_delay_test"],
                "daili_ipc_router",
                "implemented",
                "实验窗口 URLTest 支持自定义 HTTP 或 HTTPS 目标，手动触发单节点或分组测速。",
            ),
        ],
    },
    {
        "id": "page_settings",
        "key": "settings",
        "name": "设置（Settings）",
        "in_desktop_page_enum": True,
        "status": "partial",
        "options": [
            opt(
                "settings.system_proxy_tun",
                "系统代理 / 代理守护 / TUN 设置入口",
                "开关系统代理、守护进程与 TUN 模式，或打开详设弹窗。",
                ["enabled", "disabled", "applying", "error"],
                ["get_verge_config", "patch_verge_config", "get_sys_proxy", "get_auto_proxy"],
                "daili_config_store / daili_feat_actions",
                "partial",
                "关联 modal_sysproxy_tun_guard；OS 代理写入与 TUN 拉起依赖宿主 Shell/CoreService。",
            ),
            opt(
                "settings.clash_ports_network",
                "混合/SOCKS/HTTP 端口与 Clash 基础配置入口",
                "查看与编辑端口（默认 7897）并校验端口冲突。",
                ["valid", "port_collision", "saving", "saved", "error"],
                ["get_clash_info", "patch_clash_config", "patch_verge_config"],
                "daili_config_store",
                "implemented",
                "has_port_collision 在后端强校验；关联 modal_network_ports。",
            ),
            opt(
                "settings.dns_override",
                "DNS 覆写配置入口",
                "开启或配置 Clash DNS 覆写规则。",
                ["enabled", "disabled", "invalid_dns", "saved"],
                ["get_dns_config", "update_dns_config"],
                "daili_config_store / daili_ipc_router",
                "implemented",
                "关联 modal_dns_config；token 不会写入 DNS 配置。",
            ),
            opt(
                "settings.core_service",
                "Clash 内核选择与系统服务管理",
                "切换内核版本及安装/卸载后台服务。",
                ["running", "stopped", "switching", "unavailable"],
                ["change_clash_core", "install_service", "uninstall_service", "restart_core"],
                "daili_cli (ipc-serve) / daili_core_lifecycle",
                "partial",
                "托管进程可启停、重启和切换预配置的 Mihomo 版本。Core 页可查询、启停已注册服务并回读状态，注册仍需宿主完成。",
            ),
            opt(
                "settings.appearance_lang",
                "主题模式与界面语言设置",
                "切换 System / Light / Dark 主题；界面语言固定为简体中文（zh）。",
                ["system", "light", "dark", "locale_applied"],
                ["get_verge_config", "patch_verge_config"],
                "daili_desktop / daili_i18n_v2",
                "implemented",
                "按产品决策仅保留简体中文（zh）词典，已清理 Clash Verge 品牌残留与 macOS 文案。",
            ),
            opt(
                "settings.autolaunch_silent",
                "开机自启与静默启动",
                "控制 auto_launch 与 silent_start。",
                ["enabled", "disabled", "invalid_path", "applying"],
                ["patch_verge_config"],
                "daili_platform_win32 / daili_feat_actions",
                "partial",
                "注册表值拼装与校验已实现；真实写入需 Windows Shell。",
            ),
            opt(
                "settings.backup_webdav_local",
                "WebDAV 与本地备份入口",
                "配置 WebDAV 或执行本地快照备份与恢复。",
                ["unconfigured", "ready", "backing_up", "restoring", "error"],
                [
                    "save_webdav_config",
                    "create_webdav_backup",
                    "list_webdav_backup",
                    "delete_webdav_backup",
                    "restore_webdav_backup",
                    "create_local_backup",
                    "list_local_backup",
                ],
                "daili_webdav_backup / daili_ipc_router",
                "implemented",
                "关联 modal_webdav_backup 与 modal_local_backup。",
            ),
            opt(
                "settings.hotkeys_entry",
                "全局热键配置入口",
                "打开热键录制弹窗绑定快捷键。",
                ["idle", "recording", "bound", "conflict"],
                [],
                "daili_platform_win32 / daili_feat_actions",
                "partial",
                "Win32 修饰键与 WM_HOTKEY 解码自检已实现；关联 modal_hotkey_recorder。",
            ),
            opt(
                "settings.about_diag_update",
                "关于 / 诊断导出 / 检查更新 / UWP / DevTools",
                "打开关于与诊断弹窗，调用系统工具。",
                ["ready", "checking_update", "exporting", "unavailable"],
                ["export_diagnostic_info", "get_app_dir", "check_update", "open_web_url", "open_devtools", "invoke_uwp_tool"],
                "daili_ipc_router",
                "partial",
                "诊断信息与目录可查询。更新和开发工具仅返回元数据，浏览器和 UWP 仍需宿主支持。",
            ),
            opt(
                "settings.ipc_connection",
                "本地 JSON-RPC 2.0 回环连接诊断",
                "验证 127.0.0.1 回环地址、token 鉴权、超时与重试上限。",
                ["valid", "non_loopback_rejected", "empty_token", "retry_exceeded", "bare_bool_rejected"],
                ["get_verge_config"],
                "daili_desktop/ipc_client.blood",
                "implemented",
                "默认 timeout=5000ms (max 60000ms)，max_retries=1 (hard max 3)。",
            ),
        ],
    },
    {
        "id": "page_tray_hotkeys",
        "key": "tray_hotkeys",
        "name": "系统托盘菜单与全局热键（Tray & Global Hotkeys）",
        "in_desktop_page_enum": False,
        "status": "partial",
        "options": [
            opt(
                "tray.dashboard_toggle",
                "托盘：打开/隐藏主窗口（Dashboard）",
                "对应 i18n tray.dashboard 与 CMD_TOGGLE_DASHBOARD。",
                ["visible", "hidden", "lightweight"],
                ["update_ui_stage"],
                "daili_platform_win32 / daili_i18n_v2",
                "partial",
                "菜单 ID 与状态机自检已实现，真实窗口绑定需 Windows 运行时 WndProc。",
            ),
            opt(
                "tray.outbound_modes",
                "托盘：出站模式子菜单（Rule / Global / Direct）",
                "对应 tray.outboundModes / ruleMode / globalMode / directMode。",
                ["rule", "global", "direct"],
                ["patch_clash_mode"],
                "daili_feat_actions / daili_i18n_v2",
                "implemented",
                "15 语言均含对应翻译键。",
            ),
            opt(
                "tray.profiles_proxies_quick",
                "托盘：订阅与节点快捷切换菜单",
                "对应 tray.profiles 与 tray.proxies。",
                ["loaded", "empty", "switching"],
                ["get_profiles", "patch_profiles_config", "get_proxies", "select_node_for_group"],
                "daili_profile / daili_ipc_router",
                "partial",
                "后端能力已就绪，托盘动态菜单构建待接 UI Shell。",
            ),
            opt(
                "tray.sysproxy_tun_toggle",
                "托盘：系统代理与 TUN 快捷开关",
                "对应 tray.systemProxy、tray.tunMode 与 tooltip 状态文案。",
                ["sys_on_tun_off", "sys_off_tun_on", "both_on", "both_off"],
                ["get_sys_proxy", "patch_verge_config"],
                "daili_platform_win32 / daili_feat_actions",
                "partial",
                "dispatch_tray_menu_command 已映射 ToggleSystemProxy。",
            ),
            opt(
                "tray.close_all_connections",
                "托盘：关闭所有连接",
                "对应 tray.closeAllConnections。",
                ["idle", "unavailable"],
                ["close_all_connections"],
                "daili_ipc_router / daili_i18n_v2",
                "partial",
                "jsonrpc_bridge 已实现 close_all_connections；OS 托盘菜单点击回调待宿主事件循环接线。",
            ),
            opt(
                "tray.lightweight_copy_env",
                "托盘：轻量模式与复制环境变量",
                "对应 tray.lightweightMode 与 tray.copyEnv。",
                ["normal", "lightweight", "copied"],
                ["update_ui_stage", "copy_clash_env"],
                "daili_feat_actions / daili_ipc_router",
                "implemented",
                "update_ui_stage 与 copy_clash_env 均已实现。",
            ),
            opt(
                "tray.open_dirs_logs",
                "托盘：打开配置/内核/日志目录",
                "对应 tray.confDir / coreDir / logsDir / openDir / appLog / coreLog。",
                ["ready", "unavailable"],
                ["get_app_dir", "get_clash_logs", "get_runtime_logs"],
                "daili_ipc_router",
                "partial",
                "目录路径查询已实现；OS 文件管理器调起待接 Shell。",
            ),
            opt(
                "tray.restart_exit",
                "托盘：重启内核 / 重启应用 / 退出",
                "对应 tray.restartClash / restartApp / exit。",
                ["running", "restarting", "quitting", "unavailable"],
                ["restart_core", "update_ui_stage"],
                "daili_platform_win32 / daili_feat_actions",
                "partial",
                "CMD_QUIT 已映射 TrayMenuAction.Quit；restart_core 返回 -32003。",
            ),
            opt(
                "hotkeys.global_register",
                "全局热键监听与分发（WM_HOTKEY）",
                "支持 Ctrl/Alt/Shift/Win/NoRepeat 组合键注册、注销与事件解码。",
                ["unregistered", "registered", "triggered", "invalid_id", "invalid_vk", "unsupported_os"],
                [],
                "daili_platform_win32 / daili_feat_actions",
                "partial",
                "plan_hotkey_register_action / decode_wm_hotkey 自检已实现；仅 Windows 平台生效。",
            ),
        ],
    },
]

MODALS: list[dict[str, Any]] = [
    {
        "id": "modal_profile_edit",
        "name": "新建/编辑订阅与配置弹窗（Profile Edit / Create Modal）",
        "status": "implemented",
        "options": [
            opt(
                "modal_profile_edit.type_select",
                "配置类型选择（Remote / Local / Merge / Script）",
                "选择新建配置的种类并切换对应表单字段。",
                ["remote", "local", "merge", "script"],
                ["create_profile"],
                "daili_profile",
                "implemented",
            ),
            opt(
                "modal_profile_edit.fields",
                "名称、描述、订阅 URL、更新间隔表单",
                "校验 URL 格式与必填字段。",
                ["empty", "editing", "valid", "invalid_url", "missing_name"],
                ["create_profile", "import_profile", "patch_profiles_config"],
                "daili_profile",
                "implemented",
            ),
            opt(
                "modal_profile_edit.submit_cancel",
                "保存 / 导入 / 取消按钮",
                "提交表单并刷新配置列表。",
                ["idle", "submitting", "success", "error", "closed"],
                ["create_profile", "import_profile"],
                "daili_profile",
                "implemented",
            ),
        ],
    },
    {
        "id": "modal_script_yaml_editor",
        "name": "增强脚本/Merge/YAML 编辑器弹窗（Script / YAML Editor Modal）",
        "status": "implemented",
        "options": [
            opt(
                "modal_script_yaml_editor.syntax_highlight",
                "YAML 语法高亮渲染（syntax 包）",
                "使用 syntax.start(\"yaml\") 与 syntax.lex_line 生成词法高亮 span。",
                ["loading", "highlighted", "plain_fallback"],
                ["read_profile_file"],
                "daili_desktop/search_qr.blood (syntax)",
                "implemented",
            ),
            opt(
                "modal_script_yaml_editor.edit_validate",
                "编辑缓冲与 YAML/JS 校验",
                "跟踪 dirty 状态与基础语法错误提示，支持原子写入校验。",
                ["clean", "dirty", "valid", "syntax_error"],
                ["read_profile_file", "write_profile_file", "enhance_profiles"],
                "daili_config_store / daili_profile",
                "implemented",
                "已提供 write_profile_file（原子写入、路径穿越防护、YAML/JS 安全校验）。",
            ),
            opt(
                "modal_script_yaml_editor.save_apply",
                "保存并应用增强配置",
                "写入后触发 enhance_profiles 重新渲染。",
                ["idle", "saving", "applied", "error"],
                ["write_profile_file", "enhance_profiles", "patch_profiles_config"],
                "daili_profile",
                "implemented",
            ),
        ],
    },
    {
        "id": "modal_qr_code",
        "name": "订阅二维码弹窗（QR Code Modal）",
        "status": "partial",
        "options": [
            opt(
                "modal_qr_code.matrix_render",
                "二维码矩阵生成（qr 包）",
                "调用 qr.encode_str 编码订阅链接或节点 URI。",
                ["encoding", "rendered", "encode_failed"],
                [],
                "daili_desktop/search_qr.blood (qr)",
                "implemented",
            ),
            opt(
                "modal_qr_code.copy_uri",
                "复制链接 / 关闭弹窗",
                "将原始 URI 复制到剪贴板并关闭窗口。",
                ["idle", "copied", "closed"],
                [],
                "daili_desktop",
                "partial",
                "剪贴板写入依赖 OS Shell。",
            ),
        ],
    },
    {
        "id": "modal_core_selector",
        "name": "内核选择与版本管理弹窗（Clash Core Selector Modal）",
        "status": "partial",
        "options": [
            opt(
                "modal_core_selector.core_choice",
                "选择内核二进制（Mihomo / Clash Meta）",
                "选择宿主预先配置的 Mihomo 版本，启动后检查控制器并在失败时尝试回退。",
                ["selected", "disallowed", "switching", "unavailable"],
                ["change_clash_core"],
                "daili_cli (ipc-serve) / daili_core_lifecycle",
                "implemented",
                "实验窗口与 ipc-serve 支持已配置的 Mihomo、Verge 和 Alpha。Linux 实测两个版本双向切换及失败恢复。",
            ),
            opt(
                "modal_core_selector.service_install",
                "安装 / 卸载系统服务",
                "请求管理员权限安装或卸载后台服务。",
                ["not_installed", "installed", "start_pending", "stop_pending", "unavailable"],
                ["install_service", "uninstall_service"],
                "daili_cli (ipc-serve) / daili_platform_win32",
                "partial",
                "生成 systemd 单元、launchd plist 或 Windows SCM 配置。桌面 --service 面向已注册的服务，尚未自动注册。",
            ),
            opt(
                "modal_core_selector.lifecycle_btns",
                "启动 / 停止 / 重启内核",
                "控制受管内核进程生命周期。",
                ["running", "stopped", "restarting", "unavailable"],
                ["start_core", "stop_core", "restart_core"],
                "daili_cli (ipc-serve) / daili_core_lifecycle",
                "implemented",
                "实测停止、启动及重启，通过 get_clash_info 回读 PID 和控制器版本。",
            ),
        ],
    },
    {
        "id": "modal_sysproxy_tun_guard",
        "name": "系统代理与 TUN 设置弹窗（SysProxy / TUN Guard Modal）",
        "status": "partial",
        "options": [
            opt(
                "modal_sysproxy_tun_guard.proxy_guard",
                "系统代理守护开关与间隔（秒）",
                "配置 enable_proxy_guard 与 proxy_guard_duration_sec。",
                ["enabled", "disabled", "saving", "saved", "error"],
                ["get_auto_proxy", "patch_verge_config"],
                "daili_config_store",
                "implemented",
            ),
            opt(
                "modal_sysproxy_tun_guard.tun_mtu",
                "TUN 模式与 MTU 设置",
                "校验并配置 TUN MTU（默认 1500）。",
                ["valid_mtu", "invalid_mtu", "saved", "error"],
                ["get_verge_config", "patch_verge_config"],
                "daili_sysproxy_tun",
                "implemented",
                "原生 TUN 页面支持 1280–9000 校验、保存与回读，旧配置默认 1500。只更改配置，不修改运行中的网卡。",
            ),
            opt(
                "modal_sysproxy_tun_guard.uwp_loopback",
                "Windows UWP 回环豁免工具入口",
                "调起 UWP 工具解除应用回环限制。",
                ["ready", "unavailable", "unsupported_os"],
                ["invoke_uwp_tool"],
                "daili_ipc_router",
                "partial",
                "桌面 Core 页通过 ipc-serve 在 Windows 上调用 CheckNetIsolation LoopbackExempt -s 查询。尚未实现修改豁免，其他平台返回 unsupported_os。",
            ),
        ],
    },
    {
        "id": "modal_dns_config",
        "name": "DNS 覆写设置弹窗（DNS Config Modal）",
        "status": "implemented",
        "options": [
            opt(
                "modal_dns_config.enable_toggle",
                "启用 DNS 覆写开关",
                "控制 DNS JSON 中 enable 布尔值。",
                ["enabled", "disabled", "invalid"],
                ["get_dns_config", "update_dns_config"],
                "daili_ipc_router",
                "implemented",
            ),
            opt(
                "modal_dns_config.nameservers",
                "Nameserver 列表编辑",
                "强校验字符串数组（非空、无控制字节）。",
                ["editing", "valid", "invalid_entry", "saved"],
                ["update_dns_config"],
                "daili_ipc_router",
                "implemented",
                "jsonrpc_bridge normalized_object_json 严格过滤 token 并校验 nameserver。",
            ),
        ],
    },
    {
        "id": "modal_network_ports",
        "name": "网络接口与端口设置弹窗（Network / Ports Modal）",
        "status": "implemented",
        "options": [
            opt(
                "modal_network_ports.port_inputs",
                "Mixed / SOCKS / HTTP 端口配置",
                "设置本地代理监听端口（默认 mixed_port=7897）。",
                ["valid", "out_of_range", "port_collision", "saved"],
                ["get_verge_config", "patch_verge_config", "patch_clash_config"],
                "daili_config_store",
                "implemented",
                "settings_valid 调用 has_port_collision。",
            ),
            opt(
                "modal_network_ports.draft_revision",
                "设置草稿提交 / 修订冲突保护",
                "基于 DraftBox 修订号提交，避免并发覆盖。",
                ["clean", "draft_pending", "revision_conflict", "committed"],
                ["patch_verge_config"],
                "daili_draft",
                "implemented",
            ),
        ],
    },
    {
        "id": "modal_webdav_backup",
        "name": "WebDAV 备份与恢复弹窗（WebDAV Backup / Restore Modal）",
        "status": "implemented",
        "options": [
            opt(
                "modal_webdav_backup.config_form",
                "WebDAV URL / 用户名 / 密码配置",
                "保存 WebDAV 连接凭据。",
                ["unconfigured", "editing", "saved", "error"],
                ["save_webdav_config"],
                "daili_webdav_backup",
                "implemented",
            ),
            opt(
                "modal_webdav_backup.backup_list",
                "远程备份列表与创建/恢复/删除",
                "执行 WebDAV 备份增删查与恢复（校验文件名安全）。",
                ["loading", "listed", "empty", "uploading", "restoring", "deleting", "unsafe_name", "error"],
                ["create_webdav_backup", "list_webdav_backup", "restore_webdav_backup", "delete_webdav_backup"],
                "daili_webdav_backup",
                "implemented",
                "已实测回环 HTTP WebDAV 上传、列举、覆盖恢复与删除。外部 HTTPS 服务尚未验证。",
            ),
        ],
    },
    {
        "id": "modal_local_backup",
        "name": "本地备份/导出/导入弹窗（Local Backup Modal）",
        "status": "implemented",
        "options": [
            opt(
                "modal_local_backup.create_snapshot",
                "创建本地备份快照",
                "生成带字节大小记录的本地备份索引项。",
                ["idle", "creating", "created", "error"],
                ["create_local_backup"],
                "daili_ipc_router",
                "implemented",
            ),
            opt(
                "modal_local_backup.list_backups",
                "查看本地备份列表",
                "列出 backup index 中所有本地快照。",
                ["loading", "listed", "empty", "error"],
                ["list_local_backup"],
                "daili_ipc_router",
                "implemented",
            ),
            opt(
                "modal_local_backup.restore_snapshot",
                "恢复本地备份快照（带恢复前自动快照）",
                "校验 ZIP 安全与配置合法性，生成 pre-restore 快照后恢复并支持回滚。",
                ["idle", "restoring", "restored", "error"],
                ["restore_local_backup"],
                "daili_ipc_router / daili_backup",
                "implemented",
            ),
            opt(
                "modal_local_backup.delete_snapshot",
                "删除本地备份快照",
                "删除 backups/<name> 文件并同步更新 index.json。",
                ["idle", "deleting", "deleted", "error"],
                ["delete_local_backup"],
                "daili_ipc_router / daili_backup",
                "implemented",
            ),
        ],
    },
    {
        "id": "modal_hotkey_recorder",
        "name": "全局热键录制弹窗（Hotkey Recorder Modal）",
        "status": "partial",
        "options": [
            opt(
                "modal_hotkey_recorder.key_capture",
                "修饰键与虚拟键捕获",
                "录制 Ctrl / Alt / Shift / Win / NoRepeat + VK。",
                ["idle", "listening", "captured", "invalid_vk", "conflict"],
                [],
                "daili_platform_win32 / daili_feat_actions",
                "partial",
                "build_hotkey_modifiers / is_valid_virtual_key 已实现。",
            ),
            opt(
                "modal_hotkey_recorder.save_clear",
                "绑定 / 注销全局热键",
                "执行 HotkeyRegister / HotkeyUnregister ActionPlan。",
                ["unbound", "bound", "unsupported_os", "error"],
                [],
                "daili_feat_actions",
                "partial",
                "execute_action 仅 Windows 平台生效。",
            ),
        ],
    },
    {
        "id": "modal_theme_layout_misc",
        "name": "外观主题与语言设置弹窗（Theme / Layout / Misc Settings Modal）",
        "status": "partial",
        "options": [
            opt(
                "modal_theme_layout_misc.theme_mode",
                "主题切换（System / Light / Dark）",
                "切换 GDI / 桌面主题配色。",
                ["system", "light", "dark"],
                ["patch_verge_config"],
                "daili_desktop / daili_platform_win32",
                "implemented",
            ),
            opt(
                "modal_theme_layout_misc.language_select",
                "界面语言（固定简体中文）",
                "按产品决策仅支持简体中文（zh），所有语言标签均归一化为 zh。",
                ["zh"],
                ["patch_verge_config"],
                "daili_i18n_v2",
                "implemented",
            ),
            opt(
                "modal_theme_layout_misc.autostart_misc",
                "开机自启与静默启动开关",
                "切换 auto_launch 与 silent_start。",
                ["enabled", "disabled", "saved"],
                ["patch_verge_config"],
                "daili_config_store",
                "partial",
                "与 settings.autolaunch_silent 口径统一：注册表值拼装与校验已实现，真实写入需 Windows Shell。",
            ),
        ],
    },
    {
        "id": "modal_connection_detail",
        "name": "连接详情抽屉/弹窗（Connection Detail Modal）",
        "status": "implemented",
        "options": [
            opt(
                "modal_connection_detail.metadata_view",
                "连接元数据与分流链展示",
                "展示目标 Host、源/目 IP、协议、匹配规则、代理链、上传/下载。",
                ["open", "closed", "unavailable"],
                ["get_connections"],
                "daili_desktop (ui_modals_aux) + daili_ipc_router",
                "implemented",
                "jsonrpc_bridge 已实现 get_connections，ui_modals_aux 已实现连接详情展示。",
            ),
            opt(
                "modal_connection_detail.disconnect_btn",
                "断开当前连接按钮",
                "在详情抽屉内快速关闭该连接。",
                ["idle", "confirming", "closed", "unavailable"],
                ["close_connection"],
                "daili_desktop (ui_modals_aux) + daili_ipc_router",
                "implemented",
                "jsonrpc_bridge 已实现 close_connection。",
            ),
        ],
    },
    {
        "id": "modal_about_diagnostics",
        "name": "关于与诊断/更新弹窗（About / Diagnostics Modal）",
        "status": "partial",
        "options": [
            opt(
                "modal_about_diagnostics.system_info",
                "版本与系统信息展示",
                "显示 Verge 版本、系统信息与应用目录。",
                ["loaded", "loading", "error"],
                ["get_system_info", "get_app_dir"],
                "daili_ipc_router",
                "implemented",
            ),
            opt(
                "modal_about_diagnostics.export_diag",
                "导出诊断信息包",
                "收集环境与配置摘要导出诊断 JSON。",
                ["idle", "exporting", "exported", "error"],
                ["export_diagnostic_info"],
                "daili_ipc_router",
                "implemented",
            ),
            opt(
                "modal_about_diagnostics.check_update",
                "检查更新 / 打开官网 / DevTools",
                "触发更新检查与外部链接打开。",
                ["idle", "checking", "unavailable"],
                ["check_update", "open_web_url", "open_devtools"],
                "daili_ipc_router",
                "partial",
                "更新未联网，开发工具仅返回说明。桌面 --open-web-url 与独立 RPC 桥接分离。",
            ),
        ],
    },
    {
        "id": "modal_confirm_danger",
        "name": "确认/危险操作弹窗（Confirm Dialog: 删除配置/清空日志/重启内核/关闭连接等）",
        "status": "partial",
        "options": [
            opt(
                "modal_confirm_danger.action_confirm",
                "确认 / 取消操作按钮",
                "统一承载删除订阅、清空日志、重启内核、关闭全部连接等高危操作二次确认。",
                ["open", "confirmed", "cancelled", "executing", "done", "error"],
                ["delete_profile", "clear_logs", "restart_core", "stop_core", "close_connection", "close_all_connections", "change_clash_core", "install_service", "uninstall_service"],
                "daili_desktop",
                "partial",
                "原生窗口已确认单条与全部断连、清空日志、内核停机/重启/切换、服务配置写入/删除与启停。删除订阅尚未接入。",
            ),
        ],
    },
]


def _strip_comments_and_strings(line: str) -> str:
    """Remove // line comments and double-quoted string literal contents for brace counting."""
    out: list[str] = []
    i = 0
    n = len(line)
    in_str = False
    while i < n:
        ch = line[i]
        if in_str:
            if ch == "\\" and i + 1 < n:
                i += 2
                continue
            if ch == '"':
                in_str = False
            i += 1
            continue
        if ch == "/" and i + 1 < n and line[i + 1] == "/":
            break
        if ch == '"':
            in_str = True
            i += 1
            continue
        out.append(ch)
        i += 1
    return "".join(out)


def _find_block_end(lines: list[str], start_line: int, open_col: int = 0) -> int:
    """Return the 0-based line index of the closing brace matching the first '{' from (start_line, open_col)."""
    depth = 0
    started = False
    for li in range(start_line, len(lines)):
        clean = _strip_comments_and_strings(lines[li])
        segment = clean[open_col:] if li == start_line else clean
        for ch in segment:
            if ch == "{":
                depth += 1
                started = True
            elif ch == "}":
                depth -= 1
                if started and depth == 0:
                    return li
    return len(lines) - 1


def _find_fn_body_open(line: str) -> int:
    """Find the column index of the function body's opening '{', skipping any `needs { ... }` effect clause."""
    cleaned = _strip_comments_and_strings(line)
    # Remove `needs { ... }` blocks by replacing with spaces so indices stay aligned.
    m = re.search(r"\bneeds\s*\{[^}]*\}", cleaned)
    if m:
        cleaned = cleaned[: m.start()] + (" " * (m.end() - m.start())) + cleaned[m.end() :]
    return cleaned.find("{")


def _extract_route_ok_helpers(lines: list[str]) -> set[str]:
    """Identify helper functions (non-dispatch) whose body returns route_ok(...)."""
    helpers: set[str] = set()
    for i, line in enumerate(lines):
        m = re.match(r"^\s*(?:priv|pub)?\s*fn\s+(\w+)\s*\(", line)
        if not m:
            continue
        fn_name = m.group(1)
        if fn_name.startswith("dispatch_") or fn_name == "route_ok":
            continue
        # Handle multi-line signatures by scanning forward until body '{' is found.
        open_col = -1
        open_li = i
        for li in range(i, min(i + 15, len(lines))):
            col = _find_fn_body_open(lines[li])
            if col >= 0:
                open_li = li
                open_col = col
                break
        if open_col < 0:
            continue
        end_li = _find_block_end(lines, open_li, open_col)
        body = "\n".join(lines[open_li : end_li + 1])
        if "route_ok(" in body:
            helpers.add(fn_name)
    return helpers


def _classify_arm_body(body: str, ok_helpers: set[str]) -> str:
    """Classify a single dispatch arm body into implemented / not_implemented / unavailable / other."""
    if "route_not_implemented(" in body:
        return "not_implemented"
    if "route_ok(" in body:
        return "implemented"
    for helper in ok_helpers:
        if f"{helper}(" in body:
            return "implemented"
    if "route_unavailable(" in body:
        return "unavailable"
    return "other"


def extract_real_ipc_routes(paths: dict[str, pathlib.Path]) -> dict[str, dict[str, Any]]:
    router_text = paths["ipc_router"].read_text(encoding="utf-8")
    m = re.search(r"pub fn all_core_routes.*?let names: Vec<str> = \[(.*?)\]", router_text, re.S)
    if not m:
        raise RuntimeError("Failed to parse all_core_routes from ipc_router.blood")
    names = re.findall(r'"([^"]+)"', m.group(1))

    # Extract domain classification
    domains: dict[str, str] = {}
    for line in router_text.splitlines():
        dm = re.search(r"=>\s*\.(\w+)\s*$", line)
        if dm and '"' in line:
            for rname in re.findall(r'"([^"]+)"', line):
                domains[rname] = dm.group(1)

    bridge_text = paths["jsonrpc_bridge"].read_text(encoding="utf-8")
    lines = bridge_text.splitlines()
    ok_helpers = _extract_route_ok_helpers(lines)

    # Locate every dispatch_* function and its exact brace-delimited body [open_li, end_li].
    dispatch_fns: list[tuple[str, int, int]] = []
    for i, line in enumerate(lines):
        fm = re.match(r"^\s*(?:priv|pub)?\s*fn\s+(dispatch_\w+)\s*\(", line)
        if not fm:
            continue
        fn_name = fm.group(1)
        if fn_name == "dispatch_line":
            continue
        open_col = _find_fn_body_open(line)
        open_li = i
        if open_col < 0:
            for li in range(i + 1, min(i + 15, len(lines))):
                col = _find_fn_body_open(lines[li])
                if col >= 0:
                    open_li = li
                    open_col = col
                    break
        if open_col < 0:
            continue
        end_li = _find_block_end(lines, open_li, open_col)
        dispatch_fns.append((fn_name, open_li, end_li))

    bridge_status: dict[str, dict[str, Any]] = {}
    for fn_name, s, e in dispatch_fns:
        for li in range(s + 1, e):
            arm = re.match(r'\s*(?:if|\}\s*else\s+if)\s+(.*m\s*==\s*".*)\{', lines[li])
            if not arm:
                continue
            arm_names = re.findall(r'm\s*==\s*"([^"]+)"', arm.group(1))
            if not arm_names:
                continue
            clean_arm_line = _strip_comments_and_strings(lines[li])
            # The arm's opening '{' is the last '{' on the header line.
            arm_open_col = clean_arm_line.rfind("{")
            arm_end_li = _find_block_end(lines, li, arm_open_col)
            arm_end_li = min(arm_end_li, e)
            body = "\n".join(lines[li : arm_end_li + 1])
            bstatus = _classify_arm_body(body, ok_helpers)
            for nm in arm_names:
                bridge_status[nm] = {
                    "dispatch_fn": fn_name,
                    "line": li + 1,
                    "bridge_status": bstatus,
                }

    routes: dict[str, dict[str, Any]] = {}
    for nm in names:
        info = bridge_status.get(
            nm,
            {
                "dispatch_fn": "dispatch_core (fallback)" if domains.get(nm) == "CoreService" else "fallback",
                "line": None,
                "bridge_status": "unavailable",
            },
        )
        routes[nm] = {
            "name": nm,
            "domain": domains.get(nm, "Unknown"),
            **info,
        }
    return routes


def extract_locales(locales_path: pathlib.Path) -> list[str]:
    text = locales_path.read_text(encoding="utf-8")
    return re.findall(r"priv fn locale_(\w+)\(", text)


def extract_desktop_pages(desktop_main_path: pathlib.Path) -> list[str]:
    text = desktop_main_path.read_text(encoding="utf-8")
    m = re.search(r"pub enum DesktopPage\s*\{(.*?)\}", text, re.S)
    if not m:
        return []
    return re.findall(r"\b([A-Z]\w+)\b", m.group(1))


def compute_summary(
    pages: list[dict[str, Any]],
    modals: list[dict[str, Any]],
    routes: dict[str, dict[str, Any]],
    paths: dict[str, pathlib.Path],
) -> dict[str, Any]:
    page_opts = [o for p in pages for o in p["options"]]
    modal_opts = [o for m in modals for o in m["options"]]

    per_page = []
    for p in pages:
        st_count = sum(len(o["states"]) for o in p["options"])
        per_page.append(
            {
                "id": p["id"],
                "key": p["key"],
                "name": p["name"],
                "in_desktop_page_enum": p["in_desktop_page_enum"],
                "status": p["status"],
                "option_count": len(p["options"]),
                "state_count": st_count,
            }
        )

    per_modal = []
    for m in modals:
        st_count = sum(len(o["states"]) for o in m["options"])
        per_modal.append(
            {
                "id": m["id"],
                "name": m["name"],
                "status": m["status"],
                "option_count": len(m["options"]),
                "state_count": st_count,
            }
        )

    referenced_ipc: set[str] = set()
    for o in page_opts + modal_opts:
        referenced_ipc.update(o["backend_ipc"])

    real_route_names = set(routes.keys())
    mapped_real = sorted(referenced_ipc & real_route_names)
    unmapped_real = sorted(real_route_names - referenced_ipc)
    unknown_refs = sorted(referenced_ipc - real_route_names)

    status_counts_routes = Counter(r["bridge_status"] for r in routes.values())
    status_counts_opts = Counter(o["status"] for o in page_opts + modal_opts)

    locales = extract_locales(paths["locales"])
    desktop_pages = extract_desktop_pages(paths["desktop_main"])

    return {
        "total_pages": len(pages),
        "total_page_options": len(page_opts),
        "total_page_states": sum(len(o["states"]) for o in page_opts),
        "total_modals": len(modals),
        "total_modal_options": len(modal_opts),
        "total_modal_states": sum(len(o["states"]) for o in modal_opts),
        "total_states": sum(len(o["states"]) for o in page_opts) + sum(len(o["states"]) for o in modal_opts),
        "option_status_breakdown": dict(sorted(status_counts_opts.items())),
        "per_page_summary": per_page,
        "per_modal_summary": per_modal,
        "ipc_audit": {
            "total_real_routes": len(routes),
            "bridge_status_breakdown": dict(sorted(status_counts_routes.items())),
            "mapped_real_routes_count": len(mapped_real),
            "mapped_real_routes": mapped_real,
            "unmapped_real_routes_count": len(unmapped_real),
            "unmapped_real_routes": unmapped_real,
            "unknown_frontend_ipc_refs": unknown_refs,
        },
        "source_metadata": {
            "desktop_page_enum": desktop_pages,
            "supported_locales_count": len(locales),
            "supported_locales": locales,
        },
    }


def _check_parent_status(entity_kind: str, entity: dict[str, Any], errors: list[str]) -> None:
    child_statuses = {o["status"] for o in entity["options"]}
    pstatus = entity["status"]
    if pstatus == "implemented" and (child_statuses & {"partial", "planned"}):
        errors.append(
            f"Parent {entity_kind} status too optimistic: {entity['id']} is 'implemented' "
            f"but has child statuses {sorted(child_statuses)}"
        )
    if pstatus == "planned" and (child_statuses & {"implemented", "partial"}):
        errors.append(
            f"Parent {entity_kind} status too pessimistic: {entity['id']} is 'planned' "
            f"but has child statuses {sorted(child_statuses)}"
        )
    if child_statuses == {"implemented"} and pstatus != "implemented":
        errors.append(
            f"Parent {entity_kind} status mismatch: {entity['id']} is '{pstatus}' "
            f"but all children are 'implemented'"
        )
    if child_statuses == {"planned"} and pstatus != "planned":
        errors.append(
            f"Parent {entity_kind} status mismatch: {entity['id']} is '{pstatus}' "
            f"but all children are 'planned'"
        )


def run_checks(
    pages: list[dict[str, Any]],
    modals: list[dict[str, Any]],
    routes: dict[str, dict[str, Any]],
    paths: dict[str, pathlib.Path],
) -> dict[str, Any]:
    errors: list[str] = []

    # 1. No duplicate IDs globally across pages, page options, modals, modal options
    all_ids: list[str] = []

    for kind, items in (("page", pages), ("modal", modals)):
        for container in items:
            cid = container.get("id", "")
            if not cid:
                errors.append(f"Empty {kind} id")
            if container.get("status") not in VALID_STATUSES:
                errors.append(f"Invalid {kind} status: {cid} -> {container.get('status')}")
            opts = container.get("options") or []
            if not opts:
                errors.append(f"{kind.capitalize()} has no options: {cid}")
            else:
                _check_parent_status(kind, container, errors)
            all_ids.append(cid)
            for o in opts:
                oid = o.get("id", "")
                if not oid:
                    errors.append(f"Empty {kind} option id in {cid}")
                if o.get("status") not in VALID_STATUSES:
                    errors.append(f"Invalid {kind} option status: {oid} -> {o.get('status')}")
                states = o.get("states")
                if not isinstance(states, list) or len(states) == 0:
                    errors.append(f"Empty states: {oid}")
                else:
                    for st in states:
                        if not isinstance(st, str) or not st.strip():
                            errors.append(f"Blank state in {oid}: {st!r}")
                    if len(states) != len(set(states)):
                        errors.append(f"Duplicate states in {oid}: {states}")
                backend_ipc = o.get("backend_ipc") or []
                if len(backend_ipc) != len(set(backend_ipc)):
                    errors.append(f"Duplicate backend_ipc entries in {oid}: {backend_ipc}")
                all_ids.append(oid)

    id_counts = Counter(all_ids)
    dups = sorted(k for k, v in id_counts.items() if v > 1)
    if dups:
        errors.append(f"Duplicate IDs found: {dups}")

    # 2. Bridge status validation
    for rname, rinfo in routes.items():
        bstatus = rinfo.get("bridge_status")
        if bstatus not in VALID_BRIDGE_STATUSES:
            errors.append(f"Invalid bridge_status for route {rname}: {bstatus!r}")

    # 3. Strict IPC grounding: no fabricated backend IPC method names & no unmapped real routes
    summary = compute_summary(pages, modals, routes, paths)
    ipc = summary["ipc_audit"]
    if ipc["unknown_frontend_ipc_refs"]:
        errors.append(f"Fabricated / unknown IPC method references found: {ipc['unknown_frontend_ipc_refs']}")
    if ipc["unmapped_real_routes"]:
        errors.append(f"Unmapped real backend IPC routes found: {ipc['unmapped_real_routes']}")

    # 4. Exact summary reconciliation
    if summary["total_pages"] != len(pages):
        errors.append(f"total_pages mismatch: {summary['total_pages']} != {len(pages)}")
    if summary["total_page_options"] != sum(p["option_count"] for p in summary["per_page_summary"]):
        errors.append("total_page_options mismatch")
    if summary["total_page_states"] != sum(p["state_count"] for p in summary["per_page_summary"]):
        errors.append("total_page_states mismatch")
    if summary["total_modals"] != len(modals):
        errors.append(f"total_modals mismatch: {summary['total_modals']} != {len(modals)}")
    if summary["total_modal_options"] != sum(m["option_count"] for m in summary["per_modal_summary"]):
        errors.append("total_modal_options mismatch")
    if summary["total_modal_states"] != sum(m["state_count"] for m in summary["per_modal_summary"]):
        errors.append("total_modal_states mismatch")
    if summary["total_states"] != summary["total_page_states"] + summary["total_modal_states"]:
        errors.append("total_states mismatch")
    if ipc["total_real_routes"] <= 0:
        errors.append("No real backend IPC routes extracted")
    if ipc["mapped_real_routes_count"] + ipc["unmapped_real_routes_count"] != ipc["total_real_routes"]:
        errors.append("mapped + unmapped != total_real_routes")

    if errors:
        raise InventoryCheckError(errors)

    return summary


def render_markdown(
    pages: list[dict[str, Any]],
    modals: list[dict[str, Any]],
    routes: dict[str, dict[str, Any]],
    summary: dict[str, Any],
) -> str:
    lines: list[str] = []
    ipc = summary["ipc_audit"]
    meta = summary["source_metadata"]

    lines.append("# daili-blood 桌面端页面功能、弹窗与状态清单")
    lines.append("")
    lines.append("## 1. 全局统计汇总")
    lines.append("")
    lines.append("| 指标 | 数值 |")
    lines.append("|---|---:|")
    lines.append(f"| 总页面数 | {summary['total_pages']} |")
    lines.append(f"| 总页面选项/功能数 | {summary['total_page_options']} |")
    lines.append(f"| 页面状态枚举总数 | {summary['total_page_states']} |")
    lines.append(f"| 总弹窗/抽屉数 | {summary['total_modals']} |")
    lines.append(f"| 总弹窗选项数 | {summary['total_modal_options']} |")
    lines.append(f"| 弹窗状态枚举总数 | {summary['total_modal_states']} |")
    lines.append(f"| **总状态数（页面 + 弹窗）** | **{summary['total_states']}** |")
    lines.append(f"| `main.blood` `DesktopPage` 当前枚举数 | {len(meta['desktop_page_enum'])} ({', '.join(meta['desktop_page_enum'])}) |")
    lines.append(f"| `locales.blood` 支持语言数 | {meta['supported_locales_count']} ({', '.join(meta['supported_locales'])}) |")
    lines.append(f"| 后端真实 JSON-RPC 方法总数 | {ipc['total_real_routes']} |")
    lines.append(f"| 桥接层 `route_ok` 已实现方法 | {ipc['bridge_status_breakdown'].get('implemented', 0)} |")
    lines.append(f"| 桥接层 `-32003 Unavailable` 方法 | {ipc['bridge_status_breakdown'].get('unavailable', 0)} |")
    lines.append(f"| 桥接层 `-32001 NotImplemented` 方法 | {ipc['bridge_status_breakdown'].get('not_implemented', 0)} |")
    lines.append(f"| 本清单已映射后端方法 | {ipc['mapped_real_routes_count']} / {ipc['total_real_routes']} |")
    lines.append(f"| 未映射后端方法 | {ipc['unmapped_real_routes_count']} |")
    lines.append("")

    lines.append("## 2. 按页面汇总")
    lines.append("")
    lines.append("| 页面 ID | 页面名称 | 在 `DesktopPage` 中 | 状态 | 选项数 | 状态数 |")
    lines.append("|---|---|---:|---|---:|---:|")
    for p in summary["per_page_summary"]:
        in_enum = "是" if p["in_desktop_page_enum"] else "否（待加入）"
        lines.append(f"| `{p['id']}` | {p['name']} | {in_enum} | `{p['status']}` | {p['option_count']} | {p['state_count']} |")
    lines.append("")

    lines.append("## 3. 页面功能/选项明细")
    lines.append("")
    for p in pages:
        lines.append(f"### {p['name']} (`{p['id']}` · `{p['status']}`)")
        lines.append("")
        lines.append("| 选项 ID | 功能/选项 | 状态枚举 | 后端 IPC 方法 | Blood 模块 | 实现状态 | 说明 |")
        lines.append("|---|---|---|---|---|---|---|")
        for o in p["options"]:
            st = ", ".join(f"`{s}`" for s in o["states"])
            ipcs = ", ".join(f"`{x}`" for x in o["backend_ipc"]) if o["backend_ipc"] else "—"
            lines.append(f"| `{o['id']}` | {o['name']} | {st} | {ipcs} | `{o['blood_module']}` | `{o['status']}` | {o['notes'] or o['description']} |")
        lines.append("")

    lines.append("## 4. 按弹窗汇总")
    lines.append("")
    lines.append("| 弹窗 ID | 弹窗名称 | 状态 | 选项数 | 状态数 |")
    lines.append("|---|---|---|---:|---:|")
    for m in summary["per_modal_summary"]:
        lines.append(f"| `{m['id']}` | {m['name']} | `{m['status']}` | {m['option_count']} | {m['state_count']} |")
    lines.append("")

    lines.append("## 5. 弹窗功能/选项明细")
    lines.append("")
    for m in modals:
        lines.append(f"### {m['name']} (`{m['id']}` · `{m['status']}`)")
        lines.append("")
        lines.append("| 选项 ID | 功能/选项 | 状态枚举 | 后端 IPC 方法 | Blood 模块 | 实现状态 | 说明 |")
        lines.append("|---|---|---|---|---|---|---|")
        for o in m["options"]:
            st = ", ".join(f"`{s}`" for s in o["states"])
            ipcs = ", ".join(f"`{x}`" for x in o["backend_ipc"]) if o["backend_ipc"] else "—"
            lines.append(f"| `{o['id']}` | {o['name']} | {st} | {ipcs} | `{o['blood_module']}` | `{o['status']}` | {o['notes'] or o['description']} |")
        lines.append("")

    lines.append(f"## 6. 后端真实 JSON-RPC 方法映射审计（{ipc['total_real_routes']} 项）")
    lines.append("")
    lines.append("| 方法名 | 领域 | `jsonrpc_bridge.blood` 函数 | 行号 | 桥接状态 | 是否被 UI 清单映射 |")
    lines.append("|---|---|---|---:|---|---|")
    mapped_set = set(ipc["mapped_real_routes"])
    for rname in sorted(routes.keys()):
        r = routes[rname]
        lno = str(r["line"]) if r["line"] is not None else "fallback"
        mapped_lbl = "已映射" if rname in mapped_set else "未映射"
        lines.append(f"| `{rname}` | `{r['domain']}` | `{r['dispatch_fn']}` | {lno} | `{r['bridge_status']}` | {mapped_lbl} |")
    lines.append("")
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description="daili-blood desktop UI feature & state inventory")
    parser.add_argument(
        "--repo-root",
        default=None,
        help="Path to daili-blood repository root (overrides DAILI_BLOOD_ROOT env var and default relative path)",
    )
    mode_group = parser.add_mutually_exclusive_group()
    mode_group.add_argument("--check", action="store_true", help="Run strict consistency checks and print summary")
    mode_group.add_argument("--markdown", action="store_true", help="Output Markdown inventory")
    mode_group.add_argument("--json", action="store_true", help="Output JSON inventory")
    args = parser.parse_args()

    repo_root = resolve_repo_root(args.repo_root)
    paths = repo_paths(repo_root)
    routes = extract_real_ipc_routes(paths)

    try:
        summary = run_checks(PAGES, MODALS, routes, paths)
    except InventoryCheckError as exc:
        print(f"ERROR ui_feature_inventory checks failed ({len(exc.errors)}):", file=sys.stderr)
        for err in exc.errors:
            print(f"  - {err}", file=sys.stderr)
        return 1

    if args.json:
        payload = {
            "summary": summary,
            "pages": PAGES,
            "modals": MODALS,
            "ipc_routes": list(routes.values()),
        }
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return 0

    if args.markdown:
        print(render_markdown(PAGES, MODALS, routes, summary))
        return 0

    # Default or --check: print concise verification report
    ipc = summary["ipc_audit"]
    print("OK ui_feature_inventory checks passed")
    print(f"  repo_root={repo_root}")
    print(f"  total_pages={summary['total_pages']}")
    print(f"  total_page_options={summary['total_page_options']}")
    print(f"  total_page_states={summary['total_page_states']}")
    print(f"  total_modals={summary['total_modals']}")
    print(f"  total_modal_options={summary['total_modal_options']}")
    print(f"  total_modal_states={summary['total_modal_states']}")
    print(f"  total_states={summary['total_states']}")
    print(f"  option_status_breakdown={summary['option_status_breakdown']}")
    print(f"  real_ipc_routes={ipc['total_real_routes']} ({ipc['bridge_status_breakdown']})")
    print(f"  mapped_real_routes={ipc['mapped_real_routes_count']} / {ipc['total_real_routes']}")
    print(f"  unmapped_real_routes={ipc['unmapped_real_routes']}")
    print(f"  unknown_frontend_ipc_refs={ipc['unknown_frontend_ipc_refs']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
