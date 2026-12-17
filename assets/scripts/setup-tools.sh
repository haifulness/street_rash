#!/usr/bin/env bash
# Install KTX-Software (ktx, toktx) into .tools/ktx without touching the system.
# Used by assets/scripts/optimize.mjs. Blender 5.x must be installed separately and on PATH.
set -euo pipefail

VERSION=4.4.2
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
DEST="$ROOT/.tools/ktx"
BASE="https://github.com/KhronosGroup/KTX-Software/releases/download/v$VERSION"

if [[ -x "$DEST/bin/ktx" ]] && "$DEST/bin/ktx" --version 2>/dev/null | grep -q "v$VERSION"; then
  echo "KTX-Software $VERSION already in $DEST"
  exit 0
fi

WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT
ARCH="$(uname -m)"
case "$(uname -s)" in
  Darwin)
    [[ "$ARCH" == "arm64" ]] || ARCH=x86_64
    PKG="KTX-Software-$VERSION-Darwin-$ARCH.pkg"
    curl -fsSL -o "$WORK/$PKG" "$BASE/$PKG"
    pkgutil --check-signature "$WORK/$PKG" | grep -q "signed by a developer certificate issued by Apple" \
      || { echo "unexpected signature on $PKG" >&2; exit 1; }
    pkgutil --expand-full "$WORK/$PKG" "$WORK/x"
    mkdir -p "$DEST/bin" "$DEST/lib"
    find "$WORK/x" -type f \( -name ktx -o -name toktx \) -path '*/bin/*' -exec cp {} "$DEST/bin/" \;
    find "$WORK/x" -name 'libktx*.dylib' -path '*/lib/*' -exec cp -P {} "$DEST/lib/" \;
    ;;
  Linux)
    [[ "$ARCH" == "aarch64" || "$ARCH" == "arm64" ]] && ARCH=arm64 || ARCH=x86_64
    TAR="KTX-Software-$VERSION-Linux-$ARCH.tar.bz2"
    curl -fsSL -o "$WORK/$TAR" "$BASE/$TAR"
    curl -fsSL -o "$WORK/$TAR.sha1" "$BASE/$TAR.sha1"
    (cd "$WORK" && echo "$(cut -d' ' -f1 "$TAR.sha1")  $TAR" | sha1sum -c -)
    tar -xjf "$WORK/$TAR" -C "$WORK"
    mkdir -p "$DEST/bin" "$DEST/lib"
    find "$WORK" -type f \( -name ktx -o -name toktx \) -path '*/bin/*' -exec cp {} "$DEST/bin/" \;
    find "$WORK" -name 'libktx.so*' -path '*/lib*' -exec cp -P {} "$DEST/lib/" \;
    ;;
  *) echo "unsupported OS: $(uname -s)" >&2; exit 1 ;;
esac

"$DEST/bin/ktx" --version
echo "installed into $DEST"
