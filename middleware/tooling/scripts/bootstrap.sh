#!/usr/bin/env bash
# Install the host toolchain used by `aiui build`/`verify`.
#
# Preferred: a normal system toolchain (gcc/clang, cmake, SDL2 dev).
# Fallback (no root): apt-get download + dpkg-deb -x into tools/sysroot, plus
# small wrappers in tools/bin.  Everything stays inside the workspace.
#
#   ./middleware/tooling/scripts/bootstrap.sh [--check]
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/../../.." && pwd)"
CHECK=0
[ "${1:-}" = "--check" ] && CHECK=1
LVGL_VERSION="${LVGL_VERSION:-9.5.0}"
TOOLS="$ROOT/tools"
SYS="$TOOLS/sysroot"
BIN="$TOOLS/bin"

say() { printf '[bootstrap] %s\n' "$*"; }
have() { command -v "$1" >/dev/null 2>&1; }

status() {
  local ok=1
  for c in gcc cmake make; do
    if "$BIN/$c" --version >/dev/null 2>&1 || have "$c"; then :; else echo "missing: $c"; ok=0; fi
  done
  if [ -f "$SYS/usr/include/SDL2/SDL.h" ] || [ -f /usr/include/SDL2/SDL.h ] || (have pkg-config && pkg-config --exists sdl2 2>/dev/null); then :; else echo "missing: SDL2 headers"; ok=0; fi
  if [ -f "$TOOLS/opt/lvgl-$LVGL_VERSION/lvgl.h" ]; then :; else echo "missing: LVGL $LVGL_VERSION"; ok=0; fi
  if [ -x "$TOOLS/npm/node_modules/.bin/lv_font_conv" ] || have lv_font_conv; then :; else echo "optional: lv_font_conv (font conversion falls back)"; fi
  [ "$ok" = 1 ] && say "toolchain OK" || say "toolchain incomplete"
  return $((1-ok))
}

if [ "$CHECK" = 1 ]; then status; exit $?; fi

mkdir -p "$TOOLS/opt" "$TOOLS/dl" "$TOOLS/debs" "$BIN"

# ---- 1) LVGL source ------------------------------------------------------
if [ ! -f "$TOOLS/opt/lvgl-$LVGL_VERSION/lvgl.h" ]; then
  say "fetching LVGL $LVGL_VERSION"
  curl -fsSL --max-time 300 -o "$TOOLS/dl/lvgl-$LVGL_VERSION.zip" \
    "https://codeload.github.com/lvgl/lvgl/zip/refs/tags/v$LVGL_VERSION"
  rm -rf "$TOOLS/opt/lvgl-$LVGL_VERSION"
  unzip -q -o "$TOOLS/dl/lvgl-$LVGL_VERSION.zip" -d "$TOOLS/opt"
  mv "$TOOLS/opt/lvgl-$LVGL_VERSION" "$TOOLS/opt/lvgl-$LVGL_VERSION" 2>/dev/null || true
  # codeload unpacks to lvgl-9.5.0/ which is exactly the target name.
fi

# ---- 2) host toolchain ---------------------------------------------------
if ! have gcc || ! have cmake || ! have make; then
  if ! have apt-get || ! have dpkg-deb; then
    say "no gcc/cmake and no apt; install a host toolchain manually"
    exit 1
  fi
  say "downloading portable compiler/cmake/SDL debs (no root)"
  PKGS="gcc-13 gcc-13-x86-64-linux-gnu cpp-13 cpp-13-x86-64-linux-gnu gcc-13-base \
    libc6 libc6-dev libgcc-13-dev libgcc-s1 libcc1-0 libgomp1 libasan8 linux-libc-dev \
    libisl23 libgmp10 libmpc3 libmpfr6 libzstd1 zlib1g \
    binutils binutils-common binutils-x86-64-linux-gnu libbinutils libsframe1 \
    make cmake cmake-data libarchive13t64 libcurl4t64 libjsoncpp25 librhash0 libuv1t64 \
    libsdl2-dev libsdl2-2.0-0"
  ( cd "$TOOLS/debs" && for p in $PKGS; do
      ls "$p"*.deb >/dev/null 2>&1 || apt-get download "$p" >/dev/null 2>&1 || true
    done )
  for d in "$TOOLS"/debs/*.deb; do dpkg-deb -x "$d" "$SYS" 2>/dev/null || true; done
  mkdir -p "$SYS/lib" "$SYS/lib64"
  ln -sfn ../usr/lib/x86_64-linux-gnu "$SYS/lib/x86_64-linux-gnu"
  ln -sfn ../usr/lib/x86_64-linux-gnu/ld-linux-x86-64.so.2 "$SYS/lib64/ld-linux-x86-64.so.2"

  cat > "$BIN/gcc" <<'WRAP'
#!/usr/bin/env bash
R="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"; S="$R/sysroot"
export PATH="$S/usr/bin:$PATH"
export LD_LIBRARY_PATH="$S/usr/lib/x86_64-linux-gnu:$S/lib/x86_64-linux-gnu${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
exec "$S/usr/bin/gcc-13" --sysroot="$S" -L/usr/lib/x86_64-linux-gnu -Wl,--allow-shlib-undefined "$@"
WRAP
  cat > "$BIN/cmake" <<'WRAP'
#!/usr/bin/env bash
R="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"; S="$R/sysroot"
export LD_LIBRARY_PATH="$S/usr/lib/x86_64-linux-gnu:$S/lib/x86_64-linux-gnu${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
export PATH="$S/usr/bin:$PATH"
exec "$S/usr/bin/cmake" "$@"
WRAP
  cat > "$BIN/ctest" <<'WRAP'
#!/usr/bin/env bash
R="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"; S="$R/sysroot"
export LD_LIBRARY_PATH="$S/usr/lib/x86_64-linux-gnu:$S/lib/x86_64-linux-gnu${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
exec "$S/usr/bin/ctest" "$@"
WRAP
  cat > "$BIN/make" <<'WRAP'
#!/usr/bin/env bash
R="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
exec "$R/sysroot/usr/bin/make" "$@"
WRAP
  chmod +x "$BIN"/*
fi

# ---- 3) optional font converter ------------------------------------------
if [ ! -x "$TOOLS/npm/node_modules/.bin/lv_font_conv" ] && have pnpm; then
  say "installing lv_font_conv (optional)"
  ( cd "$TOOLS" && mkdir -p npm && cd npm && pnpm init -y >/dev/null 2>&1 && pnpm add lv_font_conv@1.5.3 >/dev/null 2>&1 ) || true
fi

# ---- 4) headless browser (design stage) ---------------------------------
if ! have google-chrome && ! have chromium && ! have msedge && ! have brave-origin && ! have brave-browser; then
  say "WARNING: no Chrome/Edge/Chromium/Brave; design shots need one"
fi

status
