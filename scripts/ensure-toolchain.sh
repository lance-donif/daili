#!/bin/sh
set -eu

BLOOD_VERSION="${BLOOD_VERSION:-0.0.25}"
BLOOD_HOME="${BLOOD_HOME:-/tmp/blood}"
BLOOD_CACHE_DIR="${BLOOD_CACHE_DIR:-/tmp/blood-cache}"
BLOOD_CC="${BLOOD_CC:-/usr/bin/clang-16}"
USER_AGENT="Mozilla/5.0 (compatible; Google-Agent; +https://developers.google.com/crawling/docs/crawlers-fetchers/google-agent)"

need_clang_repair=0
if ! command -v "$BLOOD_CC" >/dev/null 2>&1; then
  need_clang_repair=1
elif ! "$BLOOD_CC" --version >/dev/null 2>&1; then
  need_clang_repair=1
elif ! command -v lld-16 >/dev/null 2>&1 || ! lld-16 --version >/dev/null 2>&1; then
  need_clang_repair=1
fi

if [ "$need_clang_repair" -eq 1 ]; then
  echo "[ensure-toolchain] Repairing clang-16 / lld-16 / LLVM-16 runtime libraries..."
  sudo apt-get update -qq
  sudo apt-get -f install -y -qq
  sudo apt-get install -y -qq clang-16 lld-16 libclang-cpp16 libllvm16
fi

"$BLOOD_CC" --version | head -n 1

need_blood_install=0
if [ ! -x "$BLOOD_HOME/blood" ]; then
  need_blood_install=1
elif ! "$BLOOD_HOME/blood" --version 2>/dev/null | grep -q "$BLOOD_VERSION"; then
  need_blood_install=1
fi

if [ "$need_blood_install" -eq 1 ]; then
  echo "[ensure-toolchain] Installing Blood ${BLOOD_VERSION} into ${BLOOD_HOME}..."
  mkdir -p "$BLOOD_HOME" "$BLOOD_CACHE_DIR"
  arch="$(uname -m)"
  case "$arch" in
    x86_64|amd64) target="linux-x86_64" ;;
    aarch64|arm64) target="linux-arm64" ;;
    *) echo "[ensure-toolchain] Unsupported architecture: $arch" >&2; exit 1 ;;
  esac
  tmp_tar="/tmp/blood-${BLOOD_VERSION}-${target}.tar.gz"
  url="https://github.com/anomalyco/blood/releases/download/v${BLOOD_VERSION}/blood-${BLOOD_VERSION}-${target}.tar.gz"
  curl -fL --retry 3 -A "$USER_AGENT" -o "$tmp_tar" "$url"
  tar -xzf "$tmp_tar" -C "$BLOOD_HOME" --strip-components=1 2>/dev/null || tar -xzf "$tmp_tar" -C "$BLOOD_HOME"
  rm -f "$tmp_tar"
fi

"$BLOOD_HOME/blood" --version
echo "[ensure-toolchain] OK: BLOOD_HOME=$BLOOD_HOME BLOOD_CC=$BLOOD_CC"
