# Daili Desktop on Windows x64

Run `bash scripts/package-windows.sh` at the project root on the prepared Linux
machine. Extract `dist/daili-windows-x64.zip`, then double-click
`daili-desktop.exe` on Windows 10 or 11. With no arguments, it shows a read-only
preview of the defaults using Win32 MessageBoxW. The dialog does not read live
system settings or start a proxy. With arguments, for example
`daili-desktop.exe en global > status.txt`, it writes the text dashboard.

The archive includes `daili-cli.exe` for command-line use. No web runtime,
external proxy engine or TUN driver is bundled. The full interactive desktop
and core control still need implementation. See [the local build guide](../../../WINDOWS.md).
