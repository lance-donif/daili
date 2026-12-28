# Daili

Blood 0.0.25 编写的 Windows x64 代理控制端。代理内核（mihomo/xray）作为独立进程运行，仓库不含内核或驱动二进制。构建和验证可在本机 Windows 直接进行，也可在 Linux 上通过离线 SDK 交叉打包，详见 [Windows 构建与打包](WINDOWS.md)。

## 仓库结构

- `daili-blood/`：Blood 工作区（`workspace.blood`、`package.lock` 与各成员包）。
  - `core/*`：配置、订阅、备份、代理视图、DNS 策略、i18n、日志、可观测性、IPC 路由、平台动作等模块。
  - `platform/win32`：最小 Win32 FFI 封装（只声明真实导出名与导入库）。
  - `ui/desktop`：桌面壳。当前为只读配置预览；完整的原生交互界面与内核控制仍在开发中。
  - `cli/daili-cli`：命令行入口。
- `scripts/`：门禁（`check_parity_and_purity.py`）、GitHub REST 同步客户端（`github_https.py`）、Linux 工具链与交叉打包脚本。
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
