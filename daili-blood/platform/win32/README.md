# Windows Platform Boundary (`platform/win32`)

These capabilities depend on Windows-native APIs and are **not** linked inside the Linux sandbox. They are scheduled for `windows-latest` CI integration:

- **System Proxy (`WinINET`)**: Registry keys under `HKCU\Software\Microsoft\Windows\CurrentVersion\Internet Settings` (`ProxyEnable`, `ProxyServer`, `ProxyOverride`) + `InternetSetOptionW` refresh.
- **Mihomo/Core IPC**: Named Pipe `\\.\pipe\verge-mihomo` (request builders and routes are already implemented and tested in `core/proxy-ipc`).
- **System Tray / Notifications**: Native Win32 tray icon (`Shell_NotifyIconW`) or Blood `ui.desktop` dialogs / community reference `awesome-traylit`.
- **Credential Storage**: Windows Credential Manager (community reference: `blood-credentials`).
- **PE Metadata / Icon**: Configured declaratively in Blood `package.blood` via `windows: Windows { icon, product, description, company, copyright }` (no `rc.exe` required).

## Skipped / Excluded Modules
Per project scope, unaudited crypto/TLS modules (`std.crypto`, `pkg/tls`, `pkg/tls.io`, `pkg/http.tls`, `pkg/jwt`, `pkg/bls`, `pkg/kzg`, `pkg/merkle`, `pkg/secp256k1`, `blood-tls`, `blood-ssh`) are **not** rewritten in Blood. TLS transport and cert pinning are exercised via the kernel/Xray boundary (`pinnedPeerCertSha256`, with legacy `allowInsecure: true` rejected).
