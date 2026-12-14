#!/bin/sh
# Builds the Termux (Android, AArch64) package of the A compiler.
#   packaging/termux/mkdeb-termux.sh OUT.deb VERSION_NAME VERSION_CODE
# Run from the repository root. Needs build/ac-arm64 (make build/ac-arm64) and dpkg-deb.
#
# build/ac-arm64 is a NATIVE AArch64 executable (the x86-64 compiler translated ahead of time by
# tools/ac-arm64/x2a.py), so the package has no dependencies and needs no emulator: `ac` runs directly
# on the phone and writes native programs, e.g.  ac -t android hello.a -o hello && ./hello
#
# TERMUX_PREFIX overrides the install prefix (only useful for testing the package contents).
set -eu
OUT=$1; VNAME=$2; VCODE=$3
VERSION="$VNAME-$VCODE"
PREFIX=${TERMUX_PREFIX:-/data/data/com.termux/files/usr}
DATE=$(LC_ALL=C date -R -u ${SOURCE_DATE_EPOCH:+-d "@$SOURCE_DATE_EPOCH"})
MAINTAINER=${MAINTAINER:-"Aytict (https://aytict.fi)"}
[ -x build/ac-arm64 ] || { echo "mkdeb-termux: build/ac-arm64 is missing (run make build/ac-arm64)" >&2; exit 1; }

STAGE_ROOT=$(mktemp -d "${TMPDIR:-/tmp}/a-termux-deb.XXXXXX")
trap 'rm -rf "$STAGE_ROOT"' EXIT
STAGE=$STAGE_ROOT/pkg
REL=${PREFIX#/}                                   # data/data/com.termux/files/usr
ROOT=$STAGE/$REL
DOC=$ROOT/share/doc/a-lang

mkdir -p "$STAGE/DEBIAN" "$ROOT/bin" "$ROOT/share/man/man1" "$ROOT/share/man/man7" \
         "$ROOT/share/bash-completion/completions" "$DOC/reference" "$DOC/examples"

install -m 0755 build/ac-arm64 "$ROOT/bin/ac"

gzip -9n -c docs/ac.1 > "$ROOT/share/man/man1/ac.1.gz"
gzip -9n -c docs/a.7 > "$ROOT/share/man/man7/a.7.gz"
install -m 0644 packaging/deb/ac.bash-completion "$ROOT/share/bash-completion/completions/ac"
install -m 0644 packaging/deb/copyright "$DOC/copyright"
sed -e "s/@PKG@/a-lang/; s/@VERSION@/$VERSION/; s/@VERSION_NAME@/$VNAME/; s/@VERSION_CODE@/$VCODE/; s/@DATE@/$DATE/" \
    packaging/deb/changelog | gzip -9n > "$DOC/changelog.gz"
install -m 0644 README.md "$DOC/README.md"
for f in docs/*.md; do install -m 0644 "$f" "$DOC/reference/"; done
cp -r examples/. "$DOC/examples/"
cat > "$DOC/README.termux" <<TXT
A compiler for Termux (AArch64)
===============================
  ac hello.a -o hello                  native ARM64 program for this device (default target)
  ./hello

ac is a native ARM64 program: nothing else needs to be installed. Documentation:
$PREFIX/share/doc/a-lang/reference, man ac, man a.
TXT

find "$STAGE" -type d -exec chmod 0755 {} +
find "$ROOT/share" -type f -exec chmod 0644 {} +
( cd "$STAGE" && find "$REL" -type f -exec md5sum {} + | sort -k2 ) > "$STAGE/DEBIAN/md5sums"
SIZE=$(du -sk --exclude=DEBIAN "$STAGE" | cut -f1)

cat > "$STAGE/DEBIAN/control" <<CTRL
Package: a-lang
Version: $VERSION
Section: devel
Priority: optional
Architecture: aarch64
Installed-Size: $SIZE
Maintainer: $MAINTAINER
Homepage: https://aytict.fi
Description: A - compiler for the A programming language (Termux, native ARM64)
 The A compiler, ac, compiles A source code directly to native executables
 without an external assembler, linker or C library. It writes static
 executables for Android/Termux (ARM64), Linux (x86-64, ARM64, RISC-V 64,
 LoongArch64) and Windows (x86-64).
 .
 This is a native AArch64 build of the compiler: it runs directly on the
 device with no emulator and no dependencies. Try: ac -t android hello.a -o
 hello && ./hello
CTRL
chmod 0644 "$STAGE/DEBIAN/control" "$STAGE/DEBIAN/md5sums"
mkdir -p "$(dirname "$OUT")"
dpkg-deb --root-owner-group -Zxz --build "$STAGE" "$OUT" >/dev/null
echo "$OUT"
