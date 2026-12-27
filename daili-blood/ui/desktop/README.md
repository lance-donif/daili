# Desktop UI (`ui/desktop`)

The desktop GUI targets **Windows (`windows-x64`)** and uses Blood's official `pkg/ui`, `pkg/ui.app`, and `pkg/ui.desktop` packages when built on Windows.

Because the Linux validation sandbox is headless and ships Clang 14 (native Blood builds require Clang 16+), UI rendering is deferred to the `windows-latest` GitHub Actions workflow (`.github/workflows/windows.yml`).

## Planned Views
1. Dashboard / Mode Switch (`Rule` / `Global` / `Direct`) backed by `daili_types` and `daili_proxy_ipc`.
2. Config Revision & Rollback Panel backed by `daili_config`.
3. DNS & Rule Policy Editor backed by `daili_dns_policy` and `daili_enhance`.
4. Snapshots & Logs View backed by `daili_backup` and `daili_observability`.
