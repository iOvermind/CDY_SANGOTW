#!/bin/sh
# Build the San5 proxy winmm.dll (32-bit) with mingw-w64, plus the spike MESSAGE.S5 and 字碼表.
# Shares codec.c and the winmm forwards (forwards.S, winmm.def) with the San6 DLL in ../dll.
# Output: build/winmm.dll, build/san5cht.tbl, build/MESSAGE.S5 (tools/san5_spike.py).
set -e
cd "$(dirname "$0")"
mkdir -p build
python3 -I ../../tools/san5_spike.py ../../original/San5WPK/MESSAGE.S5 build
i686-w64-mingw32-gcc -O2 -Wall -Wextra -Wno-missing-field-initializers -I../dll -Ibuild -shared -static-libgcc \
  -o build/winmm.dll san5cht.c ../dll/codec.c ../dll/forwards.S ../dll/winmm.def \
  -lgdi32 -luser32 -lshell32 -Wl,--kill-at -Wl,--enable-stdcall-fixup
