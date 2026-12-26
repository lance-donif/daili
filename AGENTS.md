# AGENTS.md

## 1. 项目概述

本仓库（`daili`）包含两个核心重新开发目标：

1. **桌面客户端重开发**：参考 [clash-verge-rev/clash-verge-rev](https://github.com/clash-verge-rev/clash-verge-rev)（参考版本 `v2.6.1`，许可证 `GPL-3.0-only`），基于 Tauri 2 + Rust + React 构建跨平台代理客户端（Windows / macOS / Linux）。
2. **代理内核重写**：参考 [MetaCubeX/mihomo（`Meta` 分支）](https://github.com/MetaCubeX/mihomo/tree/Meta)（模块 `github.com/metacubex/mihomo`），对代理内核进行独立重写与演进，保持与客户端控制接口及核心配置语义的清晰解耦。

## 2. 核心原则与协作规范

- **单一权威所有者（Single Authoritative Owner）**：每项业务规则、可变状态、内核路由决策与外部副作用都应有唯一的归属模块。发现契约问题时在源头模块修复，不要在调用方通过临时补丁绕过。
- **最小完整改动**：围绕当前明确需求做最小且完整的实现，保持与周边代码风格一致。避免无关重构、过度防御和不必要的依赖引入。
- **跨边界同步**：任何涉及 IPC 命令、事件、内核控制 API（REST/WebSocket）、配置 Schema 或共享类型的修改，都必须同步检查并更新客户端前端、Tauri 后端与内核实现。
- **内核与客户端解耦**：客户端与重写内核之间通过明确版本化的配置格式与控制接口通信，避免客户端直接耦合内核内部数据结构或未公开实现细节。
- **按需测试**：围绕核心逻辑（规则匹配、DNS 解析、配置合并、协议传输、回归缺陷等）补充简洁测试，避免空壳测试或过度脚手架。
- **安全与隐私**：严禁在代码、测试数据、日志、文档或提交记录中硬编码 GitHub Token、订阅 URL、代理节点凭据或个人隐私信息。
- **许可证合规**：上游 `clash-verge-rev` 为 `GPL-3.0-only`，`mihomo` 仓库主协议为 `MIT`（具体衍生或复用前请核对对应目录 `LICENSE`）。如复用、改编或衍生上游代码，须遵守对应开源协议并保留版权与许可声明。

## 3. 技术栈基线（参考上游）

### 3.1 客户端（参考 `clash-verge-rev`）
- **桌面框架**：Tauri 2（`@tauri-apps/api` `2.13.x`）+ Rust Workspace（`resolver = "2"`）
- **内核对接层**：参考 `tauri-plugin-mihomo-api` 封装内核 API 调用与状态订阅
- **前端栈**：React `19`、TypeScript `6`、Vite `8`、MUI（`@mui/material`）、React Router、SWR、`i18next` / `react-i18next`、`@monaco-editor/react`、`@tanstack/react-virtual`、`@dnd-kit/*`
- **代码质量与测试**：Biome（格式化）、ESLint（Lint）、Vitest（单元测试）、`rustfmt` / `clippy`
- **包管理**：`pnpm`

### 3.2 内核（参考 `MetaCubeX/mihomo` `Meta` 分支）
- **核心模块来源**：`github.com/metacubex/mihomo`（`Meta` 分支，`go.mod` 基线 `go 1.20`）
- **重写方向**：保留模块化数据面与控制面边界，重写目标语言与具体依赖选型在后续架构决策中明确并同步更新本文件；保证跨平台构建（Windows / macOS / Linux）与并发安全。

> 重新开发阶段可根据实际需求精简依赖或替换组件，变更应同步更新本文件。

## 4. 目标目录结构

重建工程时参考上游模块化边界组织代码：

```text
.
├── AGENTS.md                  # 本文件：Agent 协作与开发规范
├── package.json               # 前端脚本与依赖
├── Cargo.toml                 # Rust Workspace 根配置
├── src/                       # 前端应用（React + TypeScript）
│   ├── assets/                # 静态资源
│   ├── components/            # 通用与业务 UI 组件
│   ├── hooks/                 # 自定义 Hooks
│   ├── locales/               # 国际化文案（i18n）
│   ├── pages/                 # 页面视图
│   ├── providers/             # Context / 全局 Provider
│   ├── services/              # IPC / 内核 API 调用封装
│   ├── store/                 # 前端状态管理
│   ├── types/                 # 共享类型定义
│   └── utils/                 # 纯工具函数
├── src-tauri/                 # Tauri 桌面集成层
│   └── src/
│       ├── cmd/               # Tauri command 入口
│       ├── config/            # 配置管理与持久化
│       ├── core/              # 核心服务（代理、系统代理、托盘、内核进程等）
│       ├── enhance/           # 配置增强与脚本/合并链路
│       ├── feat/              # 业务特性聚合
│       ├── process/           # 子进程生命周期管理
│       ├── utils/             # 平台与通用工具
│       ├── ipc.rs             # IPC 契约与事件注册
│       ├── constants.rs       # 常量定义
│       ├── lib.rs             # 应用组装入口
│       └── main.rs            # 可执行入口
├── crates/                    # 独立 Rust 领域 Crate（按需逐步拆入）
│   ├── clash-verge-backup-archive/
│   ├── clash-verge-config-render/
│   ├── clash-verge-dns-policy/
│   ├── clash-verge-draft/
│   ├── clash-verge-i18n/
│   ├── clash-verge-limiter/
│   ├── clash-verge-logging/
│   ├── clash-verge-media-unlock/
│   ├── clash-verge-network/
│   ├── clash-verge-profile/
│   ├── clash-verge-profile-script/
│   ├── clash-verge-proxy-view/
│   ├── clash-verge-runtime-bundle/
│   ├── clash-verge-signal/
│   ├── clash-verge-subscription/
│   ├── clash-verge-task/
│   └── tauri-plugin-clash-verge-sysinfo/
└── core/                      # 内核重写目录（参考 MetaCubeX/mihomo Meta 分支）
    ├── adapter/               # 出站协议、代理组与适配器
    ├── common/                # 通用基础设施与数据结构
    ├── component/             # 系统组件（GeoData、FakeIP、TUN、进程匹配、缓存等）
    ├── config/                # 内核配置解析与校验
    ├── constant/              # 常量、元数据与接口定义
    ├── context/               # 连接/请求上下文
    ├── dns/                   # DNS 解析器、分流与缓存
    ├── hub/                   # 控制面入口（启动编排、REST / WebSocket API）
    ├── listener/              # 入站监听（HTTP/SOCKS/Mixed/TUN/Redir/TProxy 等）
    ├── log/                   # 内核日志与事件分发
    ├── ntp/                   # 时间同步
    ├── rules/                 # 路由规则引擎与规则集合
    ├── transport/             # 底层传输协议（TLS/WS/gRPC/QUIC 等）
    ├── tunnel/                # 核心流量隧道、分流转发与连接统计
    └── test/                  # 内核集成测试与基准测试
```

## 5. 内核重写阶段规划（参考 `MetaCubeX/mihomo` `Meta` 分支）

1. **基础骨架与配置链路**：`constant` / `context` / `config` / `log`，打通配置文件加载、校验与热重载。
2. **数据面主干**：`tunnel` + `rules` + 基础 `listener`（HTTP/SOCKS/Mixed）+ 基础 `adapter`（Direct/Reject/Selector/URLTest 等）。
3. **DNS 与透明代理能力**：`dns`（含 FakeIP、分流策略与缓存）、`component`（GeoData、进程匹配、TUN 集成）。
4. **传输与协议扩展**：`transport` 与各类出站 `adapter` 协议、订阅/代理集（provider）加载与健康检查。
5. **控制面与客户端对接**：`hub` 暴露稳定的外部控制 API 与实时日志/流量/连接推送，与 `src-tauri` 和 `src/services/` 对齐。
6. **兼容性与性能验证**：使用 `test/` 覆盖核心规则匹配、DNS 解析、并发连接与异常回退。

## 6. 任务路由与开发指引

| 任务类型 | 重点关注区域 | 要求 |
| --- | --- | --- |
| 内核重写与协议实现 | `core/adapter/`, `core/transport/`, `core/listener/` | 遵循统一接口抽象，注意超时、取消、连接关闭与资源泄漏防护 |
| 路由隧道与规则引擎 | `core/tunnel/`, `core/rules/`, `core/dns/` | 保证规则匹配顺序确定、并发读写安全，避免热路径不必要分配 |
| 内核控制面 API | `core/hub/`, `src-tauri/src/core/`, `src/services/` | API 变更须同步更新客户端对接层与类型定义 |
| Rust 领域逻辑 / 重构 | `crates/` | 保持低耦合，优先通过纯函数和清晰 trait/struct 暴露能力 |
| 桌面集成 / 系统代理 / 托盘 | `src-tauri/src/core/`, `src-tauri/src/process/` | 注意 Windows / macOS / Linux 三端差异与权限边界 |
| 配置增强 / 订阅 / DNS 策略 | `enhance/`, `clash-verge-subscription`, `clash-verge-dns-policy` | 保证配置合并顺序可预测、失败可回滚、不污染原配置 |
| 前端页面与交互 | `src/pages/`, `src/components/`, `src/hooks/` | 复用 `services/` 层调用 IPC，避免在组件中散落底层 invoke |
| 国际化（i18n） | `src/locales/`, `crates/clash-verge-i18n/` | 新增用户可见文案时同步维护对应语言键 |

## 7. 常用开发与验证命令

```bash
# 前端开发与构建
pnpm dev                 # 启动 Tauri 开发模式
pnpm web:dev             # 仅启动前端 Vite 开发服务器
pnpm web:build           # 前端类型检查与构建
pnpm build               # 打包桌面客户端

# 代码检查与测试
pnpm lint                # ESLint 检查
pnpm format:check        # Biome 格式检查
pnpm typecheck           # TypeScript 类型检查
pnpm test                # Vitest 单元测试
pnpm i18n:check          # 国际化键检查（接入脚本后启用）
pnpm arch:check          # IPC listen/emit/invoke 架构一致性检查（接入脚本后启用）

# Rust 后端检查
cargo check --workspace
cargo clippy --workspace --all-targets
cargo test --workspace

# 内核检查（按最终选定语言执行）
# Go:   go test ./... && go vet ./...
# Rust: cargo test -p <core-crate> && cargo clippy -p <core-crate> --all-targets
```

> 说明：当前仓库处于重建初期，上述命令随对应工程脚手架与脚本迁移完成后生效。

## 8. 仓库操作约定

- **默认分支**：`main`
- **提交规范**：使用清晰、简洁的提交说明（如 `feat: ...`、`fix: ...`、`docs: ...`、`refactor: ...`），每次提交聚焦单一主题。
- **HTTPS API 提交**：在禁止使用 `git` CLI 的环境下，统一通过 Python HTTPS 脚本调用 GitHub REST API（`/repos/{owner}/{repo}/contents/{path}`）完成文件读取、创建与更新，并在完成后回查确认。

## 9. 变更完成前自检清单

- [ ] 改动是否仅限于当前任务范围，无多余清理或无关依赖？
- [ ] 若涉及 IPC / 内核控制 API / 配置结构 / 事件，客户端与内核是否已同步更新？
- [ ] 是否处理了异常路径（网络失败、配置解析错误、超时取消、权限不足等）？
- [ ] 是否避免硬编码 Token、密码、订阅地址或本机绝对路径？
- [ ] 对应的静态检查与测试（Lint / Typecheck / Clippy / Test）是否已按需运行并通过？
