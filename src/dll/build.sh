#!/bin/sh
# Build the proxy winmm.dll (32-bit) with mingw-w64, plus the 字碼表 it reads.
# Output: build/winmm.dll, build/san6cht.tbl.
# The translated resources and exe strings need the decrypted exe image at work/dump/san6_dump.bin;
# the toolbar bitmaps come from the 繁中光碟版 exe at work/x_san6pk/SAN6.EXE.
set -e
cd "$(dirname "$0")"
mkdir -p build
python3 gen_forwards.py
python3 -I ../../tools/build_rsrc.py ../../work/dump/san6_dump.bin build/rsrc
python3 -I ../../tools/exe_tc.py ../../work/dump/san6_dump.bin build/exe_tc.h
python3 -I ../../tools/codetable.py build/san6cht.tbl
python3 -I ../../tools/cd_bitmaps.py ../../work/x_san6pk/SAN6.EXE ../../work/dump/san6_dump.bin build/bmp
cat build/rsrc/san6cht.rc build/bmp/bitmaps.rc > build/all.rc
i686-w64-mingw32-windres -c 65001 -I build/rsrc -I build/bmp build/all.rc -O coff -o build/rsrc.o
i686-w64-mingw32-gcc -O2 -Wall -Wextra -Wno-missing-field-initializers -Ibuild -shared -static-libgcc -o build/winmm.dll \
  san6cht.c codec.c forwards.S winmm.def build/rsrc.o \
  -lgdi32 -luser32 -lcomctl32 -lshell32 -Wl,--kill-at -Wl,--enable-stdcall-fixup
