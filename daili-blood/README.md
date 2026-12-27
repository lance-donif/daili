# daili-blood

Modular rewrite of the Clash Verge Rev client logic in [Blood](https://github.com/anomalyco/blood) (`0.0.25`), targeting **Windows (`windows-x64`)** with Linux-first verification and local `Xray-core v26.12.22` E2E traffic testing.

## Workspace Modules

| Module | Responsibility | Status |
|---|---|---|
| `core/types` | Core config/node/rule types, `pinnedPeerCertSha256` validation, rejects `allow_insecure: true`, JSON roundtrip | Checked + VM Tests Passing |
| `core/config` | Draft revision state machine, atomic apply, rollback, legacy `allowInsecure` detector | Checked + VM Tests Passing |
| `core/dns-policy` | Rule evaluation (`Direct`/`Global`/`Rule`), Fake-IP allocation, DNS leak guard | Checked + VM Tests Passing |
| `core/proxy-ipc` | Cross-platform IPC endpoints (Linux UDS / Windows Named Pipe) and request builders | Checked + VM Tests Passing |
| `core/enhance` | Ordered rule prepend/append and config override enhancement pipeline | Checked + VM Tests Passing |
| `core/observability` | Log severity filtering, exponential backoff retry delay, token-bucket rate budget | Checked + VM Tests Passing |
| `core/backup` | Snapshot metadata, retention pruning count, total size and latest version helpers | Checked + VM Tests Passing |
| `platform/win32` | Windows WinINET / Named Pipe / Tray / Credential Manager boundary docs | Documented (CI) |
| `ui/desktop` | Windows desktop UI plan (`pkg/ui` experimental) | Documented (CI) |

## Verification

```bash
cd daili-blood
blood check
blood test --engine vm
```

> Note: Linux sandbox has `clang 14.0.6`, whereas Blood native LLVM codegen requires Clang 16+. VM tests (`--engine vm`) run directly on Linux; native Windows `.exe` builds run via `.github/workflows/windows.yml` on `windows-latest`.

## Local Xray E2E Traffic Tests

See `tests/e2e-xray/run_e2e.py` (tests local `Xray-core v26.12.22` with dual local Echo servers, UDP Echo, TLS `pinnedPeerCertSha256` pass/fail, `allowInsecure: true` rejection, concurrency, and process kill/restart recovery).
