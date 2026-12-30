#!/bin/sh
# disks.h 算出的每片磁片檢查碼要和 tools/pc98_fd.py 一致，FD.bin 壞掉時要拒絕。
#   src/dll98/test_disks.sh <san1 FD.bin> <san2 FD.bin>
set -e
[ -f "$1" ] && [ -f "$2" ] || { sed -n 2,3p "$0"; exit 1; }
ROOT=$(cd "$(dirname "$0")/../.." && pwd)
OUT=$(mktemp -d)
trap 'rm -rf "$OUT"' EXIT
cc -std=c99 -O2 -Wall -Wextra -Werror -fsanitize=address,undefined -o "$OUT/test_disks" "$ROOT/src/dll98/test_disks.c"
N=1
for FD in "$1" "$2"; do
  KEY=$("$ROOT/.venv/bin/python" -I - "$ROOT" "$N" "$FD" "$OUT/want" <<'PY'
import sys
root, game, fd, want = sys.argv[1:]
sys.path.insert(0, root + '/tools')
import pc98_fd as f
key = f.key_of(f.resources(f'{root}/original/San{game}/San{game}.exe'))
disks = f.unpack_blob(open(fd, 'rb').read(), key)
open(want, 'w').writelines(f'{f.crc(disks[o:o + n]):08x}\n' for o, n in f.d88_disks(disks))
print(f'{f.seed(key, 0):x}')
PY
)
  "$OUT/test_disks" "$FD" "$KEY" > "$OUT/got"
  cmp "$OUT/want" "$OUT/got"
  echo "San$N: $(wc -l < "$OUT/got" | tr -d ' ') disks ok"
  N=$((N + 1))
done
