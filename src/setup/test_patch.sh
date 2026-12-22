#!/bin/sh
# Build the patches from original/ and TARGETS (the release files as they install), apply them with
# patch.c and compare every output's SHA-256 with TARGETS; check sg_resource against tools/rsrc.py;
# compile patch.c for the installer.
#   src/setup/test_patch.sh TARGETS [PATCHDIR]     PATCHDIR defaults to src/setup/build/patch
set -e
cd "$(dirname "$0")/../.."
T=$1
P=${2:-src/setup/build/patch}
B=src/setup/build
mkdir -p "$B"
.venv/bin/python -I tools/patch_build.py build "$T" "$P"
clang -O2 -std=c99 -Wall -Wextra -Werror -o "$B/test_patch" src/setup/patch.c src/setup/test_patch.c
"$B/test_patch" apply "$P" original "$T"

want=$(.venv/bin/python -I -c '
import hashlib, sys
sys.path.insert(0, "tools")
import rsrc
d = open("original/San6WPK/San6WPK.exe", "rb").read()
b = next(b for t, n, _, b in rsrc.PE(d, mapped=False).resources() if (t, n) == (2, 125))
print(len(b), hashlib.sha256(b).hexdigest())')
got=$("$B/test_patch" resource original/San6WPK/San6WPK.exe 2 125)
echo "RT_BITMAP 125: $got"
[ "$got" = "$want" ] || { echo "sg_resource differs from tools/rsrc.py: $want"; exit 1; }

i686-w64-mingw32-gcc -O2 -std=c99 -Wall -Wextra -Werror -c -o "$B/patch.o" src/setup/patch.c
echo "patch.c builds for i686-w64-mingw32"
