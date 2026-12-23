#!/bin/sh
# Package the project's one release, the way docs/rules/RELEASE_RULES.md §2.1 names it:
#   tools/release.sh <dest> [--publish]
# The version is the first version block in docs/CHANGELOG.md. Writes <dest>/cdy_sangotw_v<version>.exe, the
# installer with every game in it, and <dest>/cdy_sangotw_v<version>_sha256sums.txt. The installer holds our own
# files and a patch per game that makes the Chinese data from the player's Steam files (tools/patch_build.py,
# tools/setup_pack.py), so it carries no original game content. The player ticks the games to install after
# the scan. Each game's README.txt is docs/readme/<part>.txt plus the version's CHANGELOG entries whose topic
# is the game's, 安裝程式 or 授權.
# --publish also tags v<version>, pushes the tag, creates the GitHub Release and
# re-checks the checksums against what was uploaded.
set -e
DEST=$1
PUBLISH=$2
[ -n "$DEST" ] || { sed -n 2,11p "$0"; exit 1; }
ROOT=$(cd "$(dirname "$0")/.." && pwd)
PY=$ROOT/.venv/bin/python
CHANGELOG=$ROOT/docs/CHANGELOG.md
PARTS="san12 san3 san4 san5 san6"
SHARED="安裝程式|授權"

# topic <part>: the CHANGELOG topic of a part's entries
topic() {
  case "$1" in
    san12) echo 三國志、三國志Ⅱ ;;
    san3) echo 三國志Ⅲ ;;
    san4) echo 三國志Ⅳ ;;
    san5) echo 三國志Ⅴ ;;
    san6) echo 三國志Ⅵ ;;
  esac
}
TOPICS=$SHARED$(for P in $PARTS; do printf '|%s' "$(topic "$P")"; done)

VERSION=$(sed -n 's/^## \[\([0-9][^]]*\)\].*/\1/p' "$CHANGELOG" | head -1)
echo "$VERSION" | grep -Eq '^(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)(-(alpha|beta|rc)\.[0-9]+)?$' \
  || { echo "docs/CHANGELOG.md: version '$VERSION' is not <major>.<minor>.<patch>[-rc.N]" >&2; exit 1; }
BLOCK=$(awk -v v="$VERSION" 'index($0, "## [" v "]") == 1 { on = 1; next } on && /^(## \[|---)/ { exit } on { print }' \
  "$CHANGELOG" | sed -e '/./,$!d')
[ -n "$BLOCK" ] || { echo "docs/CHANGELOG.md: empty [$VERSION] block"; exit 1; }
# entries: the block's lines kept for topics <a|b|...>, topic marks dropped; a category with none kept goes
entries() {
  printf '%s\n' "$BLOCK" | awk -v keep="|$1|" -v all="|$TOPICS|" '
    /^### / { head = $0; next }
    /^- / {
      t = $0
      if (!sub(/^- \*\*/, "", t) || !sub(/\*\*：.*/, "", t) || !index(all, "|" t "|")) {
        print "docs/CHANGELOG.md: entry without a listed topic: " $0 > "/dev/stderr"; bad = 1; exit 1
      }
      if (!index(keep, "|" t "|")) next
      if (head != "") { if (out) print ""; sub(/^### /, "", head); print head; head = "" }
      line = $0; sub(/^- \*\*/, "- ", line); sub(/\*\*：/, "：", line); print line; out = 1
      next
    }
    /./ { print; out = 1 }'
}
entries "$TOPICS" > /dev/null
case "$VERSION" in 0.*|*-*) KIND=Pre-release ;; *) KIND=Release ;; esac
BASE=cdy_sangotw_v$VERSION
TAG=v$VERSION
ARTIFACT=$BASE.exe

TMP=$(mktemp -d)
trap 'rm -rf "$TMP"' EXIT
mkdir -p "$DEST"
DEST=$(cd "$DEST" && pwd)
for P in $PARTS; do
  sh "$ROOT/tools/spike.sh" "$P" "$TMP/stage" > /dev/null
  # README.txt (docs/readme/<part>.txt and the version's entries for the game) goes into each game's cht folder
  case "$P" in
    san12) DIRS="San1/san1cht San2/san2cht" ;;
    san3) DIRS=San3/san3cht ;;
    *) DIRS=San${P#san}WPK/${P}cht ;;
  esac
  { sed "s/{version}/$VERSION/g" "$ROOT/docs/readme/$P.txt"
    printf '\n【這一版】\n%s\n' "$(entries "$SHARED|$(topic "$P")")"; } > "$TMP/readme"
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
git tag -a "$TAG" -m "CDY_SANGOTW v$VERSION $KIND"
git push origin "$TAG"
printf '《三國志中文化》(CDY_SANGOTW)\n\n%s\n' "$BLOCK" > "$TMP/body.md"
PRE=; [ "$KIND" = Pre-release ] && PRE=--prerelease
gh release create "$TAG" $PRE --title "CDY_SANGOTW v$VERSION $KIND" --notes-file "$TMP/body.md" \
  "$DEST/$ARTIFACT" "$DEST/${BASE}_sha256sums.txt"
mkdir "$TMP/verify" && cd "$TMP/verify"
gh release download "$TAG"  --repo iOvermind/CDY_SANGOTW
shasum -a 256 -c "${BASE}_sha256sums.txt"
