"""Expand Microsoft COMPRESS.EXE (SZDD) files, the X.S6_ files on the San6 CDs.
Usage: python3 -I tools/szdd.py <in_dir> <out_dir>
Files that aren't SZDD are copied as-is. The missing last letter of the name comes from the header."""
import os, shutil, sys

# These CDs leave the missing-letter byte at 0, so fall back on the usual extension.
GUESS = {'S6': '', 'EX': 'E', 'DL': 'L', 'TT': 'E', 'WA': 'V', 'AV': 'I', 'IN': 'I'}
MAGIC = b'SZDD\x88\xf0\x27\x33'

def expand(data: bytes) -> bytes:
    assert data[:8] == MAGIC and data[8] == 0x41  # 'A' = LZSS variant
    size = int.from_bytes(data[10:14], 'little')
    win = bytearray(b' ' * 4096)
    pos, i, out = 4096 - 16, 14, bytearray()
    while i < len(data) and len(out) < size:
        flags = data[i]; i += 1
        for bit in range(8):
            if i >= len(data) or len(out) >= size:
                break
            if flags & (1 << bit):  # literal byte
                b = data[i]; i += 1
                out.append(b); win[pos] = b; pos = (pos + 1) & 0xFFF
            else:  # back-reference: 12-bit window position, 4-bit length + 3
                lo, hi = data[i], data[i + 1]; i += 2
                src, n = lo | ((hi & 0xF0) << 4), (hi & 0x0F) + 3
                for k in range(n):
                    b = win[(src + k) & 0xFFF]
                    out.append(b); win[pos] = b; pos = (pos + 1) & 0xFFF
    assert len(out) == size, (len(out), size)
    return bytes(out)

src, dst = sys.argv[1:3]
for root, _, files in os.walk(src):
    for name in files:
        p = os.path.join(root, name)
        rel = os.path.relpath(p, src)
        data = open(p, 'rb').read()
        if data[:8] == MAGIC:
            if rel.endswith('_'):
                ext = rel.rsplit('.', 1)[-1][:-1].upper()
                missing = chr(data[9]) if data[9] else GUESS.get(ext, '')
                rel = rel[:-1] + missing
            out = expand(data)
        else:
            out = data
        q = os.path.join(dst, rel.upper())
        os.makedirs(os.path.dirname(q), exist_ok=True)
        open(q, 'wb').write(out)
