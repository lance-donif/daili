# Daili

Blood `0.0.26` 编写的 Windows x64 代理控制端（简体中文界面）。支持通过 `--core-dir` 在绿色版 ZIP 中内置外置代理内核与驱动（`mihomo.exe`、`xray.exe`、`wintun.dll`），Git 仓库本身保持纯净不提交内核二进制。构建和验证可在本机 Windows 直接进行，也可在 Linux 上通过离线 SDK 交叉打包，详见 [Windows 构建与打包](WINDOWS.md)。

## 仓库结构

- `daili-blood/`：Blood 工作区（`workspace.blood`、`package.lock`、`vendor/bloodjs` 与各成员包）。
  - `core/*`：配置、订阅（TLS 1.3 官方 `http`+`tls` + 自研加固 TLS 1.2）、备份、代理视图、DNS 策略、简体中文 `i18n-v2`、日志、可观测性、IPC 路由（66 条）、平台动作等模块。
  - `platform/win32`：最小 Win32 FFI 封装（只声明真实导出名与导入库）。
  - `ui/desktop`：官方 Blood `pkg/ui`（D3D12 + DirectWrite）原生桌面壳，无裸 Win32 兜底窗口；已接入全部 8 个页面与 14 个弹窗视图（Linux 无图形会话下仅支持 `--check` 与测试，最终 GUI 实机验收需 Windows 10/11）。
  - `cli/daili-cli`：命令行入口与 `ipc-serve` 守护服务。
- `skills/blood/`：内嵌的 Blood `v0.0.26` 官方 skills。
- `scripts/`：门禁（`check_parity_and_purity.py`）、功能清单/E2E（`ui_feature_inventory.py`、`ui_e2e_harness.py`）、GitHub REST 同步客户端（`github_https.py`）、Linux 工具链与绿色版 ZIP 打包脚本（`windows-bundle.py`）。
- `tests/`：本地端到端与存储测试脚本（`e2e-xray`、`e2e-mihomo-xray`、`local_store.py`）。

仓库不含任何上游 Rust/TypeScript/前端源码，也没有 GitHub Actions workflow。

## 构建与验证

在 `daili-blood/` 下（Windows 原生需设置 `BLOOD_CC` 指向 Clang 16+）：

```powershell
$env:BLOOD_CC = "C:/Program Files/LLVM/bin/clang.exe"
blood check
blood test --engine vm                # 全量逻辑测试（含 PBT）
blood test --engine native            # 原生非 PBT 双跑（PBT 用例在 native 下会被拒绝）
blood build daili_cli.main -o .\daili-cli.exe
blood build daili_desktop.main -o .\daili-desktop.exe
```

纯净度与对齐门禁（在项目根目录）：

```bash
python3 scripts/check_parity_and_purity.py                 # 仅纯净度门禁
python3 scripts/check_parity_and_purity.py --strict-parity # 有运行时缺口时返回 1
```

更多约定见 [AGENTS.md](AGENTS.md)。

## 使用独立配置目录

使用环境变量 `DAILI_HOME` 指定配置目录。默认位置为 Windows 的 `%LOCALAPPDATA%\Daili` 或 Linux 的 `$XDG_CONFIG_HOME/daili`（未设置时为 `~/.config/daili`）。不要将包含订阅凭据的配置或备份公开。

```powershell
.\daili-cli.exe init
.\daili-cli.exe settings
.\daili-cli.exe set mixed_port 17897
.\daili-cli.exe profile-import .\profile.yaml
.\daili-cli.exe backup .\backup.zip
.\daili-cli.exe restore .\backup.zip
.\daili-cli.exe watch
```

`watch` 每 250 毫秒检查一次 settings.yaml 和 profile.yaml，将有效的一对配置原子写入 active.json。解析失败时保留上次快照，可用 `logs` 查看结果。备份只包括这两个 YAML 文件，恢复前限制解压大小并检查内容，凭据没有加密。不要在共享目录中运行。`daili-cli.exe self-check` 可验证内置逻辑；`help` 列出全部子命令。
