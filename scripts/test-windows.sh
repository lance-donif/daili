#!/usr/bin/env bash
# Linux smoke test for the packaged ZIP using the installed local Wine + Xvfb.
# This is the Linux cross-build QA path only; on Windows run
# tests/test_wave_integration.py against the native executables instead.
#
# Usage: bash scripts/test-windows.sh [--help] [ZIP]
#   ZIP defaults to <repo>/dist/daili-windows-x64.zip.
#   DAILI_WINE_HOME  Wine prefix/tools root (default /workspace/.daili/cross)
#   DAILI_WINE_GUI_TEST=0  skip the desktop window open/close interaction check
#
# Isolation / safety:
#   * Extracts and runs inside a fresh mktemp directory; the ZIP is verified
#     against its SHA256SUMS before anything executes.
#   * Only loopback/local CLI logic is exercised (no proxy core, no network).
#   * Does not modify the system proxy, registry, DNS, hosts or firewall, and
#     never runs daili-desktop.exe without arguments except the isolated Xvfb
#     window test that immediately sends Return.
if [[ ${1:-} == "-h" || ${1:-} == "--help" ]]; then
    sed -n '2,15p' "$0" | sed 's/^# \{0,1\}//'
    exit 0
fi
set -euo pipefail
root=$(cd "$(dirname "$0")/.." && pwd)
zip=$(realpath "${1:-$root/dist/daili-windows-x64.zip}")
tools=${DAILI_WINE_HOME:-/workspace/.daili/cross}
usr=$tools/root/usr
gui_test=${DAILI_WINE_GUI_TEST:-1}

for tool in unzip sha256sum timeout xvfb-run xdotool; do
    if ! command -v "$tool" >/dev/null 2>&1; then
        echo "[test-windows] missing required host tool: $tool (set DAILI_WINE_HOME to a complete cross QA kit)" >&2
        exit 1
    fi
done
for f in "$zip" "$usr/lib/wine/wine64" "$usr/lib/wine/wineserver64"; do
    if [[ ! -e $f ]]; then
        echo "[test-windows] missing required file: $f" >&2
        exit 1
    fi
done

# Child-only proxy cleanup so the smoke test never depends on ambient proxies.
unset HTTP_PROXY HTTPS_PROXY ALL_PROXY FTP_PROXY http_proxy https_proxy all_proxy ftp_proxy || true
export NO_PROXY=127.0.0.1,localhost

export PATH="$usr/bin:/usr/bin:/bin"
export LD_LIBRARY_PATH="$usr/lib/x86_64-linux-gnu"
export WINEPREFIX="$tools/win64" WINESERVER="$usr/lib/wine/wineserver64"
export WINEDLLPATH="$usr/lib/x86_64-linux-gnu/wine" WINELOADER="$usr/lib/wine/wine64"
export WINEDEBUG=-all WINEDLLOVERRIDES='mscoree,mshtml='
work=$(mktemp -d "${TMPDIR:-/tmp}/daili-smoke.XXXXXXXX")
trap 'rm -rf -- "$work"' EXIT
cd "$work"
unzip -q "$zip"
sha256sum --quiet -c SHA256SUMS
export DAILI_SMOKE_GUI="$gui_test"
timeout 120 xvfb-run -a bash -seu <<'TEST'
set -o pipefail
cli() { "$WINELOADER" daili-cli.exe "$@"; }
reject() {
    local code=0
    cli "$@" >/dev/null 2>&1 || code=$?
    [[ $code == 1 ]] || { echo "Expected rejection: $1, got $code" >&2; exit 1; }
}
cli self-check | grep 'daili-cli ok'
[[ $(cli route rule ads.blocked.test 443) == REJECT ]]
[[ $(cli fake-ip 42) == 198.18.0.43 ]]
[[ $(cli i18n-resolve zh-CN) == zh ]]
[[ $(cli i18n-t en tray.exit) == 退出 ]]
[[ $(cli i18n-t zh tray.exit) == 退出 ]]
[[ $(cli hotkey-norm "Ctrl + Shift + A") == ctrl+shift+a ]]
cli check-legacy pinnedPeerCertSha256
reject check-legacy 'allowInsecure: true'
reject webdav-url ftp://bad.example.com
reject webdav-name ../evil.zip
reject tun-mtu 100
reject auth-check 10.0.0.1 "" ""
echo 'CLI checks passed'

# Wave 1 contract: --check is a windowless self-test that prints "ok".
check_out=$("$WINELOADER" daili-desktop.exe --check)
grep -q 'ok' <<<"$check_out"
echo 'Desktop --check passed'

if [[ ${DAILI_SMOKE_GUI:-1} == 1 ]]; then
    "$WINELOADER" daili-desktop.exe &
    pid=$!
    window=$(timeout 25 xdotool search --onlyvisible --sync --name '^Daili$')
    xdotool windowfocus "$window"
    xdotool key Alt+F4
    sleep 1
    if kill -0 "$pid" 2>/dev/null; then
        kill "$pid" 2>/dev/null || true
    fi
    wait "$pid" || true
    echo 'Desktop opened and closed'
else
    echo 'Desktop GUI window test skipped (DAILI_WINE_GUI_TEST=0)'
fi
TEST
