# AGENTS.md

## 1. 项目目标与重写边界

本仓库（`daili`）使用 **Blood 语言（`anomalyco/blood`）** **完全重写**上游 `clash-verge-rev` 自研的前端界面与后端控制面，**不保留任何上游源码**，不考虑与上游壳或旧 Rust crate 的兼容。

- **纯 Blood 重写范围（目标 100% 自研/Blood 化）**：
  - **后端控制面**：配置读写/热重载、订阅拉取与解析、Profile 增强脚本、ZIP/WebDAV 备份、滚动日志与指标、本地 IPC 路由、外置内核进程守护与控制 API 轮询、Windows 平台控制面（系统代理注册表/WinINet、托盘图标、全局热键、开机自启、提权服务开关）。
  - **前端桌面壳**：使用 Blood 官方 `ui` + `ui.app` + `ui.desktop` 构建纯原生桌面窗口，覆盖代理、订阅、规则、连接、日志、设置页面，并接入已有 `i18n-v2`（15 语言）。
- **外置组件（直接托管、不重写）**：
  - `mihomo` / `xray` 代理内核二进制、`wintun.dll` 等 TUN 底层驱动均保持外置；Blood 后端仅负责生成运行配置、拉起与守护进程、下发 TUN 开关与权限管理。
- **语言红线**：
  - 仓库内仅允许 Blood 代码与 Python/Shell 测试、门禁、环境脚本。
  - **严禁**引入任何 `.rs` / `.ts` / `.tsx` / `.js` / `.jsx` / `.css` 等上游源码，严禁保留 `blood-bridge/`、`frontend/`、`upstream/`、`src-tauri/` 目录。
- **目标平台与测试服务端**：
  - 最终交付目标为 **Windows（`windows-x64`）**；开发与逻辑测试先在 Linux 端通过，Windows 正式 `.exe` 通过纯 Blood CI（`.github/workflows/windows.yml`）构建。
  - 本地多协议端到端流量测试统一使用 **`XTLS/Xray-core v26.12.22`**。

## 2. 技术选型与包使用策略

优先使用 Blood `0.0.25` 官方一等包，其次评估社区包，仅在生态空白处使用本地 `ffi` 包自研：

- **后端基础与数据**：官方 `yaml`、`zip`、`walk`、`watch`、`kv` / `bsqlite`、`log`、`time`；社区 `uuid`。
- **网络、订阅与增强**：官方 `http`、`http.tls`（开发期；生产 TLS 按官方建议采用外置或系统原生 TLS FFI）、`schedule`、`ratelimit`、`cache`、`trie`、`regex`；Profile 脚本引擎确定选用社区 **`BloodJS`**（兼容上游 JS 脚本）。
- **进程与本地 IPC**：官方 `jsonrpc`、`http`（WebSocket/SSE）、`pool`；子进程守护与退出信号钩子本地封装。
- **前端原生 UI**：官方 `ui`、`ui.app`、`ui.desktop`、`ui.tokens`、`svg`、`motion`、`color`、`syntax`、`diff`、`fuzzy`、`terminal`；社区 `blood-qr`。
- **Windows 平台层**：在本地 `platform/win32`（显式声明 `ffi`）中自研最小 Win32 API 封装（系统代理、托盘、热键、自启、服务提权），搭配官方 `abi`。

## 3. 分阶段开发计划

| 阶段 | 归属 | 核心目标 | 验收标准 |
| --- | --- | --- | --- |
| **M0（已完成）** | 基础设施 | 补齐本地 `clang-16`/`lld-16`/`libclang-cpp16` 与 `blood 0.0.25`，建立自动修依赖脚本 | `blood check` + `blood test`（原生+VM）全绿 |
| **M1** | 后端 | 清理 `v1`/`v2` 重复模块；接入 `yaml`/`zip`/`walk`/`watch`/`kv`/`log`/`time`/`uuid` | `daili-cli` 支持真实 YAML 读写、目录热重载、ZIP 备份与日志落盘 |
| **M2** | 后端 | 接入 `http`/`http.tls`、`schedule`/`ratelimit`/`trie`/`regex` 与 `BloodJS` 增强脚本引擎 | 可抓取真实订阅、执行 JS 脚本增强、完成节点测速与规则合并 |
| **M3** | 后端 | 实现外置 `mihomo`/`xray` 进程守护、控制 API 轮询与本地 IPC（JSON-RPC/WS） | 可通过 IPC 启停内核、切换节点、订阅实时流量与日志 |
| **M4** | 平台 | 在 `platform/win32` 完成最小 Win32 FFI（系统代理、托盘、热键、自启、服务开关） | Windows 端控制面集成测试通过 |
| **M5** | 前端 | 在 `ui/desktop` 用官方 `ui` 完成全部桌面页面并对接本地 IPC 与 `i18n-v2` | 桌面端可脱离 CLI 独立操作全部核心功能，门禁无运行时缺口 |

## 4. 环境与依赖自动补充（必做）

- 每次新会话、容器重置或执行 `blood` 前，若 `/usr/bin/clang-16` 缺失/报错（如缺 `libclang-cpp.so.16`）、`lld-16` 不可用或 `/tmp/blood/blood` 缺失，**必须先自动运行 `sh scripts/ensure-toolchain.sh` 补齐依赖**，不得退化为仅跑 VM 测试或卡住询问。
- 环境变量：`BLOOD_HOME=/tmp/blood`、`BLOOD_CACHE_DIR=/tmp/blood-cache`、`BLOOD_CACHE_MAX_GB=1`、`BLOOD_CC=/usr/bin/clang-16`。

## 5. 提交前强制门禁与推送规则（必做）

1. **纯净度与对齐门禁**：每次完成开发、提交前必须运行并确保 exit code `0`（禁止虚报 100% 完成度）：
   ```bash
   sh scripts/ensure-toolchain.sh
   python3 scripts/check_parity_and_purity.py
   export BLOOD_HOME=/tmp/blood BLOOD_CACHE_DIR=/tmp/blood-cache BLOOD_CACHE_MAX_GB=1 BLOOD_CC=/usr/bin/clang-16
   export PATH="$BLOOD_HOME:$PATH"
   cd daili-blood && blood check && blood test && cd ..
   ```
   如需校验“零运行时缺口”，运行 `python3 scripts/check_parity_and_purity.py --strict-parity`。
2. **仓库同步与打包限制**：禁止使用 `git` CLI，统一通过本地 `github_https.py`（HTTPS REST API）同步 `lance-donif/daili` `main` 分支；**在用户明确确认前禁止推送代码、禁止触发打包**。
