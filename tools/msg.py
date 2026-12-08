"""Records inside a San6 MESSAGE.S6 part: u16 count n, then n u16 offsets from the part start.
Record i spans offsets[i] .. offsets[i+1] (the last runs to the end of the part)."""
import os, sys
sys.path.insert(0, os.path.dirname(__file__))
import ls11

def records(part: bytes):
    n = int.from_bytes(part[:2], 'little')
    offs = [int.from_bytes(part[2 + 2 * i:4 + 2 * i], 'little') for i in range(n)] + [len(part)]
    assert offs[0] == 2 + 2 * n, (offs[0], n)
    return [part[offs[i]:offs[i + 1]] for i in range(n)]

def load(path):
    return [records(p) for p in ls11.unpack(open(path, 'rb').read())]
