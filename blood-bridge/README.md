# blood-bridge

Connects the original **[clash-verge-rev/clash-verge-rev](https://github.com/clash-verge-rev/clash-verge-rev)** desktop GUI (`src/` React UI + `src-tauri/` Tauri shell, tray, WinINET proxy, and `verge-mihomo` sidecar) with our Blood-rewritten core modules (`daili-blood/` compiled to `daili-cli.exe`).

## How it works
1. `.github/workflows/windows.yml` compiles `daili-blood` with Blood `0.0.25` into `daili-cli.exe` (`windows-x64`).
2. It checks out `clash-verge-rev/clash-verge-rev` at release tag `v2.6.0` (preserving the exact original React UI, tray menu, Windows system proxy, and NSIS installer).
3. It copies `daili-cli.exe` into `upstream/src-tauri/resources/daili-cli.exe` and `blood-bridge/src/daili_blood.rs` into `upstream/src-tauri/src/daili_blood.rs`.
4. It adds `pub mod daili_blood;` to `upstream/src-tauri/src/lib.rs` and builds the Windows NSIS installer (`*_x64-setup.exe`), then publishes it directly to **GitHub Releases (`latest`)**.
