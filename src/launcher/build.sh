#!/bin/sh
# Build the proxy winspool.drv (32-bit) for San6WPK_Launcher.exe with mingw-w64, then check it.
# Output: build/winspool.drv, to sit next to San6WPK_Launcher.exe. Needs the repo's .venv (Pillow).
set -e
cd "$(dirname "$0")"
ROOT=../..
PY=$ROOT/.venv/bin/python
EXE=$ROOT/original/San6WPK/San6WPK_Launcher.exe
mkdir -p build
python3 -I gen_forwards.py
$PY -I $ROOT/tools/build_rsrc.py $EXE build/rsrc $ROOT/tools/data/launcher_tc.tsv launcher.rc
$PY -I $ROOT/tools/launcher_bitmaps.py build $EXE build/bmp
cat build/rsrc/launcher.rc build/bmp/bitmaps.rc > build/launcher.rc
i686-w64-mingw32-windres -c 65001 -I build/rsrc -I build/bmp build/launcher.rc -O coff -o build/rsrc.o
i686-w64-mingw32-gcc -O2 -Wall -Wextra -Wno-missing-field-initializers -shared -static-libgcc \
  -o build/winspool.drv launcher.c forwards.S winspool.def build/rsrc.o -luser32 -Wl,--kill-at
$PY -I $ROOT/tools/check_rsrc.py $EXE build/winspool.drv launcher.c $ROOT/tools/data/launcher_tc.tsv
$PY -I check.py $EXE $ROOT/original/San6WPK/San6WPK.exe build/winspool.drv winspool.def
