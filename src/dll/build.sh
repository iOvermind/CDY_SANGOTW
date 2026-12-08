#!/bin/sh
# Build the proxy winmm.dll (32-bit) with mingw-w64. Output: build/winmm.dll
set -e
cd "$(dirname "$0")"
mkdir -p build
python3 gen_forwards.py
i686-w64-mingw32-gcc -O2 -Wall -Wextra -Wno-missing-field-initializers -shared -static-libgcc -o build/winmm.dll san6cht.c forwards.S winmm.def \
  -lgdi32 -luser32 -Wl,--kill-at -Wl,--enable-stdcall-fixup
