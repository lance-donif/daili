#!/usr/bin/env bash
# Linux x86_64 -> Windows x64, using only the local SDK and Blood sources.
set -euo pipefail
root=$(cd "$(dirname "$0")/.." && pwd)
sdk=${DAILI_SDK:-/workspace/.daili/windows-sdk}
if [[ -z ${DAILI_SDK:-} && -f "$root/../windows-sdk/sdk.sha256" ]]; then
    sdk=$root/../windows-sdk
fi
sdk=$(realpath -m "$sdk")
out=$(realpath -m "${1:-$root/dist}")
if [[ ! -f "$sdk/sdk.sha256" ]]; then
    echo "Set DAILI_SDK to the unpacked Daili Windows SDK directory." >&2
    exit 1
fi
(
    cd "$sdk"
    sha256sum --quiet -c sdk.sha256
)
tmp=$(mktemp -d /tmp/daili-win.XXXXXXXX)
trap 'rm -rf -- "$tmp"' EXIT
export PATH="$sdk/bin:$sdk/blood:/usr/bin:/bin"
export LD_LIBRARY_PATH="$sdk/lib"
export BLOOD_HOME="$sdk/blood" BLOOD_CC="$sdk/bin/clang-16" BLOOD_CPU=generic
export BLOOD_CACHE_DIR="$tmp/cache" BLOOD_CACHE_MAX_GB=2 BLOOD_VERSION=0.0.25
export DAILI_MINGW="$sdk" DAILI_CLANG="$BLOOD_CC" DAILI_CRT="$tmp/ms-abi.o"
cp -a "$sdk/seed" "$BLOOD_CACHE_DIR"
mkdir "$tmp/release"
# Fail closed if the offline tools are incomplete. Never invoke a remote installer.
"$BLOOD_CC" --version >/dev/null
lld-16 --version >/dev/null
"$BLOOD_HOME/blood" --version | grep -qF "blood $BLOOD_VERSION "
sh "$root/scripts/ensure-toolchain.sh"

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
python3 "$root/scripts/windows-bundle.py" "$tmp/release" "$sdk/licenses" "$out"

