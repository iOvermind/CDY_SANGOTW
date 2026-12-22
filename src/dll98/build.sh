#!/bin/sh
# Build the San1/San2 proxy winmm.dll (32-bit) with mingw-w64. Shares codec.c with ../dll.
# Output: build/winmm.dll (the game data comes from tools/build_pc98.sh).
set -e
cd "$(dirname "$0")"
mkdir -p build
python3 -I ../../tools/pc98_dll_codes.py build/codes98.h
python3 -I ../../tools/check_digests.py ui san98cht.c ../../original/San1/San1.exe ../../original/San2/San2.exe
i686-w64-mingw32-gcc -O2 -Wall -Wextra -Wno-missing-field-initializers -Wno-cast-function-type -I../dll -Ibuild -shared -static-libgcc \
  -o build/winmm.dll san98cht.c ../dll/codec.c ../dll/filter.c forwards.S winmm.def \
  -lgdi32 -luser32 -lshell32 -lcomctl32 -lddraw -Wl,--kill-at -Wl,--enable-stdcall-fixup
