#!/bin/sh
# Builds the Termux (Android, AArch64) package of the A compiler.
#   packaging/termux/mkdeb-termux.sh OUT.deb VERSION_NAME VERSION_CODE
# Run from the repository root. Needs build/ac (make) and dpkg-deb.
#
# Why a wrapper: ac is itself x86-64 machine code (see README), so it cannot run natively on an ARM64
# phone. The package installs the compiler as $PREFIX/libexec/a/ac-x86_64 and a small shell script
# $PREFIX/bin/ac that starts it through qemu-user (Termux package qemu-user-x86-64). What ac WRITES is
# native: `ac -t android prog.a -o prog` produces an ARM64 executable that runs directly in Termux.
#
# TERMUX_PREFIX overrides the install prefix (only useful for testing the package contents).
set -eu
OUT=$1; VNAME=$2; VCODE=$3
VERSION="$VNAME-$VCODE"
PREFIX=${TERMUX_PREFIX:-/data/data/com.termux/files/usr}
DATE=$(LC_ALL=C date -R -u ${SOURCE_DATE_EPOCH:+-d "@$SOURCE_DATE_EPOCH"})
MAINTAINER=${MAINTAINER:-"Aytict (https://aytict.fi)"}
[ -x build/ac ] || { echo "mkdeb-termux: build/ac is missing (run make)" >&2; exit 1; }

STAGE_ROOT=$(mktemp -d "${TMPDIR:-/tmp}/a-termux-deb.XXXXXX")
trap 'rm -rf "$STAGE_ROOT"' EXIT
STAGE=$STAGE_ROOT/pkg
REL=${PREFIX#/}                                   # data/data/com.termux/files/usr
ROOT=$STAGE/$REL
DOC=$ROOT/share/doc/a-lang

mkdir -p "$STAGE/DEBIAN" "$ROOT/bin" "$ROOT/libexec/a" "$ROOT/share/man/man1" "$ROOT/share/man/man7" \
         "$ROOT/share/bash-completion/completions" "$DOC/reference" "$DOC/examples"

install -m 0755 build/ac "$ROOT/libexec/a/ac-x86_64"
strip "$ROOT/libexec/a/ac-x86_64"

cat > "$ROOT/bin/ac" <<WRAP
#!$PREFIX/bin/sh
# ac - the A compiler (https://aytict.fi). ac is an x86-64 program; on this ARM64 device it runs under qemu-user.
# The programs it compiles are native: ac -t android prog.a -o prog && ./prog
AC="$PREFIX/libexec/a/ac-x86_64"
for q in qemu-x86_64 qemu-x86_64-static; do
    if command -v "\$q" >/dev/null 2>&1; then exec "\$q" "\$AC" "\$@"; fi
done
echo "ac: qemu-x86_64 was not found. Install it with:  pkg install qemu-user-x86-64" >&2
exit 127
WRAP
chmod 0755 "$ROOT/bin/ac"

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
  pkg install qemu-user-x86-64         (installed automatically as a dependency)
  ac -t android hello.a -o hello       native ARM64 program for this device
  ./hello

ac itself is x86-64 code and runs through qemu-user, so it is slower than on a PC, but what it
produces is a normal static ARM64 executable. Documentation: $PREFIX/share/doc/a-lang/reference
and man ac, man a.
TXT

cat > "$STAGE/DEBIAN/postinst" <<POST
#!$PREFIX/bin/sh
if ! command -v qemu-x86_64 >/dev/null 2>&1; then
    echo "a-lang: note: ac needs qemu-x86_64 (pkg install qemu-user-x86-64)"
fi
exit 0
POST
chmod 0755 "$STAGE/DEBIAN/postinst"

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
Depends: qemu-user-x86-64
Description: A - compiler for the A programming language (Termux)
 The A compiler, ac, compiles A source code directly to native executables
 without an external assembler, linker or C library. It writes static
 executables for Android/Termux (ARM64), Linux (x86-64, ARM64, RISC-V 64,
 LoongArch64) and Windows (x86-64).
 .
 ac itself is written in x86-64 assembly. On an ARM64 device this package
 therefore installs it together with a small launcher that runs it through
 qemu-user (package qemu-user-x86-64). The programs ac produces are native
 ARM64 code and run without any emulation: ac -t android hello.a -o hello
CTRL
chmod 0644 "$STAGE/DEBIAN/control" "$STAGE/DEBIAN/md5sums"
mkdir -p "$(dirname "$OUT")"
dpkg-deb --root-owner-group -Zxz --build "$STAGE" "$OUT" >/dev/null
echo "$OUT"
