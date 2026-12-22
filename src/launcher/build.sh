#!/bin/sh
# Build the proxy winspool.drv (32-bit) for a launcher with mingw-w64, then check it.
#   src/launcher/build.sh          San6WPK_Launcher.exe -> build/winspool.drv
#   src/launcher/build.sh san1     San1_Launcher.exe    -> build/san1/winspool.drv (also san2, san3, san4, san5)
# San1-San5 share San6's launcher text (tools/data/launcher_tc.tsv); their own title strings come from
# tools/data/launcher_sanN_tc.tsv, and their background (no Japanese) stays the exe's. The output sits next to
# the launcher. The Chinese buttons (and San6's background) are redrawn from each launcher's own bitmaps into
# $OUT/bmp/<name>.bmp; they are not linked in: the proxy reads them from <game>\sanNcht\launcher\ (where
# tools/spike.sh, and later the installer, put them). Needs the repo's .venv (Pillow).
set -e
cd "$(dirname "$0")"
ROOT=../..
PY=$ROOT/.venv/bin/python
case "$1" in
  san1|san2|san3|san4|san5)
    N=${1#san}; DIR=$ROOT/original/San$N; EXE=$DIR/San${N}_Launcher.exe; GAME=$DIR/San$N.exe
    if [ $N = 4 ] || [ $N = 5 ]; then DIR=$ROOT/original/San${N}WPK; EXE=$DIR/San${N}WPK_Launcher.exe; GAME=$DIR/San${N}WPK.exe; fi
    NAME=$(basename $EXE .exe)
    OUT=build/$1; BG=keep; DEFS="-DLAUNCHER=\\\"$NAME\\\" -DLOGNAME=\\\"san${N}launcher\\\" -DCHT=\\\"san${N}cht\\\""
    TSV=$OUT/launcher_tc.tsv
    [ $N = 4 ] && DEFS="$DEFS -DNO_256COLOR"
    mkdir -p $OUT
    python3 -I - $ROOT/tools/data/launcher_tc.tsv $ROOT/tools/data/launcher_$1_tc.tsv $TSV <<'PY'
import sys
base, own, out = sys.argv[1:]
rows = {}
for path in (base, own):
    lines = open(path, encoding='utf-8').read().splitlines()
    rows.update((l.split('\t', 1)[0], l) for l in lines[1:])
open(out, 'w', encoding='utf-8').write('id\tjp\ttc\n' + '\n'.join(rows.values()) + '\n')
PY
    ;;
  *)
    EXE=$ROOT/original/San6WPK/San6WPK_Launcher.exe; GAME=$ROOT/original/San6WPK/San6WPK.exe
    OUT=build; BG=title; DEFS=; TSV=$ROOT/tools/data/launcher_tc.tsv
    ;;
esac
mkdir -p $OUT
python3 -I gen_forwards.py
$PY -I $ROOT/tools/build_rsrc.py $EXE $OUT/rsrc $TSV launcher.rc
rm -rf $OUT/bmp
$PY -I $ROOT/tools/launcher_bitmaps.py build $EXE $OUT/bmp $BG
i686-w64-mingw32-windres -c 65001 -I $OUT/rsrc $OUT/rsrc/launcher.rc -O coff -o $OUT/rsrc.o
eval i686-w64-mingw32-gcc -O2 -Wall -Wextra -Wno-missing-field-initializers $DEFS -shared -static-libgcc \
  -o $OUT/winspool.drv launcher.c forwards.S winspool.def $OUT/rsrc.o -luser32 -lgdi32 -ladvapi32 -Wl,--kill-at
$PY -I $ROOT/tools/check_rsrc.py $EXE $OUT/winspool.drv launcher.c $TSV
$PY -I check.py $EXE $GAME $OUT/winspool.drv winspool.def $OUT/bmp $BG
