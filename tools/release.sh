#!/bin/sh
# Package one product the way docs/rules/RELEASE_RULES.md §2.5 names it:
#   tools/release.sh san12|san3|san4|san5|san6|all <dest> [--publish]
# The version is the first block under [Unreleased] in docs/<product>/CHANGELOG.md.
# Writes <dest>/cdy_sangotw_<product>_v<version>_setup.exe and ..._sha256sums.txt. The installer holds our
# own files and a patch per game that makes the Chinese data from the player's Steam files
# (tools/patch_build.py, tools/setup_pack.py), so it carries no original game content; product all holds
# every game, the others only their own.
# --publish also tags <product>-v<version>, pushes the tag, creates the GitHub Release and
# re-checks the checksums against what was uploaded.
set -e
PRODUCT=$1
DEST=$2
PUBLISH=$3
[ -n "$PRODUCT" ] && [ -n "$DEST" ] || { sed -n 2,10p "$0"; exit 1; }
ROOT=$(cd "$(dirname "$0")/.." && pwd)
PY=$ROOT/.venv/bin/python
case "$PRODUCT" in
  all) PARTS="san12 san3 san4 san5 san6" ;;
  san12|san3|san4|san5|san6) PARTS=$PRODUCT ;;
  *) sed -n 2,10p "$0"; exit 1 ;;
esac

# version <product>, block <product>: from docs/<product>/CHANGELOG.md
version() {
  v=$(sed -n 's/^## \[\([0-9][^]]*\)\].*/\1/p' "$ROOT/docs/$1/CHANGELOG.md" | head -1)
  echo "$v" | grep -Eq '^(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)(-(alpha|beta|rc)\.[0-9]+)?$' \
    || { echo "docs/$1/CHANGELOG.md: version '$v' is not <major>.<minor>.<patch>[-rc.N]" >&2; exit 1; }
  echo "$v"
}
block() {
  awk -v v="$(version "$1")" 'index($0, "## [" v "]") == 1 { on = 1; next } on && /^(## \[|---)/ { exit } on { print }' \
    "$ROOT/docs/$1/CHANGELOG.md" | sed -e '/./,$!d'
}
[ -f "$ROOT/docs/$PRODUCT/CHANGELOG.md" ] || { echo "no docs/$PRODUCT/CHANGELOG.md"; exit 1; }
VERSION=$(version "$PRODUCT")
BLOCK=$(block "$PRODUCT")
[ -n "$BLOCK" ] || { echo "docs/$PRODUCT/CHANGELOG.md: empty [$VERSION] block"; exit 1; }
case "$VERSION" in 0.*|*-*) KIND=Pre-release ;; *) KIND=Release ;; esac
BASE=cdy_sangotw_${PRODUCT}_v$VERSION
TAG=$PRODUCT-v$VERSION
ARTIFACT=${BASE}_setup.exe

TMP=$(mktemp -d)
trap 'rm -rf "$TMP"' EXIT
mkdir -p "$DEST"
DEST=$(cd "$DEST" && pwd)
for P in $PARTS; do
  sh "$ROOT/tools/spike.sh" "$P" "$TMP/stage" > /dev/null
  # README.txt (docs/<part>/README.txt and the part's CHANGELOG block) goes into each game's cht folder
  case "$P" in
    san12) DIRS="San1/san1cht San2/san2cht" ;;
    san3) DIRS=San3/san3cht ;;
    *) DIRS=San${P#san}WPK/${P}cht ;;
  esac
  V=$(version "$P")
  { sed "s/{version}/$V/g" "$ROOT/docs/$P/README.txt"; printf '\n【這一版】\n%s\n' "$(block "$P")"; } > "$TMP/readme"
  for D in $DIRS; do
    mkdir -p "$TMP/stage/$D"
    python3 -I - "$TMP/readme" "$TMP/stage/$D/README.txt" <<'EOF'
import sys
text = open(sys.argv[1], encoding="utf-8").read().replace("\r\n", "\n").replace("\n", "\r\n")
open(sys.argv[2], "w", encoding="utf-8-sig", newline="").write(text)
EOF
  done
done
# no original Japanese with kana in our own files (tools/scan_jp.py; the emulator's labels come from the
# player's San1.exe and San2.exe, since the DLL knows them only by digest)
python3 -I "$ROOT/tools/check_digests.py" labels "$ROOT/src/dll98/san98cht.c" "$ROOT/original/San1/San1.exe" \
  "$ROOT/original/San2/San2.exe" > "$TMP/labels.txt"
FOUND=0
"$PY" -I "$ROOT/tools/scan_jp.py" "$TMP/stage" "$TMP/labels.txt" > "$TMP/scan.txt" || FOUND=1
grep -v '	kanji	' "$TMP/scan.txt"
[ $FOUND = 0 ] || { echo "original Japanese in our own files" >&2; exit 1; }
"$PY" -I "$ROOT/tools/patch_build.py" build "$TMP/stage" "$TMP/patch"
"$PY" -I "$ROOT/tools/patch_build.py" check "$TMP/stage" "$TMP/patch"
sh "$ROOT/src/setup/build.sh" "$VERSION"
python3 -I "$ROOT/tools/setup_pack.py" pack "$ROOT/src/setup/build/setup.exe" "$TMP/stage" "$TMP/patch" "$DEST/$ARTIFACT"
cd "$DEST"
shasum -a 256 "$ARTIFACT" > "${BASE}_sha256sums.txt"
cat "${BASE}_sha256sums.txt"

[ "$PUBLISH" = --publish ] || exit 0
cd "$ROOT"
[ -z "$(git status --porcelain)" ] || { echo "working tree not clean; the tag must name what was packaged"; exit 1; }
git tag -a "$TAG" -m "CDY_SANGOTW $PRODUCT v$VERSION $KIND"
git push origin "$TAG"
printf '《三國志中文化》(CDY_SANGOTW)\n\n%s\n' "$BLOCK" > "$TMP/body.md"
PRE=; [ "$KIND" = Pre-release ] && PRE=--prerelease
gh release create "$TAG" $PRE --title "CDY_SANGOTW $PRODUCT v$VERSION $KIND" --notes-file "$TMP/body.md" \
  "$DEST/$ARTIFACT" "$DEST/${BASE}_sha256sums.txt"
mkdir "$TMP/verify" && cd "$TMP/verify"
gh release download "$TAG"  --repo iOvermind/CDY_SANGOTW
shasum -a 256 -c "${BASE}_sha256sums.txt"
