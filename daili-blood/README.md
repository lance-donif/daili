# daili-blood

Modular rewrite of Clash Verge Rev client logic in [Blood](https://github.com/anomalyco/blood) (`0.0.25`), targeting **Windows (`windows-x64`)** with native Linux verification (`clang-16`) and local `Xray-core v26.12.22` E2E traffic testing.

## Windows x64

Run `bash scripts/package-windows.sh` from the project root. See the
[offline build guide](../WINDOWS.md) for the SDK, output and smoke tests.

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
| `cli/daili-cli` | Native CLI executable (`help`, `self-check`, `route`, `fake-ip`, `check-legacy`, `ipc`, `backoff`, `prune`) | Linux and local Windows x64 builds |
| `platform/win32` | Windows WinINET / Named Pipe / Tray / Credential Manager boundary docs | Documented (CI) |
| `ui/desktop` | Win32 default configuration preview | Local Windows GUI executable |

## Verification

```bash
cd daili-blood
export BLOOD_HOME=/tmp/blood BLOOD_CACHE_DIR=/tmp/blood-cache BLOOD_CACHE_MAX_GB=1
export BLOOD_CC=/usr/bin/clang-16
export PATH="$BLOOD_HOME:$PATH"
blood check
blood test
blood build daili_cli.main -o /tmp/daili-cli
```

## Local Xray E2E Traffic Tests

```bash
python3 tests/e2e-xray/run_e2e.py
```

Covers 19/19 checks against `Xray-core v26.12.22`: server/client config validation, `allowInsecure: true` rejection, `DIRECT`/`PROXY`/`REJECT` routing, `HTTP`/`SOCKS5`/`VLESS TCP`/`VLESS TLS`/`Trojan TLS`/`VMess`/`Shadowsocks`, TLS `pinnedPeerCertSha256` pass/fail, invalid config rollback, timeout abort, DNS leak guard, UDP Echo, 24 concurrent VLESS TLS requests, and Xray kill/restart recovery.
