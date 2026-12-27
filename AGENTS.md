# AGENTS.md

## 1. 项目概述

本仓库（`daili`）使用 **Blood 语言（`anomalyco/blood`）** 按模块重写 [clash-verge-rev/clash-verge-rev](https://github.com/clash-verge-rev/clash-verge-rev)。

- **目标平台**：**仅支持 Windows（`windows-x64` / `x86_64-pc-windows-msvc`）**；开发与流量验证**先确保 Linux 端能运行**，Windows 正式 release `.exe` 通过 GitHub Actions `windows-latest` runner（`.github/workflows/windows.yml`）打包验收。
- **重写策略**：按模块尽量用 Blood 替代原有代码；**对于缺失/未审计的加密、TLS 等模块不重写**；如果某个模块确实不能用 Blood 重写，直接放弃并在本文档记录原因。
- **本地服务端测试**：使用 **`XTLS/Xray-core v26.12.22`** 作为本地多协议测试服务端，跑完整端到端流量测试。

## 2. 环境与官方 Skill

- **Blood 工具链**：`blood 0.0.25 (store vintage #e480e909)`（`/tmp/blood/blood`）
- **C/LLVM 后端**：`Debian clang 16.0.6` + `lld-16`（满足 Blood 原生编译所需的 opaque `ptr` IR；通过 `BLOOD_CC=/usr/bin/clang-16` 指定）
- **缓存配置**：`BLOOD_HOME=/tmp/blood`、`BLOOD_CACHE_DIR=/tmp/blood-cache`、`BLOOD_CACHE_MAX_GB=1`
- **官方 Skill**：`/tmp/blood/share/skill/SKILL.md`，离线手册 `blood guide` / `blood guide std` / `blood guide packages` / `blood guide ui`
- **本地测试服务端**：`Xray 26.12.22`（`/tmp/xray/xray`），无 root 仅监听 `127.0.0.1` 高端口
  - **Xray v26 变更**：已移除 `allowInsecure: true`（自签 TLS 必须用 `pinnedPeerCertSha256` + `verifyPeerCertByName`）；VLESS/Trojan outbound 改为扁平 `settings`；`freedom` outbound 需显式 `finalRules` 放行 `127.0.0.1/32`
- **代码图谱**：统一使用 `freeCG 2.1.0`（`~/.local/bin/freecg`）
- **仓库操作**：禁止使用 `git` CLI，统一通过本地 `github_https.py`（HTTPS REST API）同步 `lance-donif/daili` `main` 分支

## 3. 已完成模块与验证边界

| 模块 | 对标 `clash-verge-rev` | 当前状态 |
| --- | --- | --- |
| `core/types` | `types/` | `blood check` + 原生测试通过 |
| `core/config` | `draft` / `config` | `blood check` + 原生测试通过 |
| `core/profile` | `profile` / 持久化 | `blood check` + `MemFs` 持久化测试通过 |
| `core/dns-policy` | `clash-verge-dns-policy` | `blood check` + 原生测试通过 |
| `core/proxy-ipc` | `ipc.rs` / `mihomo-api` | `blood check` + 原生测试通过（含 HTTP/1.1 序列化/解析） |
| `core/enhance` | `enhance/` | `blood check` + 原生测试通过（去重/过滤/分组/补丁链） |
| `core/observability` | `logging` / `limiter` | `blood check` + 原生测试通过（JSON 日志/轮转/追加/退避/限流） |
| `core/backup` | `backup` | `blood check` + 原生测试通过（`BackupIndex` 淘汰与 JSON 编解码） |
| `cli/daili-cli` | CLI 入口 | `clang-16` 原生编译通过（`197K` ELF）+ Windows `.exe` CI |
| `platform/win32` | `sysproxy-rs` / 托盘 / Credential Manager | 边界已文档化，待 `windows-latest` / 实机对接 |
| `ui/desktop` | `src/` | 边界已文档化（`pkg/ui` experimental），待 `windows-latest` / 实机对接 |
| `tests/e2e-xray` | 端到端流量测试 | `19/19` 通过（`python3 tests/e2e-xray/run_e2e.py`） |

> **跳过不重写的模块**：`std.crypto`、`pkg/tls`、`pkg/tls.io`、`pkg/http.tls`、`pkg/jwt`、`pkg/bls`、`pkg/kzg`、`pkg/merkle`、`pkg/secp256k1` 及第三方 `blood-tls` / `blood-ssh`。

## 4. 验证命令

```bash
export BLOOD_HOME=/tmp/blood BLOOD_CACHE_DIR=/tmp/blood-cache BLOOD_CACHE_MAX_GB=1
export BLOOD_CC=/usr/bin/clang-16
export PATH="$BLOOD_HOME:$PATH"
cd daili-blood
blood check
blood test
blood build daili_cli.main -o /tmp/daili-cli
cd ..
python3 tests/e2e-xray/run_e2e.py
```
