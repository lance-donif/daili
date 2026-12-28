# AGENTS.md

## 1. 项目目标与重写边界

本仓库（`daili`）使用 **Blood 语言（`anomalyco/blood` `0.0.25`）** 重写 `clash-verge-rev` 的前端界面与后端控制面，**不保留任何上游源码**，不考虑与上游壳或旧 Rust crate 的兼容。

- **纯 Blood 范围**：
  - **后端控制面**（`daili-blood/core/*`、`cli/daili-cli`）：配置读写/热重载、订阅拉取与解析、Profile 增强脚本、ZIP/WebDAV 备份、滚动日志与指标、本地 IPC 路由、外置内核进程守护与控制 API 轮询、Windows 平台控制面（系统代理注册表/WinINet、托盘图标、全局热键、开机自启、提权服务开关）。
  - **桌面壳**（`daili-blood/ui/desktop`）：目前仍是只读配置预览；纯原生桌面界面（Win32 自绘窗口或官方 `ui` 包）仍在开发中，未完成前不要宣称已接入完整 GUI。
- **外置组件（直接托管、不重写）**：`mihomo` / `xray` 代理内核二进制、`wintun.dll` 等 TUN 底层驱动保持外置；Blood 后端只负责生成运行配置、拉起与守护进程、下发 TUN 开关与权限管理。仓库包内不含内核或驱动。
- **语言红线**：
  - 仓库内仅允许 Blood 代码与 Python/Shell 门禁、测试、环境脚本。
  - **严禁**引入任何 `.rs` / `.ts` / `.tsx` / `.js` / `.jsx` / `.mjs` / `.cjs` / `.css` / `.scss` / `.vue` 文件，严禁保留 `blood-bridge/`、`frontend/`、`upstream/`、`src-tauri/` 目录。
  - `frontend/`、`blood-bridge/`、`.github/workflows/windows.yml` **均已删除**；仓库当前**没有任何 GitHub Actions workflow**，不要假设存在远端 CI。
- **目标平台与测试服务端**：
  - 最终交付目标为 **Windows x64**；开发机可以是 Windows 原生（`clang.exe`）或 Linux（`clang-16`），两条路径并存，见第 4 节。
  - 本地多协议端到端流量测试统一使用 **`XTLS/Xray-core v26.12.22`**（`tests/e2e-xray/run_e2e.py`、`tests/e2e-mihomo-xray/run_test.py`）。

## 2. 技术选型与包使用策略

优先使用 Blood `0.0.25` 官方一等包，其次评估社区包，仅在生态空白处使用本地 `ffi` 包自研。实际进入 `package.lock` 的依赖以 `daili-blood/package.lock` 为准；未在 lock 中出现的能力视为**未接入**，不得写成已完成。

- **已进入 `package.lock` 的依赖**（17 个，以 `daili-blood/package.lock` 为准）：官方 `yaml`、`zip`、`trie`、`log`、`jsonrpc`、`regex`、`time`、`schedule`、`ratelimit`、`cache`、`ui.tokens`、`color`、`motion`、`syntax`、`fuzzy`；社区 `bloodjs`、`qr`。挂载位置：`core/dns-policy`←`regex`、`core/observability`←`time`(Dep caps `[.Fs]`)、`core/limiter`←`ratelimit`、`core/runtime-utils`←`cache`、`core/task`←`schedule`(Dep caps `[.Clock]`，`core/task` caps 含 `.Clock`)、`ui/desktop`←`ui.tokens`/`color`/`motion`。
- **未进入 lock 的可选包**（不得当作已接入）：`http`、`http.tls`、`tls`、`walk`、`watch`、`kv`、`ui`、`ui.app`、`ui.desktop`、`terminal`、`svg`。其中 `http` 需 caps `[.Clock, .Fs, .Net, .Process, .Random, .Scheduler]` 及 grants（`schedule` `.Clock`、`tls` `.Fs`、`tls.io` `[.Fs, .Net]`），`ui` 需 `allow_ffi` 与 `allow_callbacks: ["blood_ui_live_relayout_cb"]`，`ui.desktop` 需 `allow_ffi`，`terminal` 需 `[.Env]` + `allow_ffi`；引入前需评估 caps 传播与离线 SDK 依赖种子更新。
- **增强脚本**：`core/enhance-engine` 依赖 `bloodjs`，并可按需依赖官方 `yaml` 做 YAML→JSON 桥接。
- **订阅/配置/渲染**：`core/subscription`、`core/config-render`、`core/enhance-engine` 使用官方 `yaml`；`core/subscription` 的实时 HTTP 拉取目前是 `std.sys.Net` loopback TCP 实现，HTTPS/TLS 包若未进入 lock 则必须返回明确的 `TlsUnavailable` 类错误并保留注入接缝。
- **前端原生 UI**：官方 `ui`、`ui.app`、`ui.desktop`、`ui.tokens`、`color`、`motion`、`terminal`、`svg` 及社区 `blood-qr`；`ui` 包需要 `allow_ffi` 与 `allow_callbacks`，若未锁定则 `ui/desktop` 走 Win32 自绘窗口回退。
- **Windows 平台层**：本地 `platform/win32`（显式声明 `ffi`，只列真实 Win32 导出名与导入库）自研最小 Win32 API 封装（系统代理、托盘、热键、自启、服务、命名管道、窗口绘制），搭配官方 `abi`。

## 3. 分阶段开发计划

| 阶段 | 归属 | 核心目标 | 验收标准 |
| --- | --- | --- | --- |
| **M0（已完成）** | 基础设施 | 本机 Windows `blood 0.0.25` + Clang 工具链；Linux 侧 `scripts/ensure-toolchain.sh`；清理 `*-v2` 重复模块 | `blood check` + `blood test`（VM 193 个基线测试）全绿 |
| **M1** | 后端 | 真实 YAML/目录/日志/ZIP 读写与本地 store | `daili-cli` 可完成 init/settings/watch/backup/restore |
| **M2** | 后端 | 真实订阅拉取与解析、增强脚本执行、配置渲染 | 可抓取并解析订阅、执行 JS 增强、生成运行配置 |
| **M3** | 后端 | 外置 `mihomo`/`xray` 进程守护、控制 API 轮询、本地 IPC 传输 | 可通过 IPC 启停内核、切换节点、订阅实时流量与日志 |
| **M4** | 平台 | `platform/win32` 最小 Win32 FFI（系统代理、托盘、热键、自启、服务、命名管道、窗口） | Windows 端控制面集成测试通过 |
| **M5** | 前端 | `ui/desktop` 原生桌面页面并对接本地 IPC 与 `i18n-v2` | 桌面端可脱离 CLI 操作核心功能，门禁无运行时缺口 |

`python3 scripts/check_parity_and_purity.py --strict-parity` 仍会报告真实缺口时，不得宣称 M2–M5 完成。

## 4. 环境、依赖与自动升级（必做）

### 4.1 自动升级 Blood 工具链

1. 每次新会话、开始开发或打包前，先检查版本：运行 `blood update --check`（`exit 0` = 已最新，`exit 1` = 有新版本，`exit 2` = 检查出错）。
2. 若返回 `1`（有新版本），自动执行 `blood update` 升级（官方下载并校验 SHA-256），升级后运行 `blood --version` 确认。若当前安装方式使 `blood update` 不适用，则按官方发布渠道校验 SHA-256 后手动更新，并在提交说明中记录。
3. 升级后若 `workspace.blood` 的 `toolchain` 版本、`package.lock` 或 std API 不兼容，需同步更新锁文件/清单，并运行 `blood check` 与 `blood test` 验证，不得跳过验证直接提交。
4. 离线或受限环境设置 `BLOOD_OFFLINE=1` 跳过在线检查，但仍需记录当前 `blood --version`。

### 4.2 工具链路径

- **Windows 原生（本机默认）**：Blood 0.0.25 在 PATH（`C:/Users/juzi4/.local/bin/blood.exe`）；编译前设置 `BLOOD_CC="C:/Program Files/LLVM/bin/clang.exe"`（Clang 16+，当前本机为 LLVM 21）。在 `daili-blood/` 下运行 `blood check` / `blood test` / `blood build daili_cli.main -o <out>` / `blood build daili_desktop.main -o <out>`。`blood pkg fetch` 使用 `%LOCALAPPDATA%/blood/cache/v1/pkgs`。
- **Linux 开发/交叉打包**：`sh scripts/ensure-toolchain.sh` 仅用于 Linux 容器补齐 `clang-16`/`lld-16`/Blood；`bash scripts/package-windows.sh` 与 `bash scripts/test-windows.sh` 走离线 SDK 的 Linux→Windows 交叉构建路径（见 `WINDOWS.md`）。两条路径并存，不要假设当前机器存在 `/workspace/.daili/windows-sdk`。
- 并行开发时为每个 Agent 指定独立 store：`blood --db <独立目录> check <target>`，避免多个 `blood` 同时写默认 store。

## 5. 提交前强制门禁与推送规则（必做）

1. **纯净度与对齐门禁**（默认只做纯净度门禁，`--strict-parity` 才因缺口返回 1）：
   ```bash
   python3 scripts/check_parity_and_purity.py                 # 纯净度：exit 0 才可提交
   python3 scripts/check_parity_and_purity.py --strict-parity # 仍有缺口时 exit 1，并打印真实 GAP
   ```
   脚本中的状态与缺口全部由磁盘与 `package.blood` 清单启发式推导（目录/`package.blood` 是否存在、`caps`/依赖、导出函数、测试数、跨包调用、FFI 符号实际绑定）；不再有手写的 status/gap 文案。
2. **编译与测试门禁**（在 `daili-blood/` 下，设置 `BLOOD_CC`）：
   ```bash
   blood check
   blood test --engine vm                              # 全量（含 PBT 属性测试），基线 193 个
   blood test --engine native                          # 原生非 PBT 双跑；PBT 用例在 native 引擎下会被拒绝（refused），不计失败
   blood lint <本次改动的包或文件>                      # 定向 lint；全仓 lint 基线仍有历史 warning，不得宣称已全绿
   ```
   门禁不通过不得提交；不要通过删除/跳过测试来让门禁变绿。
3. **仓库同步与打包限制**：
   - 禁止使用 `git` / `gh` CLI；仓库同步统一通过 `scripts/github_https.py`（纯 Python 标准库 GitHub REST 客户端）：读操作（`repo` / `branch` / `commit` / `tree` / `file`）直接可用；写操作（`create-branch` / `put-file`）**默认 dry-run**，仅显式 `--apply` 且环境变量 `GITHUB_TOKEN` 存在时才执行，不得硬编码 token，不得调用 Actions/Release。
   - 目标仓库 `lance-donif/daili` 的 `main` 分支；**未经用户明确确认禁止推送代码、禁止创建分支/提交到远端、禁止触发任何打包或发布**。
4. **本机安全红线**：测试与开发不得修改系统代理注册表（`HKCU\Software\Microsoft\Windows\CurrentVersion\Internet Settings`）、不得调用 WinINet/`netsh`/hosts/DNS/防火墙/路由/网卡等系统网络状态；不得绑定固定常用代理端口或 `0.0.0.0`；测试只用 `127.0.0.1` 临时端口；不得使用用户默认 `DAILI_HOME`。
