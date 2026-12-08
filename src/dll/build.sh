#!/bin/sh
# Build the proxy winmm.dll (32-bit) with mingw-w64. Output: build/winmm.dll
set -e
cd "$(dirname "$0")"
mkdir -p build
i686-w64-mingw32-gcc -O2 -Wall -Wextra -Wno-missing-field-initializers -shared -static-libgcc -o build/winmm.dll san6cht.c winmm.def \
  -lgdi32 -luser32 -Wl,--kill-at -Wl,--enable-stdcall-fixup
