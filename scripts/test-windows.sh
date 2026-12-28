#!/usr/bin/env bash
# Run the finished ZIP in an isolated X display using the installed local Wine.
set -euo pipefail
root=$(cd "$(dirname "$0")/.." && pwd)
zip=$(realpath "${1:-$root/dist/daili-windows-x64.zip}")
tools=${DAILI_WINE_HOME:-/workspace/.daili/cross}
usr=$tools/root/usr
export PATH="$usr/bin:/usr/bin:/bin"
export LD_LIBRARY_PATH="$usr/lib/x86_64-linux-gnu"
export WINEPREFIX="$tools/win64" WINESERVER="$usr/lib/wine/wineserver64"
export WINEDLLPATH="$usr/lib/x86_64-linux-gnu/wine" WINELOADER="$usr/lib/wine/wine64"
export WINEDEBUG=-all WINEDLLOVERRIDES='mscoree,mshtml='
work=$(mktemp -d /tmp/daili-smoke.XXXXXXXX)
trap 'rm -rf -- "$work"' EXIT
cd "$work"
unzip -q "$zip"
sha256sum --quiet -c SHA256SUMS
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
[[ $(cli i18n-resolve ja-JP) == jp ]]
[[ $(cli i18n-t en tray.exit) == Exit ]]
[[ $(cli i18n-t zh tray.exit) == 退出 ]]
[[ $(cli hotkey-norm "Ctrl + Shift + A") == ctrl+shift+a ]]
cli check-legacy pinnedPeerCertSha256
reject check-legacy 'allowInsecure: true'
reject webdav-url ftp://bad.example.com
reject webdav-name ../evil.zip
reject tun-mtu 100
reject auth-check 10.0.0.1 "" ""
echo 'CLI checks passed'
"$WINELOADER" daili-desktop.exe en global > status.txt
grep 'locale=en' status.txt
grep 'mode=global' status.txt
"$WINELOADER" daili-desktop.exe &
pid=$!
window=$(timeout 25 xdotool search --onlyvisible --sync --name '^Daili$')
xdotool windowfocus "$window"
xdotool key Return
wait "$pid"
echo 'Desktop opened and closed successfully'
TEST
