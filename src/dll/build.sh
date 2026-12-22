#!/bin/sh
# Build the proxy winmm.dll (32-bit) with mingw-w64, plus the 字碼表 it reads.
#   src/dll/build.sh        三國志Ⅵ: build/winmm.dll, build/san6cht.tbl
#   src/dll/build.sh san3   三國志Ⅲ: build/san3/winmm.dll, san3cht.tbl, san3cht/SCEDATA*.S3 and HEXINF.BMP
#   src/dll/build.sh san4   三國志Ⅳ: build/san4/ddraw.dll (Windows' compatibility layers keep a proxy winmm out), san4cht.tbl, san4cht/ (MESSAGE.S4, GRAPH.S4, ...)
#   src/dll/build.sh san5   三國志Ⅴ: build/san5/winmm.dll, san5cht.tbl, san5cht/ (MESSAGE.S5, SNDATA.S5, TAIKI.S5, BTNGRP.S5, MAP256.S5, MAINMAP.S5)
# The translated resources and exe strings need the decrypted exe image at work/dump/san6_dump.bin
# (san3_dump.bin). Pictures made from the exe's own (San6: toolbars and 登錄 icons with their lettering
# erased, which the DLL letters at run time from build/*_labels.h; San3: brush labels) are written to
# build/bmp/ (build/san3/bmp/) as <id>.bmp or .ico and not linked in: the DLL reads them from
# <game>\<TAG>\bmp\ (where tools/spike.sh, and later the installer, put them).
set -e
cd "$(dirname "$0")"
python3 gen_forwards.py
python3 gen_forwards.py ddraw
if [ "$1" = san3 ]; then
  OUT=build/san3
  mkdir -p $OUT
  python3 -I ../../tools/build_rsrc.py ../../work/dump/san3_dump.bin $OUT/rsrc ../../tools/data/san3_rsrc_tc.tsv san3cht.rc
  python3 -I ../../tools/san3_build.py table $OUT/san3cht.tbl
  python3 -I ../../tools/san3_build.py header ../../work/dump/san3_dump.bin $OUT/exe_tc.h
  python3 -I ../../tools/check_digests.py header $OUT/exe_tc.h ../../work/dump/san3_dump.bin
  python3 -I ../../tools/san3_build.py scedata ../../original/San3 $OUT/san3cht
  rm -rf $OUT/bmp
  ../../.venv/bin/python -I ../../tools/san3_images.py ../../original/San3 ../../work/dump/san3_dump.bin $OUT
  i686-w64-mingw32-windres -c 65001 -I $OUT/rsrc $OUT/rsrc/san3cht.rc -O coff -o $OUT/rsrc.o
  i686-w64-mingw32-gcc -O2 -Wall -Wextra -Wno-missing-field-initializers -I$OUT -shared -static-libgcc -o $OUT/winmm.dll \
    '-DGAME_EXE="San3.exe"' '-DTAG="san3cht"' '-DDUMP="san3_dump.bin"' -DSAN3 \
    san6cht.c codec.c forwards.S winmm.def $OUT/rsrc.o \
    -lgdi32 -luser32 -lcomctl32 -lshell32 -limm32 -Wl,--kill-at -Wl,--enable-stdcall-fixup
  exit
fi
if [ "$1" = san4 ]; then
  OUT=build/san4
  mkdir -p $OUT
  python3 -I ../../tools/build_rsrc.py ../../work/dump/san4_dump.bin $OUT/rsrc ../../tools/data/san4_rsrc_tc.tsv san4cht.rc
  python3 -I ../../tools/san4_build.py data $OUT
  ../../.venv/bin/python -I ../../tools/san4_graph.py ../../original/San4WPK $OUT
  ../../.venv/bin/python -I ../../tools/san4_pictures.py ../../original/San4WPK $OUT
  ../../.venv/bin/python -I ../../tools/san4_plate.py ../../original/San4WPK $OUT
  ../../.venv/bin/python -I ../../tools/san4_citymap.py ../../original/San4WPK $OUT
  python3 -I ../../tools/san4_build.py header ../../work/dump/san4_dump.bin $OUT/exe_tc.h
  python3 -I ../../tools/check_digests.py header $OUT/exe_tc.h ../../work/dump/san4_dump.bin
  i686-w64-mingw32-windres -c 65001 -I $OUT/rsrc $OUT/rsrc/san4cht.rc -O coff -o $OUT/rsrc.o
  i686-w64-mingw32-gcc -O2 -Wall -Wextra -Wno-missing-field-initializers -I$OUT -shared -static-libgcc -o $OUT/ddraw.dll \
    '-DGAME_EXE="San4WPK.exe"' '-DTAG="san4cht"' '-DDUMP="san4_dump.bin"' -DPROXY_DDRAW -DSAN4 \
    san6cht.c codec.c filter.c forwards_ddraw.S ddraw.def $OUT/rsrc.o \
    -lgdi32 -luser32 -lcomctl32 -lshell32 -limm32 -Wl,--kill-at -Wl,--enable-stdcall-fixup
  exit
fi
if [ "$1" = san5 ]; then
  OUT=build/san5
  mkdir -p $OUT
  python3 -I ../../tools/build_rsrc.py ../../work/dump/san5_dump.bin $OUT/rsrc ../../tools/data/san5_rsrc_tc.tsv san5cht.rc
  ../../.venv/bin/python -I ../../tools/san5_build.py data $OUT
  ../../.venv/bin/python -I ../../tools/san5_build.py header ../../work/dump/san5_dump.bin $OUT/exe_tc.h
  python3 -I ../../tools/check_digests.py header $OUT/exe_tc.h ../../work/dump/san5_dump.bin
  mv $OUT/san5cht/san5cht.tbl $OUT/san5cht.tbl
  ../../.venv/bin/python -I ../../tools/san5_buttons.py ../../original/San5WPK $OUT
  ../../.venv/bin/python -I ../../tools/san5_citymap.py ../../original/San5WPK $OUT
  ../../.venv/bin/python -I ../../tools/san5_mainwin.py ../../original/San5WPK $OUT
  i686-w64-mingw32-windres -c 65001 -I $OUT/rsrc $OUT/rsrc/san5cht.rc -O coff -o $OUT/rsrc.o
  i686-w64-mingw32-gcc -O2 -Wall -Wextra -Wno-missing-field-initializers -I$OUT -shared -static-libgcc -o $OUT/winmm.dll \
    '-DGAME_EXE="San5WPK.exe"' '-DTAG="san5cht"' '-DDUMP="san5_dump.bin"' -DSAN5 \
    san6cht.c codec.c filter.c forwards.S winmm.def $OUT/rsrc.o \
    -lgdi32 -luser32 -lcomctl32 -lshell32 -limm32 -Wl,--kill-at -Wl,--enable-stdcall-fixup
  exit
fi
mkdir -p build
python3 -I ../../tools/build_rsrc.py ../../work/dump/san6_dump.bin build/rsrc
python3 -I ../../tools/exe_tc.py ../../work/dump/san6_dump.bin build/exe_tc.h
python3 -I ../../tools/check_digests.py header build/exe_tc.h ../../work/dump/san6_dump.bin
python3 -I ../../tools/codetable.py build/san6cht.tbl
python3 -I ../../tools/zhuyin.py strokes build/stroke_table.h
rm -rf build/bmp
../../.venv/bin/python -I ../../tools/san6_toolbars.py ../../original/San6WPK/San6WPK.exe build/bmp build/toolbar_labels.h
../../.venv/bin/python -I ../../tools/san6_icons.py ../../work/dump/san6_dump.bin build/bmp build/icon_labels.h
i686-w64-mingw32-windres -c 65001 -I build/rsrc build/rsrc/san6cht.rc -O coff -o build/rsrc.o
i686-w64-mingw32-gcc -O2 -Wall -Wextra -Wno-missing-field-initializers -Ibuild -shared -static-libgcc -o build/winmm.dll \
  san6cht.c codec.c filter.c forwards.S winmm.def build/rsrc.o \
  -lgdi32 -luser32 -lcomctl32 -lshell32 -limm32 -Wl,--kill-at -Wl,--enable-stdcall-fixup
