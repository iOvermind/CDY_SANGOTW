#!/bin/sh
# Build a game's patch from scratch and copy exactly the files a tester puts into the game folder:
#   tools/spike.sh san12|san3|san4|san5|san6 <dest>
# writes <dest>/<game folder>/ (San1 and San2, San3, San4WPK, San5WPK, San6WPK) and nothing else, so
# whatever is in it is meant to be copied over the game folder. README, previews and reports live
# outside it. Build logs and by-products (names_review.html, previews, *.tsv) stay in a scratch folder.
set -e
GAME=$1
DEST=$2
[ -n "$GAME" ] && [ -n "$DEST" ] || { sed -n 2,6p "$0"; exit 1; }
ROOT=$(cd "$(dirname "$0")/.." && pwd)
PY=$ROOT/.venv/bin/python
TMP=$(mktemp -d)
trap 'rm -rf "$TMP"' EXIT
mkdir -p "$DEST"
DEST=$(cd "$DEST" && pwd)
cd "$ROOT"

dll() { sh src/dll/build.sh "$@" > "$TMP/dll.log" 2>&1 || { tail -20 "$TMP/dll.log"; exit 1; }; }
launcher() { sh src/launcher/build.sh "$@" > "$TMP/launcher.log" 2>&1 || { tail -20 "$TMP/launcher.log"; exit 1; }; }
# pictures redrawn from the player's own exe or launcher, read by the DLL and the launcher proxy from
# <cht dir>/bmp and <cht dir>/launcher: pictures <build bmp dir> <dest dir>
pictures() { mkdir -p "$2"; find "$1" -maxdepth 1 -type f \( -name '*.bmp' -o -name '*.ico' \) -exec cp {} "$2/" \; ; }

case "$GAME" in
  san12)
    sh tools/build_pc98.sh "$TMP/pc98" > "$TMP/pc98.log" 2>&1 || { tail -20 "$TMP/pc98.log"; exit 1; }
    sh src/dll98/build.sh > "$TMP/dll98.log" 2>&1 || { tail -20 "$TMP/dll98.log"; exit 1; }
    for N in 1 2; do
      launcher san$N
      G=$DEST/San$N
      mkdir -p "$G/san${N}cht"
      cp src/dll98/build/winmm.dll src/launcher/build/san$N/winspool.drv "$G/"
      cp "$TMP/pc98/san$N/FD.bin" "$G/san${N}cht/"
      pictures src/launcher/build/san$N/bmp "$G/san${N}cht/launcher"
    done ;;
  san3|san4|san5)
    N=${GAME#san}
    DIR=San$N; [ "$N" = 3 ] || DIR=San${N}WPK
    dll "$GAME"; launcher "$GAME"
    B=src/dll/build/$GAME
    G=$DEST/$DIR
    mkdir -p "$G/${GAME}cht"
    PROXY=winmm.dll; [ "$GAME" = san4 ] && PROXY=ddraw.dll
    cp "$B/$PROXY" "$B/${GAME}cht.tbl" src/launcher/build/$GAME/winspool.drv "$G/"
    [ -f "$B/${GAME}zy.txt" ] && cp "$B/${GAME}zy.txt" "$G/"
    # only game data: build scripts leave other files in the same folder
    find "$B/${GAME}cht" -maxdepth 1 -type f \( -iname '*.S[0-9]' -o -iname '*.BMP' -o -iname 'NBDATA.*' \) \
      -exec cp {} "$G/${GAME}cht/" \;
    pictures src/launcher/build/$GAME/bmp "$G/${GAME}cht/launcher"
    [ "$GAME" = san3 ] && pictures "$B/bmp" "$G/san3cht/bmp"
    ;;
  san6)
    dll; launcher
    python3 -I tools/build_message.py original/San6WPK/MESSAGE.S6 "$TMP/msg" > "$TMP/msg.log" 2>&1
    "$PY" -I tools/build_names.py original/San6WPK "$TMP/names" > "$TMP/names.log" 2>&1
    "$PY" -I tools/sprite_images.py original/San6WPK "$TMP/spr" > "$TMP/spr.log" 2>&1
    "$PY" -I tools/san6_map_names.py original/San6WPK "$TMP/spr/TOSHI.S6" "$TMP/spr" > "$TMP/map.log" 2>&1
    "$PY" -I tools/title_image.py original/San6WPK "$TMP/title" > "$TMP/title.log" 2>&1
    cmp -s "$TMP/msg/san6cht.tbl" src/dll/build/san6cht.tbl && cmp -s "$TMP/names/san6cht.tbl" src/dll/build/san6cht.tbl \
      || { echo "san6cht.tbl differs between message, names and the DLL build"; exit 1; }
    G=$DEST/San6WPK
    mkdir -p "$G"
    cp src/dll/build/winmm.dll src/dll/build/san6cht.tbl src/launcher/build/winspool.drv "$TMP/msg/message.s6" "$G/"
    cp "$TMP/names/"*.[sS]6 "$TMP/spr/"*.[sS]6 "$TMP/title/setup.S6" "$G/"
    pictures src/dll/build/bmp "$G/san6cht/bmp"
    pictures src/launcher/build/bmp "$G/san6cht/launcher" ;;
  *)
    sed -n 2,6p "$0"; exit 1 ;;
esac
find "$DEST" -type f | sed "s#^$DEST/##" | sort
