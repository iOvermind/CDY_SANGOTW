#!/bin/sh
# Build the installer stub (no payload yet): src/setup/build/setup.exe. tools/setup_pack.py appends the files.
#   src/setup/build.sh <version>
set -e
cd "$(dirname "$0")"
mkdir -p build
i686-w64-mingw32-windres -c 65001 setup.rc -O coff -o build/rsrc.o
i686-w64-mingw32-gcc -O2 -Wall -Wextra -municode -mwindows -static -static-libgcc -DWINVER=0x0A00 -D_WIN32_WINNT=0x0A00 \
  "-DVERSION=\"${1:-0.0.0}\"" -o build/setup.exe setup.c patch.c build/rsrc.o -lgdiplus -ldwmapi -lgdi32 -lshell32 -lole32 -ladvapi32
