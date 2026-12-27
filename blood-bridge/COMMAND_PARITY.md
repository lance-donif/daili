# Frontend ↔ Tauri ↔ Blood Command Parity Matrix

Source of truth: `frontend/src/services/bindings.ts` (**91 unique IPC commands**).

## Summary

| Status | Meaning | Count |
| --- | --- | --- |
| **Wired at Runtime (Blood)** | Called from `src-tauri/` via `daili_blood` → `daili-cli.exe` | 2 hook sites (`self_check`, `has_forbidden_allow_insecure`) |
| **Blood Module Ready (Pending Bridge)** | Logic implemented & verified in `daili-blood/` (`60/60` tests), not yet exposed as `tauri::command` replacement | ~45 commands across config, profile, subscription, proxy-view, backup, logging, media-unlock, task, i18n, runtime-bundle |
| **Tauri / OS Shell (Retained)** | Window/tray/WebView2, Windows service/UAC/UWP, filesystem explorer, auto-updater, network interface probes | ~46 commands |
| **Missing in Plan 1 Build** | Commands that would fail if invoked from the UI | **0** (Plan 1 retains the Tauri handler for every command until its Blood replacement is wired & verified) |

## Verification Strategy (3 Layers)

1. **Contract & Parity Audit (Static, Linux)**: Compare every `__TAURI_INVOKE(...)` command in `frontend/src/services/bindings.ts` against `src-tauri/` handlers and `daili-blood/` modules.
2. **Logic & Traffic Verification (Automated, Linux/Windows)**:
   - Blood workspace: `blood check` (`ok: check`) + `blood test` (**60/60**, including 18 `std.Tape` property-based tests).
   - Proxy traffic E2E: `tests/e2e-xray/run_e2e.py` against `Xray-core v26.12.22` (**19/19**).
   - Frontend unit tests: `pnpm test` (`vitest run`, 9 test files in `frontend/src/`). Run on CI or a machine with enough disk for `node_modules`.
3. **Real Desktop Smoke Verification (Windows)**:
   - `daili-cli.exe` runtime smoke test on `windows-latest` CI.
   - Install `Clash Verge_2.6.0_x64-setup.exe` on Windows and verify every tab (Home, Proxies, Profiles, Connections, Rules, Logs, Settings, Tray) calls its bound command cleanly.

## Command Groups (`frontend/src/services/bindings.ts`)

- **Config / DNS / Runtime (11)**: `apply_dns_config`, `get_clash_info`, `get_dns_config_content`, `get_runtime_config`, `get_runtime_yaml`, `get_verge_config`, `patch_clash_config`, `patch_clash_mode`, `patch_verge_config`, `save_dns_config`, `validate_dns_config` → Blood modules: `core/config`, `core/dns-policy`, `core/types`, `core/runtime-bundle`
- **Profile / Subscription / Enhance (12)**: `create_profile`, `delete_profile`, `enhance_profiles`, `get_profiles`, `import_profile`, `patch_profile`, `patch_profiles_config`, `read_profile_file`, `reorder_profile`, `save_profile_file`, `update_profile`, `view_profile` → Blood modules: `core/profile`, `core/subscription`, `core/enhance` (**`allowInsecure` guard already wired**)
- **Proxy View / Delay / Chain (8)**: `get_auto_proxy`, `get_proxy_view`, `get_runtime_proxy_chain_config`, `get_sys_proxy`, `save_proxy_ports`, `switch_proxy_node`, `test_delay`, `update_proxy_chain_config_in_runtime` → Blood modules: `core/proxy-view`, `core/proxy-ipc`, `core/runtime-bundle`
- **Backup / WebDAV (11)**: `create_local_backup`, `create_webdav_backup`, `delete_local_backup`, `delete_webdav_backup`, `export_local_backup`, `import_local_backup`, `list_local_backup`, `list_webdav_backup`, `restore_local_backup`, `restore_webdav_backup`, `save_webdav_config` → Blood module: `core/backup` (WebDAV HTTPS stays in Tauri/OS)
- **Logging / Diagnostics (6)**: `export_diagnostic_info`, `get_clash_logs`, `get_network_interfaces`, `get_network_interfaces_info`, `get_runtime_logs`, `open_logs_dir` → Blood module: `core/observability`
- **Media Unlock (2)**: `check_media_unlock`, `check_media_unlock_item` → Blood module: `core/runtime-bundle` (`classify_http_status`)
- **UI / Tray / Notices (9)**: `entry_lightweight_mode`, `open_app_dir`, `open_core_dir`, `open_devtools`, `take_discarded_keys_notice`, `take_dns_override_notice`, `take_service_fallback_notice`, `take_service_owner_notice`, `take_service_repair_notice` → Blood module: `core/i18n` + Tauri shell
- **Core / Service / UWP (12)**: `change_clash_core`, `continue_with_sidecar`, `get_core_startup_error`, `get_sidecar_failure`, `install_service`, `invoke_uwp_tool`, `reinstall_service`, `repair_service`, `restart_app`, `restart_core`, `uninstall_service`, `upgrade_clash_core` → Tauri/OS shell
- **System / Updater / Other (20)**: `cancel_update_download`, `copy_clash_env`, `copy_icon_file`, `download_icon_cache`, `exit_app`, `get_app_dir`, `get_app_uptime`, `get_clash_mode`, `get_embedded_server_port`, `get_next_update_time`, `get_pending_failures`, `get_runtime_state`, `get_system_hostname`, `get_system_info`, `get_unlock_items`, `install_update`, `probe_listener`, `record_selected_node`, `set_dns_override`, `sync_runtime_providers` → Tauri/OS shell + `core/task`
