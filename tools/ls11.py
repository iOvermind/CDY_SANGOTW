"""KOEI LS11 container: header 'LS11', 256-byte dictionary at 0x10, then big-endian
(compressed size, original size, offset) triples up to the first blob, then bitstreams.
Usage: python3 -I tools/ls11.py <file.s6> <out_dir>   writes out_dir/000.bin, 001.bin, ..."""
import os, sys

class Bits:
    def __init__(self, data):
        self.d, self.i, self.n = data, 0, 0
    def bit(self):
        b = (self.d[self.i] >> (7 - self.n)) & 1
        self.n += 1
        if self.n == 8:
            self.n, self.i = 0, self.i + 1
        return b

def code(bits):
    # Unary-length prefix ending in a 0 bit, then that many more bits; the value is the sum.
    a = count = 0
    while True:
        b = bits.bit(); a = (a << 1) | b; count += 1
        if not b:
            break
    c = 0
    for _ in range(count):
        c = (c << 1) | bits.bit()
    return a + c

def decode(blob, size, dic):
    bits, out = Bits(blob), bytearray()
    while len(out) < size:
        c = code(bits)
        if c < 256:
            out.append(dic[c])
        else:
            back, n = c - 256, code(bits) + 3
            for _ in range(n):
                out.append(out[-back])
    return bytes(out[:size])

def entries(data):
    assert data[:4] == b'LS11'
    # The table has no reliable terminator: it ends where the first blob begins.
    p, first = 0x110, int.from_bytes(data[0x118:0x11c], 'big')
    while p + 12 <= first:
        csize, size, off = (int.from_bytes(data[p + k:p + k + 4], 'big') for k in (0, 4, 8))
        if csize == 0 and size == 0:
            return
        yield csize, size, off
        p += 12

def unpack(data):
    dic = data[0x10:0x110]
    for csize, size, off in entries(data):
        blob = data[off:off + csize]
        yield blob if csize == size else decode(blob, size, dic)

if __name__ == '__main__':
    data = open(sys.argv[1], 'rb').read()
    os.makedirs(sys.argv[2], exist_ok=True)
    for k, part in enumerate(unpack(data)):
        open(os.path.join(sys.argv[2], f'{k:03d}.bin'), 'wb').write(part)
        print(k, len(part))
