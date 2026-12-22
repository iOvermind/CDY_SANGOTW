#!/bin/sh
# Check a built installer against a stage folder (tools/spike.sh's layout; the README.txt files that
# tools/release.sh adds need not be there), on the Mac: take the payload apart, compare each own file with
# the stage (a DLL's link time and checksum aside), make every patch output from original/ with patch.c and compare its SHA-256 with the stage's file, and check
# that every stage file of the installer's games is one or the other.
#   src/setup/check_setup.sh <setup.exe> <stage dir>
set -e
[ -f "$1" ] && [ -d "$2" ] || { sed -n 2,6p "$0"; exit 1; }
EXE=$(cd "$(dirname "$1")" && pwd)/$(basename "$1")
STAGE=$(cd "$2" && pwd)
cd "$(dirname "$0")/../.."
B=src/setup/build
TMP=$(mktemp -d)
trap 'rm -rf "$TMP"' EXIT
mkdir -p "$B"
clang -O2 -std=c99 -Wall -Wextra -Werror -o "$B/test_patch" src/setup/patch.c src/setup/test_patch.c
python3 -I tools/setup_pack.py unpack "$EXE" "$TMP/p"
"$B/test_patch" apply "$TMP/p" original "$STAGE"
.venv/bin/python -I - "$TMP/p" "$STAGE" <<'EOF'
import os, sys
sys.path.insert(0, "tools")
import patch_build
payload, stage = sys.argv[1:]
made = {}
for name in os.listdir(payload):
    if name.endswith(".sgp"):
        game = name[:-4]
        made[game] = {e["out"].lower() for e in patch_build.parse(open(os.path.join(payload, name), "rb").read())}


def unstamped(b):
    """A PE file with its link time (in the header and wherever else it is stamped) and checksum zeroed:
    every build of the same code has new ones."""
    if b[:2] != b"MZ":
        return b
    pe = int.from_bytes(b[0x3C:0x40], "little")
    b = bytearray(b.replace(b[pe + 8:pe + 12], bytes(4)))
    b[pe + 24 + 64:pe + 24 + 68] = bytes(4)
    return bytes(b)


bad = own = 0
for game in sorted(d for d in os.listdir(payload) if os.path.isdir(os.path.join(payload, d))):
    for top, _, files in os.walk(os.path.join(stage, game)):
        for f in files:
            rel = os.path.relpath(os.path.join(top, f), os.path.join(stage, game))
            if rel.replace(os.sep, "/").lower() in made.get(game, ()):
                continue
            p = os.path.join(payload, game, rel)
            if not os.path.isfile(p) or unstamped(open(p, "rb").read()) != unstamped(open(os.path.join(top, f), "rb").read()):
                print(f"  {game}/{rel}: not in the installer as it is in the stage")
                bad += 1
            own += 1
    for top, _, files in os.walk(os.path.join(payload, game)):
        for f in files:
            if f != "README.txt" and not os.path.isfile(os.path.join(stage, os.path.relpath(os.path.join(top, f), payload))):
                print(f"  {os.path.relpath(os.path.join(top, f), payload)}: in the installer, not in the stage")
                bad += 1
print(f"own files: {own} compared, {bad} differ")
sys.exit(1 if bad else 0)
EOF
