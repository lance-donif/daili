# Windows x64 构建与打包

本工程有两条并存的 Windows 构建路径：**Windows 本机原生构建**（推荐用于开发与验证）和 **Linux 离线 SDK 交叉打包**（用于产出可分发的 ZIP）。两条路径都以 `daili-blood/package.lock` 与各包 `package.blood` 为准。

## 1. Windows 本机原生构建

前置条件：Blood `0.0.26` 在 PATH（本机为 `C:/Users/juzi4/.local/bin/blood.exe`）、Clang 16+（本机为 `C:/Program Files/LLVM/bin/clang.exe`）、MSVC C++ Build Tools 与 Windows SDK。依赖已由 `blood pkg fetch` 缓存到 `%LOCALAPPDATA%/blood/cache/v1/pkgs`；`bloodjs` 纯 Blood 子集已内嵌在 `daili-blood/vendor/bloodjs`。

```powershell
cd daili-blood
$env:BLOOD_CC = "C:/Program Files/LLVM/bin/clang.exe"
blood pkg fetch
blood check
blood test --engine vm
blood test --engine native
blood build daili_cli.main -o ..\daili-cli.exe
blood build daili_desktop.main -o ..\daili-desktop.exe
```

多个 Agent 并行开发时应为每个进程指定独立的 store，例如 `blood --db <独立目录> check core/types`，避免并发写默认 store。门禁、测试与推送规则见 [AGENTS.md](AGENTS.md)。

## 2. 绿色版 Portable ZIP 与 Linux 离线 SDK 交叉打包

当前阶段优先交付绿色版 ZIP（暂不制作 NSIS/Inno Setup 安装包与代码签名）：

```bash
python3 scripts/windows-bundle.py <stage_dir> --out dist --core-dir <core_dir> --portable
```

`--core-dir` 可将 `mihomo.exe`、`verge-mihomo.exe`、`verge-mihomo-alpha.exe`、`xray.exe`、`wintun.dll` 打包进绿色版 ZIP；`--portable` 会写入 `.portable` 标记。

在装有离线 SDK 的 Linux 环境（如原始构建容器的 `/workspace/.daili`）中，于项目根目录运行：

```bash
bash scripts/package-windows.sh
bash scripts/test-windows.sh
```

第一条命令生成 `dist/daili-windows-x64.zip`，可用第一个参数指定输出目录。第二条命令用 Wine、Xvfb 和 xdotool 验证 ZIP，可用第一个参数指定 ZIP 路径。打包本身无需 Wine、网络、Git、旧版前端或 Rust 工具链。当前环境没有 `/workspace/.daili/windows-sdk`，也没有 `/dev/kvm` 或 Docker 守护进程；Linux 无头测 `.exe` 推荐 `bubblewrap` + Wine 11.0 WoW64 + `xvfb-run`。

解压后，双击 `daili-desktop.exe` 启动官方 Blood `pkg/ui`（D3D12 + DirectWrite，无裸 Win32 兜底窗口）简体中文界面。运行 `daili-cli.exe self-check` 验证内置逻辑。两者均为 Windows 10/11 x64 原生程序，未签名；完整 D3D12 GUI、WinINet 系统代理、TUN、SCM 服务、托盘与全局热键仍需在真实 Windows 10/11 实机完成最终验收。

## 离线构建环境

- 默认使用 `/workspace/.daili/windows-sdk`。离线套件使用源码目录旁的 `windows-sdk`。可设置 `DAILI_SDK` 指向其他同结构的本地工具包。
- 套件面向 Debian 13 x86-64，主机需要 Bash、Python 3、GNU coreutils、objdump、Clang 运行库依赖和可写的 /tmp。使用 tar 解包以保留工具权限和符号链接。
- 工具包固定 Blood `0.0.26`、Clang 与 LLD 16+、MinGW-w64、GCC 12 的运行库，并内置 `package.lock` 对应依赖的缓存种子。**依赖变化后（`package.lock` 新增或更新条目）必须同步更新离线工具包的依赖种子**，否则 `blood check --frozen` 在离线环境中会因缺少新依赖而失败。构建会校验 SDK，在独立临时目录内复制依赖并执行冻结检查。
- Blood 产生 Windows x64 COFF 对象和资源。链接驱动用 MinGW-w64 的启动代码、系统导入库和栈探测函数完成链接。应用代码使用 Blood。打包前检查 PE 类型、子系统和 DLL 白名单（已含 `d3d12.dll`、`dwrite.dll`、`dcomp.dll`、`uiautomationcore.dll`），验证 ZIP 后再替换旧文件。
- 测试脚本默认使用当前环境的 `/workspace/.daili/cross`，可用 `DAILI_WINE_HOME` 指向同结构的测试目录。离线构建套件不含 Wine。Windows 真机测试和签名需另行进行。
- Linux 开发容器可用 `sh scripts/ensure-toolchain.sh` 补齐 `clang-16`/`lld-16`/Blood `0.0.26`；该脚本仅适用于 Linux（使用 apt-get 与 curl），Windows 本机不要运行。
