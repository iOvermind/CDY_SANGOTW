#!/bin/sh
# Build the proxy winmm.dll (32-bit) with mingw-w64. Output: build/winmm.dll
# The translated resources need the decrypted exe image at work/dump/san6_dump.bin.
set -e
cd "$(dirname "$0")"
mkdir -p build
python3 gen_forwards.py
python3 -I ../../tools/build_rsrc.py ../../work/dump/san6_dump.bin build/rsrc
i686-w64-mingw32-windres -c 65001 build/rsrc/san6cht.rc -O coff -o build/rsrc.o
i686-w64-mingw32-gcc -O2 -Wall -Wextra -Wno-missing-field-initializers -shared -static-libgcc -o build/winmm.dll san6cht.c forwards.S winmm.def build/rsrc.o \
  -lgdi32 -luser32 -Wl,--kill-at -Wl,--enable-stdcall-fixup
