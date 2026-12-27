# AGENTS.md

## 1. 项目概述

本仓库（`daili`）使用 **Blood 语言（`anomalyco/blood`）** 按模块重写 [clash-verge-rev/clash-verge-rev](https://github.com/clash-verge-rev/clash-verge-rev)。

- **目标平台**：**仅支持 Windows（`windows-x64` / `x86_64-pc-windows-msvc`）**；开发与流量验证**先确保 Linux 端能运行**，Windows 正式 release `.exe` 通过 GitHub Actions `windows-latest` runner 或 Windows 实机打包验收。
- **重写策略**：按模块尽量用 Blood 替代原有代码；**对于缺失/未审计的加密、TLS 等模块不重写**；如果某个模块确实不能用 Blood 重写，直接放弃并在本文档记录原因。
- **本地服务端测试**：使用 **`XTLS/Xray-core v26.12.22`** 作为本地多协议测试服务端，跑完整端到端流量测试。

## 2. 环境与官方 Skill（Wave 0 已验证）

- **Blood 工具链**：`blood 0.0.25 (store vintage #e480e909)`（`/tmp/blood/blood`，配合 `clang 14.0.6`）
  - 缓存配置：`BLOOD_HOME=/tmp/blood`、`BLOOD_CACHE_DIR=/tmp/blood-cache`、`BLOOD_CACHE_MAX_GB=1`（避免写入剩余空间紧张的 `$HOME` / `/working_dir`）
  - **官方 Skill**：`/tmp/blood/share/skill/SKILL.md`（来源 `anomalyco/blood` 内置），离线手册使用 `blood guide` / `blood guide std` / `blood guide packages` / `blood guide ui`
- **本地测试服务端**：`Xray 26.12.22`（`/tmp/xray/xray`），无 root 仅监听 `127.0.0.1` 非特权高端口
  - **重要变更（2026）**：Xray 已移除 `allowInsecure: true`，自签 TLS 测试必须改用 `pinnedPeerCertSha256` + `verifyPeerCertByName`
- **代码图谱**：统一使用 `freeCG 2.1.0`（`~/.local/bin/freecg`）
- **仓库操作**：禁止使用 `git` CLI，统一通过本地 `github_https.py`（HTTPS REST API）同步 `lance-donif/daili` `main` 分支

## 3. 已核实的 Blood 官方与社区库选型

### 3.1 官方第一方库（`anomalyco/blood` `std/` 与 `pkg/`，`blood pkg add <name>`）
- **配置与数据格式**：`std.json`（含 `@derive(std.Json)`）、`pkg/yaml`（*early*，YAML 1.2.2）、`pkg/toml`、`pkg/config`、`pkg/semver`、`pkg/csv`
- **压缩与归档**：`std.compress`（gzip/deflate/zstd）、`pkg/zip`、`pkg/tar`、`pkg/brotli`（解压）、`pkg/lz4`、`pkg/snappy`、`pkg/xz`
- **网络、路由与控制面**：`pkg/http`（HTTP/1.1 & 2、WS、SSE、`@derive(http.Api)`）、`pkg/jsonrpc`、`pkg/grpc`、`pkg/trie`（基数树 & IP 路由表）、`pkg/pool`、`pkg/cache`、`pkg/ratelimit`、`pkg/schedule`
- **桌面 GUI 与平台能力**：`pkg/ui`（Windows 后端 experimental）、`pkg/ui.app`、`pkg/ui.desktop`（Windows 支持文件对话框与链接）、`pkg/ui.inbox`、`pkg/tui`；`package.blood` 原生支持 `windows: Windows { icon, product, description, company, copyright }`
- **系统、日志与验证**：`std.sys`（`Fs`/`Clock`/`Process`/`Env` 能力注入）、`std.tape`（PBT + 自动 shrink）、`pkg/verify`（属性测试 / 模型检查 / 仿真）、`pkg/log`、`pkg/watch`、`pkg/walk`、`pkg/regex`、`pkg/lua`（*early*）、`pkg/metrics`、`pkg/otel`

> **跳过不重写的模块**：`std.crypto`、`pkg/tls`、`pkg/tls.io`、`pkg/http.tls`、`pkg/jwt`、`pkg/bls`、`pkg/kzg`、`pkg/merkle`、`pkg/secp256k1` 及第三方 `blood-tls` / `blood-ssh` 等加密/TLS 模块当前不重写。

### 3.2 社区开源库与参考项目（2026-12-27 已核实）
- **生态索引**：`ibraschwan/awesome-blood`、`hashgraph-online/awesome-blood`、`consolelabs/bloodbank`
- **网络与 IP/CIDR**：`adonm/blood-inet`（纯 Blood IPv4/IPv6 CIDR 解析、RFC 5952、私网/重叠判断）、`bobgoodson/gauze`（DNS 过滤参考）、`msalexms/blood-tunnel`（端口转发规则参考）
- **配置、备份、更新与守护**：`Hebilicious/jsonschema-blood`（JSON Schema 校验）、`vedantdadhich21/bjsonpath`（JSONPath）、`msalexms/blood-backup`（配置备份/恢复）、`msalexms/blood-update`（GitHub Releases 更新检查）、`ericfode/blood-workers`（隔离 worker 进程守护）
- **Windows / UI / 国际化**：`msalexms/blood-credentials`（Windows Credential Manager）、`msalexms/blood-clicks`、`msalexms/blood-filedrop`、`msalexms/blood-winshells`、`pranshubasak/traylit`（Windows 系统托盘参考）、`six-tech/BTaffy`（CSS Flexbox/Grid 布局）、`six-tech/BReactive`（响应式状态）、`six-tech/Bi18n` / `six-tech/BIntl`（国际化）
- **测试与安全工具**：`ibraschwan/blood-fault`（`Fs` 故障注入）、`komplexkonjugat/blood-oath`（契约验证）、`hashgraph-online/blood-scanner`（静态扫描）

> **注意协议**：引入第三方库前核对许可证（例如 `blood-kit`、`blood-net` 为 `APACHENC-1.0` 源码可用协议，非 OSI 开源）。

## 4. 模块划分与重写边界

| 模块 | 对标 `clash-verge-rev` | 复用库 | 验证范围 |
| --- | --- | --- | --- |
| `core/types` | `types/` | `@derive(std.Json, Eq, Show)`、`blood-inet` | Linux 沙箱（PBT + 单测） |
| `core/config` | `draft` / `profile` | `pkg/yaml`、`pkg/toml`、`pkg/config`、`jsonschema-blood`、`blood-backup` | Linux 沙箱（PBT + `verify` 模型检查） |
| `core/enhance` | `enhance/` / `config-render` | `pkg/regex`、`pkg/lua`（可选）、`bjsonpath` | Linux 沙箱（PBT + 回归） |
| `core/dns-policy` | `clash-verge-dns-policy` | `pkg/trie`、`blood-inet` | Linux 沙箱（mock DNS + PBT） |
| `core/proxy-ipc` | `ipc.rs` / `mihomo-api` | `pkg/http`、`pkg/jsonrpc`、`pkg/pool`、`pkg/cache`、`blood-workers` | Linux 沙箱 + Windows 命名管道 |
| `core/observability` | `logging` / `limiter` / `task` | `pkg/log`、`pkg/ratelimit`、`pkg/schedule`、`std.tasks` | Linux 沙箱（确定性并发测试） |
| `platform/win32` | `sysproxy-rs` / 托盘 / 自启 | `blood-credentials`、`traylit` 参考 + 薄 Win32 C FFI | Windows CI / 实机 |
| `ui/desktop` | `src/` | `pkg/ui`、`pkg/ui.app`、`pkg/ui.desktop`（无法满足则按放弃原则处理） | Windows CI / 实机 |
| `tests/e2e-xray` | 端到端流量测试 | `/tmp/xray/xray` + 双本地 Echo（HTTP/TCP/UDP）+ Mock DNS | Linux 沙箱 + Windows CI |

## 5. 开发与流量测试约定

- **先确保 Linux 可跑**：所有纯逻辑、配置解析、规则引擎、回滚状态机、IPC 协议与本地 Xray 端到端流量测试必须在 Debian 12 沙箱跑通。
- **Windows release 打包**：通过 `.github/workflows/windows.yml`（`windows-latest`）构建并验证 `.exe` 与 release 产物。
- **Xray 本地流量测试必测场景**：多协议连通（VLESS / VMess / Trojan / SS / SOCKS5 / HTTP）、分流（`DIRECT` / `PROXY` / `REJECT`）、DNS 防泄漏、UDP 转发、并发吞吐、超时取消、断线重连、异常配置回滚、TLS 校验（`pinnedPeerCertSha256`，禁止 `allowInsecure: true`）。
- **验证命令**：
  ```bash
  export BLOOD_HOME=/tmp/blood BLOOD_CACHE_DIR=/tmp/blood-cache BLOOD_CACHE_MAX_GB=1
  export PATH="$BLOOD_HOME:$PATH"
  blood check
  blood test
  ```
