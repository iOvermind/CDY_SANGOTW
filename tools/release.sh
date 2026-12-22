#!/bin/sh
# Package one product the way docs/rules/RELEASE_RULES.md §2.5 names it:
#   tools/release.sh san12|san3|san4|san5|san6|all <dest> [--publish]
# The version is the first block under [Unreleased] in docs/<product>/CHANGELOG.md.
# Writes <dest>/cdy_sangotw_<product>_v<version>_portable.zip and ..._sha256sums.txt;
# product all is the installer for every game, cdy_sangotw_all_v<version>_setup.exe.
# --publish also tags <product>-v<version>, pushes the tag, creates the GitHub Release and
# re-checks the checksums against what was uploaded.
set -e
PRODUCT=$1
DEST=$2
PUBLISH=$3
[ -n "$PRODUCT" ] && [ -n "$DEST" ] || { sed -n 2,8p "$0"; exit 1; }
ROOT=$(cd "$(dirname "$0")/.." && pwd)
LOG=$ROOT/docs/$PRODUCT/CHANGELOG.md
[ -f "$LOG" ] || { echo "no $LOG"; exit 1; }

VERSION=$(sed -n 's/^## \[\([0-9][^]]*\)\].*/\1/p' "$LOG" | head -1)
echo "$VERSION" | grep -Eq '^(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)(-(alpha|beta|rc)\.[0-9]+)?$' \
  || { echo "$LOG: version '$VERSION' is not <major>.<minor>.<patch>[-rc.N]"; exit 1; }
BLOCK=$(awk -v v="$VERSION" 'index($0, "## [" v "]") == 1 { on = 1; next } on && /^(## \[|---)/ { exit } on { print }' "$LOG" | sed -e '/./,$!d')
[ -n "$BLOCK" ] || { echo "$LOG: empty [$VERSION] block"; exit 1; }
case "$VERSION" in 0.*|*-*) KIND=Pre-release ;; *) KIND=Release ;; esac
BASE=cdy_sangotw_${PRODUCT}_v$VERSION
TAG=$PRODUCT-v$VERSION

TMP=$(mktemp -d)
trap 'rm -rf "$TMP"' EXIT
mkdir -p "$DEST"
DEST=$(cd "$DEST" && pwd)
if [ "$PRODUCT" = all ]; then
  for P in san12 san3 san4 san5 san6; do sh "$ROOT/tools/spike.sh" "$P" "$TMP/stage" > /dev/null; done
  sh "$ROOT/src/setup/build.sh" "$VERSION"
  python3 -I "$ROOT/tools/setup_pack.py" "$ROOT/src/setup/build/setup.exe" "$TMP/stage" "$DEST/${BASE}_setup.exe"
  ARTIFACT=${BASE}_setup.exe
else
  sh "$ROOT/tools/spike.sh" "$PRODUCT" "$TMP/stage" > /dev/null
  { sed "s/{version}/$VERSION/" "$ROOT/docs/$PRODUCT/README.txt"; printf '\n【這一版】\n%s\n' "$BLOCK"; } > "$TMP/readme"
  python3 -I - "$TMP/readme" "$TMP/stage/README.txt" <<'EOF'
import sys
text = open(sys.argv[1], encoding="utf-8").read().replace("\r\n", "\n").replace("\n", "\r\n")
open(sys.argv[2], "w", encoding="utf-8-sig", newline="").write(text)
EOF
  python3 -I - "$TMP/stage" "$DEST/${BASE}_portable.zip" <<'EOF'
import os, sys, zipfile
stage, out = sys.argv[1:]
with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
    for top, dirs, files in os.walk(stage):
        dirs.sort()
        for f in sorted(files):
            p = os.path.join(top, f)
            z.write(p, os.path.relpath(p, stage))
EOF
  ARTIFACT=${BASE}_portable.zip
fi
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
