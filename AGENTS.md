# AGENTS.md

## 1. 项目目标与重写边界

本仓库（`daili`）使用 **Blood 语言（`anomalyco/blood` `0.0.26`）** 重写代理客户端控制面与原生桌面端，**不保留任何上游源码**，不考虑与上游壳或旧 Rust crate 的兼容。

- **当前开发优先级（已确认）**：
  - **功能完整优先**：优先保证所有代理相关功能（内核控制、订阅/HTTPS、增强脚本、分流/连接/规则/测速、系统代理/TUN、备份/WebDAV、托盘/热键）真实可用；样式/CSS/动效/安装包/代码签名暂缓，先交付 **绿色便携 ZIP**（`dist/daili-windows-x64.zip`）。
  - **仅简体中文（`zh`）**：不做多语言与 RTL，统一使用 `zh` 文案并清除任何上游品牌字样（`Clash Verge` / `Verge` → `Daili`）。
  - **不做裸 Win32 兜底**：桌面端统一使用官方 **`pkg/ui` + `ui.app` + `ui.kit`**（Windows 上为零外部 DLL 的 Win32 + D3D12 + DirectWrite + DirectComposition + IMM32 + UIA）；不保留 `MessageBoxW`/裸 GDI 窗口兜底路径。
  - **允许内置外置内核与驱动**：绿色发布包及项目流程允许内置 `mihomo.exe`、`wintun.dll`（及按需 `xray.exe`），但仍以受控下载/SHA-256 校验脚本或打包参数注入，避免未经校验的二进制直接混入源码目录。
- **官方最新 Blood Skills**：仓库根目录 `skills/blood/` 已收录 `anomalyco/blood` `v0.0.26` 官方完整 skill（`SKILL.md`、`references/`、`examples/`）。编写或重构任何 Blood 代码前请先参照 `skills/blood/SKILL.md`。
- **语言红线**：
  - 仓库内仅允许 Blood 代码与 Python/Shell 门禁、测试、环境脚本（以及纯文档 `*.md` / `skills/blood/`）。
  - **严禁**引入任何 `.rs` / `.ts` / `.tsx` / `.js` / `.jsx` / `.mjs` / `.cjs` / `.css` / `.scss` / `.vue` 文件，严禁保留 `blood-bridge/`、`frontend/`、`upstream/`、`src-tauri/` 目录。
  - `frontend/`、`blood-bridge/` **均已删除**；`.github/workflows/windows.yml` 仅用于构建并发布纯 Blood 绿色便携版 `dist/daili-windows-x64.zip`（含 SHA-256 校验的 `mihomo.exe`/`xray.exe`/`wintun.dll`）。
- **目标平台与测试环境**：
  - 最终交付目标为 **Windows x64 绿色便携 ZIP**；当前开发机为 Linux x86_64（`blood 0.0.26` + `clang` 18+），使用本地 **`XTLS/Xray-core` + `Mihomo`** 做真实回环/多协议流量 E2E（`tests/e2e-xray/run_e2e.py`、`tests/e2e-mihomo-xray/run_test.py`、`tests/e2e-mihomo-xray/test_urltest.py`）。
  - Linux 无头测试 Windows `.exe` 优先采用 **`bubblewrap (bwrap)` + Wine（纯 64 位 WoW64）+ `xvfb-run` + `xdotool`**（本 VM 无 `/dev/kvm`、无 `/dev/ntsync`、无运行中 Docker 守护进程，不支持 `dockur/windows` / `krun` microVM）。

## 2. 技术选型与依赖现状（以 `daili-blood/package.lock` 为准）

优先使用 Blood `0.0.26` 官方一等包，其次社区包，仅在生态空白处使用本地 `ffi` 包自研。

- **工作区成员（34 个）**：`core/*`（30 个）、`platform/win32`、`ui/desktop`、`cli/daili-cli`、`vendor/bloodjs`。
- **已进入 `package.lock` 的依赖（29 个官方/社区包）**：
  - 官方包：`abi`、`cache`、`color`、`fuzzy`、`gpu`、`html`、`http`、`jsonrpc`、`log`、`motion`、`ratelimit`、`regex`、`schedule`、`syntax`、`time`、`tls`、`tls.io`、`trie`、`ui`（`allow_ffi` + `allow_callbacks: ["blood_ui_live_relayout_cb"]`）、`ui.app`（`allow_ffi`）、`ui.authority`、`ui.doc`、`ui.handoff`、`ui.render_plan`、`ui.tokens`、`verify`（`test_only`）、`yaml`、`zip`（暂缓未使用的 `ui.desktop`：受上游 `anomalyco/blood#214` 影响在 Windows Clang 20+ 下 `<wchar.h>`/`<intrin.h>` `__asm__` 被拒绝）。
  - 社区包：`qr`（`adonm/blood-qr`）。
  - **临时兼容内置**：`vendor/bloodjs`（`bona-sh/bloodjs` `v0.5.1` MIT 纯 `.blood` 源码，不含任何 `.js`/`.ts`；仅含 1 行 `0.0.26` `std.Storable` 补丁：`bench.blood:1699` `aot_row<S: std.Storable>`，待上游跟进 `0.0.26` 后切回 `.Git`）。
- **HTTPS / TLS 策略（已确认）**：
  - 采用 **官方 `http` + `tls` + `tls.io`（TLS 1.3）+ 加固后的自研 `core/tls12`（TLS 1.2）**，以确保 Linux 当前环境与 Windows 均可测试。
  - **安全须知**：Blood 官方 `pkg/tls`、`std.crypto` 以及自研 `core/tls12` 均标注为 **未经过独立安全审计（unaudited）**；生产关键场景应持续跟踪官方审计进展并严格保持证书链/SAN/BasicConstraints/KeyUsage/签名/失败封闭校验。
- **桌面原生 UI**：
  - `ui/desktop` 直接依赖官方 `ui`、`ui.app`、`ui.tokens`、`color`、`motion`、`fuzzy`、`syntax`、`qr`。
  - Windows 平台差异能力（托盘 `Shell_NotifyIconW`、全局热键 `RegisterHotKey`、WinINet 系统代理/PAC/守护、SCM 系统服务、Job Object、Named Pipe、UAC 提权、自启、系统信息）统一由本地 `platform/win32` 承接。

## 3. 环境、依赖与自动升级（必做）

### 3.1 自动升级 Blood 工具链

1. 每次新会话、开始开发或打包前，检查版本：`blood update --check`（`0` = 已最新，`1` = 有新版本，`2` = 出错）。
2. 若返回 `1`，执行 `blood update` 升级并校验 SHA-256，运行 `blood --version` 确认；同步更新 `workspace.blood`、`package.lock`、`scripts/` 中的版本号并运行 `blood check` / `blood test`。
3. 离线环境设置 `BLOOD_OFFLINE=1` 跳过在线检查，仍需记录当前 `blood --version`。

### 3.2 工具链路径

- **Linux（当前环境）**：Blood `0.0.26` 安装在 `~/.local/blood`（`export PATH="$HOME/.local/blood:$PATH"`），编译器 `BLOOD_CC=/usr/bin/clang`（Ubuntu Clang 18+；若在 Linux 上原生链接 `pkg/ui` GUI 需 Clang 19+ 与 Wayland/XCB/wgpu-native v29）。
- **Windows 原生**：Blood `0.0.26` + `BLOOD_CC="C:/Program Files/LLVM/bin/clang.exe"` + MSVC C++ Build Tools + Windows SDK；`windows-bundle.py` 已放行 `d3d12.dll`/`dwrite.dll`/`dcomp.dll`/`uiautomationcore.dll`。
- 并行开发时为每个 Agent 指定独立 store：`blood --db <独立目录> check <target>`。

## 4. 提交前强制门禁与推送规则（必做）

1. **纯净度与对齐门禁**：
   ```bash
   python3 scripts/check_parity_and_purity.py                 # 纯净度：exit 0 才可提交
   python3 scripts/check_parity_and_purity.py --strict-parity # 严格对齐（缺口/孤立文件为 0 才 exit 0）
   ```
2. **编译与测试门禁**（在 `daili-blood/` 下，设置 `BLOOD_CC` 与 `BLOOD_TOOLCHAIN=local`）：
   ```bash
   blood check
   blood test --engine vm
   blood test --engine native
   blood lint <本次改动的包或文件>
   ```
   不得通过删除/跳过测试来让门禁变绿；E2E `ui_e2e_harness.py` 不允许跳过子 `required_ipc` 仍记为 `PASS`。
3. **仓库同步**：
   - 目标仓库 `lance-donif/daili` 的 `main` 分支；推送前须获用户授权（当前会话用户已授权提交并推送到 GitHub）。
   - 如需通过 REST API 同步，仍可选用 `scripts/github_https.py`（写操作默认 dry-run，需显式 `--apply` 与环境变量 `GITHUB_TOKEN`，不得硬编码 token）。
4. **本机安全红线**：测试与开发不得修改宿主机系统代理注册表、WinINet/`netsh`/hosts/DNS/防火墙/路由/网卡等系统网络状态；测试只用 `127.0.0.1` 临时端口与隔离的 `DAILI_HOME`。
