# daili-blood

Modular rewrite of Clash Verge Rev client logic in [Blood](https://github.com/anomalyco/blood) (`0.0.26`), targeting **Windows (`windows-x64`)** with native Linux verification (`clang`) and local `Xray-core v26.12.22` E2E traffic testing.

## Windows x64

Run `bash scripts/package-windows.sh` from the project root. See the
[offline build guide](../WINDOWS.md) for the SDK, green portable ZIP (`--core-dir`, `--portable`), output and smoke tests.

## Selected workspace modules

| Module | Responsibility | Status |
|---|---|---|
| `core/types` | Core config/node/rule types, `pinnedPeerCertSha256` validation, rejects `allow_insecure: true`, JSON roundtrip | Checked + Native Tests Passing |
| `core/config` | Draft revision state machine, atomic apply, rollback, legacy `allowInsecure` detector | Checked + Native Tests Passing |
| `core/profile` | File-based config & multi-profile store (`std.sys.Fs`), active profile switch, `allowInsecure` guard | Checked + Native Tests Passing |
| `core/dns-policy` | Rule evaluation (`Direct`/`Global`/`Rule`), Fake-IP allocation (`198.18.0.0/15`), DNS leak guard | Checked + Native Tests Passing |
| `core/proxy-ipc` | Cross-platform IPC endpoints (Linux UDS / Windows Named Pipe), HTTP/1.1 serializer/parser, controller API builders | Checked + Native Tests Passing |
| `core/enhance` | Ordered rule prepend/append, dedupe, keyword & TLS-pinned node filters, `Select`/`UrlTest`/`Fallback` groups, patch chaining | Checked + Native Tests Passing |
| `core/observability` | Structured JSON log formatting, rotation check, file append (`std.sys.Fs`), retry backoff, token-bucket rate budget | Checked + Native Tests Passing |
| `core/backup` | Snapshot metadata, `BackupIndex` retention pruning, JSON encode/decode | Checked + Native Tests Passing |
| `cli/daili-cli` | Native CLI executable & `ipc-serve` (66 routes, `--clients 0`, HTTPS TLS 1.3) | Linux and Windows x64 builds |
| `platform/win32` | Windows WinINET / Named Pipe / Tray / Credential Manager FFI wrappers (87/87 bound) | Runtime acceptance requires Windows 10/11 |
| `ui/desktop` | Official Blood `pkg/ui` (D3D12 + DirectWrite, no bare Win32 fallback), 8 pages + 14 modals, `zh`-only | Scene tests passing; GPU GUI requires Windows 10/11 |

## Verification

```bash
cd daili-blood
export BLOOD_HOME="$HOME/.local/blood" BLOOD_TOOLCHAIN=local BLOOD_CC=/usr/bin/clang
export PATH="$BLOOD_HOME:$PATH"
blood check
blood test --engine vm
blood test --engine native
blood build daili_cli.main -o /tmp/daili-cli-linux
```

## Local Xray E2E Traffic Tests

```bash
python3 tests/e2e-xray/run_e2e.py
```

Covers 19/19 checks against `Xray-core v26.12.22`: server/client config validation, `allowInsecure: true` rejection, `DIRECT`/`PROXY`/`REJECT` routing, `HTTP`/`SOCKS5`/`VLESS TCP`/`VLESS TLS`/`Trojan TLS`/`VMess`/`Shadowsocks`, TLS `pinnedPeerCertSha256` pass/fail, invalid config rollback, timeout abort, DNS leak guard, UDP Echo, 24 concurrent VLESS TLS requests, and Xray kill/restart recovery.

### Linux 托管模式实测

使用 Blood `0.0.26` 和 Clang 18+。官方 `ui`、`ui.app` 和 `ui.desktop` 仍处于 pre-alpha。Linux 窗口需要在编译时提供 Wayland、XCB、xkbcommon、字体开发头文件和 wgpu-native，并在运行时提供图形会话与 Vulkan 驱动。无显示环境可使用 `--check` 与 `--engine native` 场景测试。

下面的测试会关闭连接、修改内核运行状态并操作应用数据目录，只应对隔离的 Mihomo 实例执行。在仓库根目录运行，确保测试端口空闲，先退出其他使用同一配置的内核。

```sh
export HOME="$(mktemp -d)" DAILI_HOME="$(mktemp -d)"
export DAILI_CONTROLLER_PORT=19091 DAILI_E2E_MIXED_PORT=17890
mkdir -p "$HOME/core"
printf '%s\n' 'external-controller: 127.0.0.1:19091' 'mixed-port: 17890' 'rules:' '  - MATCH,DIRECT' >"$HOME/core/config.yaml"
/tmp/daili-cli-linux ipc-serve --port 19198 --token e2e-write-tok \
  --mihomo /tmp/mihomo-bin/mihomo --config "$HOME/core/config.yaml" &
server=$!
curl -fsS --retry 10 --retry-connrefused http://127.0.0.1:19091/version
python3 scripts/ui_e2e_harness.py --target blood --rpc-endpoint tcp://127.0.0.1:19198 \
  --rpc-token e2e-write-tok --allow-write --report-json "$HOME/report.json"
wait "$server"
```

DAILI_CONTROLLER_PORT 优先。未设置时读取 --config 顶层 external-controller，仅接受 127.0.0.1 和有效端口。DAILI_E2E_MIXED_PORT 只供单连接关闭测试建立本地 CONNECT 隧道使用。未指定时该用例跳过。生命周期测试停止后恢复内核，轮询 get_connections 直至可用。

桌面交互需要给 ipc-serve 额外传入 --clients N 允许 N 次顺序连接，默认 1。每次刷新或按钮操作占用一次连接。另一个终端执行 daili-desktop --window PORT TOKEN 打开实验窗口，或执行 daili-desktop --action PORT TOKEN get_rules 查询一次。流量图以相邻样本的累计字节差绘制，使用八进对数刻度。浏览器入口为 daili-desktop --open-web-url URL。

服务按钮在应用数据目录生成或移除 systemd 单元、launchd plist 或 Windows SCM 配置文件。installed 为 null 表示没有验证操作系统注册状态。Windows 仍需要服务宿主。开发工具和更新仅显示本地信息。Windows 的 invoke_uwp_tool 只查询豁免列表。独立桥接不具备这些宿主权限。

桌面 --service status、--service start、--service stop 面向已注册的 daili-core 服务。Linux 使用 systemctl --user，macOS 使用 launchctl 和 io.daili.core，Windows 使用 sc.exe。启动或停止命令成功后会重新查询，实际状态以管理器输出为准。

### 切换托管内核

启动 ipc-serve 时通过 --mihomo 指定首选二进制，另可设置 DAILI_MIHOMO_BIN、DAILI_VERGE_MIHOMO_BIN、DAILI_VERGE_MIHOMO_ALPHA_BIN。使用可信绝对路径，文件名分别为 mihomo、verge-mihomo、verge-mihomo-alpha，Windows 可带 .exe。RPC 仅接受名称。切换沿用当前配置，检查控制器就绪。候选启动失败时尝试恢复原进程并返回错误。Xray 使用不同配置格式，不接受此切换操作。

Linux 运行 tests/test_managed_switch.py 时，DAILI_CLI_BIN 指向编译后的 CLI，DAILI_TEST_MIHOMO 和 DAILI_TEST_MIHOMO_ALT 分别指向两个不同版本的 Mihomo。测试隔离主目录和控制端口，核对版本往返、路径拒绝及启动失败恢复。

### 真实 Xray 回环测试

在仓库根目录设置 DAILI_E2E_XRAY_BIN、DAILI_E2E_MIHOMO_BIN、DAILI_CLI_BIN 指向 Xray-core、Mihomo 和编译的 Blood CLI。运行 python3 tests/e2e-xray/run_e2e.py 和 python3 tests/e2e-mihomo-xray/run_test.py。后者会启动真实 Xray SOCKS 进程，在 Mihomo 仍运行时停止 Xray 并验证请求失败，防止 NO_PROXY 绕过代理产生假绿。

也可以运行 python3 tests/e2e-mihomo-xray/xraymock.py --xray /tmp/xray/xray。此测试启动器把配置经标准输入交给 Xray，仅允许回环目标。标准输出提供通过 SOCKS5 握手后的临时端口和进程号，Ctrl+C 关闭。脚本不包含内核二进制。

### 托管日志

ipc-serve 收到已鉴权的请求时，限量读取受管内核的标准输出和错误输出。get_clash_logs 返回最近 8 KiB 的完整日志行，每行最多保留 4096 字节，clear_logs 同时清空内存记录和本地日志。实验窗口的 Core logs 每秒刷新，最新记录在上方，可暂停或按关键词过滤。App logs 读取运行时文件。当前是按请求轮询，未实现后台推送，长时间没有请求时不会持续排空管道。

### 内核状态和并发测速

在已连接的实验窗口中，Core 显示受管进程的 PID、名称和控制器版本。进程存活但未取得版本时显示 Controller unavailable。启动和重启在配置了控制器时等待健康检查。

URLTest 接受单节点或策略组名称和自定义 HTTP(S) 地址，只在点击测试按钮后发起请求。分组测试由 Mihomo 并发执行，界面逐页列出返回的节点，每页 12 项。控制器可能省略超时节点，成功数只统计正延迟样本，delay_ms 为其中的最小值。设置上述三个二进制路径后运行 python3 tests/e2e-mihomo-xray/test_urltest.py，可在回环服务器验证请求重叠、失败节点和查询参数。

实验窗口的 Core 页可查询已注册服务和请求启停。Windows 的 UWP 入口只列出豁免，其他系统显示不支持。断连、清空两类日志、停止或切换内核、重启、写入或删除服务配置及服务启停均需在窗口中确认。命令行 --action 和 RPC 仍直接执行。

TUN 页读取 settings.yaml 中的 tun_mtu，未指定时为 1500。通过 patch_verge_config 可保存 1280 至 9000 的整数，修改不影响 enable_tun 和运行中的接口。也可用 daili-desktop --action PORT TOKEN save_mtu 1444 保存，再用 get_verge_config 查询。
