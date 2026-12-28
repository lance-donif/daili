#!/usr/bin/env bash
# Linux x86_64 -> Windows x64 cross build, using only the local SDK and Blood
# sources.  See WINDOWS.md for the SDK layout.
#
# Usage: bash scripts/package-windows.sh [--help] [OUT_DIR]
#   OUT_DIR defaults to <repo>/dist; produces OUT_DIR/daili-windows-x64.zip.
#
# Safety / offline guarantees:
#   * No network download: every tool must already exist inside the SDK.
#   * No system package changes: scripts/ensure-toolchain.sh is never invoked
#     implicitly (it may run sudo apt-get / curl).  If the SDK toolchain is
#     incomplete the build fails with instructions; set
#     DAILI_USE_ENSURE_TOOLCHAIN=1 only if you explicitly want that script run.
#   * Does not touch system proxy, DNS, hosts, registry or DAILI_HOME.
if [[ ${1:-} == "-h" || ${1:-} == "--help" ]]; then
    sed -n '2,16p' "$0" | sed 's/^# \{0,1\}//'
    exit 0
fi
set -euo pipefail
root=$(cd "$(dirname "$0")/.." && pwd)
sdk=${DAILI_SDK:-/workspace/.daili/windows-sdk}
if [[ -z ${DAILI_SDK:-} && -f "$root/../windows-sdk/sdk.sha256" ]]; then
    sdk=$root/../windows-sdk
fi
sdk=$(realpath -m "$sdk")
out=$(realpath -m "${1:-$root/dist}")
if [[ ! -f "$sdk/sdk.sha256" ]]; then
    echo "Set DAILI_SDK to the unpacked Daili Windows SDK directory (missing $sdk/sdk.sha256)." >&2
    exit 1
fi
(
    cd "$sdk"
    sha256sum --quiet -c sdk.sha256
)
tmp=$(mktemp -d "${TMPDIR:-/tmp}/daili-win.XXXXXXXX")
trap 'rm -rf -- "$tmp"' EXIT
export PATH="$sdk/bin:$sdk/blood:/usr/bin:/bin"
export LD_LIBRARY_PATH="$sdk/lib"
export BLOOD_HOME="$sdk/blood" BLOOD_CC="$sdk/bin/clang-16" BLOOD_CPU=generic
export BLOOD_CACHE_DIR="$tmp/cache" BLOOD_CACHE_MAX_GB=2 BLOOD_VERSION=0.0.25
export DAILI_MINGW="$sdk" DAILI_CLANG="$BLOOD_CC" DAILI_CRT="$tmp/ms-abi.o"
# Child-only proxy cleanup: keep the build fully independent of ambient proxies.
unset HTTP_PROXY HTTPS_PROXY ALL_PROXY FTP_PROXY http_proxy https_proxy all_proxy ftp_proxy || true
export NO_PROXY=127.0.0.1,localhost

# Fail closed if the offline tools are incomplete. Never invoke a remote installer
# unless the caller explicitly opts in with DAILI_USE_ENSURE_TOOLCHAIN=1.
toolchain_ok=1
"$BLOOD_CC" --version >/dev/null 2>&1 || toolchain_ok=0
command -v lld-16 >/dev/null 2>&1 && lld-16 --version >/dev/null 2>&1 || toolchain_ok=0
"$BLOOD_HOME/blood" --version 2>/dev/null | grep -qF "blood $BLOOD_VERSION " || toolchain_ok=0
if [[ $toolchain_ok == 0 ]]; then
    if [[ ${DAILI_USE_ENSURE_TOOLCHAIN:-0} == 1 ]]; then
        echo "[package] SDK toolchain incomplete; running scripts/ensure-toolchain.sh as requested (may use apt-get/curl)." >&2
        sh "$root/scripts/ensure-toolchain.sh"
    else
        cat >&2 <<EOF
[package] SDK toolchain is incomplete (need $BLOOD_CC, lld-16 and blood $BLOOD_VERSION in $BLOOD_HOME).
[package] Expected an offline SDK at: $sdk
[package] Fix the SDK layout, or set DAILI_USE_ENSURE_TOOLCHAIN=1 to explicitly run
[package] scripts/ensure-toolchain.sh (that helper may invoke sudo apt-get and curl).
EOF
        exit 1
    fi
fi

cp -a "$sdk/seed" "$BLOOD_CACHE_DIR"
mkdir "$tmp/release"

# Blood emits MSVC COFF. Use the real x64 MinGW stack probe and define the
# conventional floating-point marker. Keep all application code in Blood.
"$BLOOD_CC" --target=x86_64-w64-windows-gnu -c -x assembler -o "$DAILI_CRT" - <<'ASM'
.section .drectve,"yn"
.ascii " /alternatename:__chkstk=___chkstk_ms"
.data
.globl _fltused
_fltused: .long 0x9875
ASM

cd "$root/daili-blood"
blood check --frozen
export BLOOD_CC="$root/scripts/windows-cc.py"
for app in cli desktop; do
    blood build "daili_${app}.main" --target windows-x64 --release --frozen \
        -o "$tmp/release/daili-$app.exe"
done
bundle_args=("$tmp/release" --out "$out")
if [[ -d "$sdk/licenses" ]]; then
    bundle_args+=(--licenses "$sdk/licenses")
fi
python3 "$root/scripts/windows-bundle.py" "${bundle_args[@]}"
