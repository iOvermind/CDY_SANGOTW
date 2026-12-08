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


# ---- encoder -------------------------------------------------------------

class BitWriter:
    def __init__(self):
        self.out, self.acc, self.n = bytearray(), 0, 0
    def bits(self, value, count):
        for k in range(count - 1, -1, -1):
            self.acc = (self.acc << 1) | ((value >> k) & 1)
            self.n += 1
            if self.n == 8:
                self.out.append(self.acc); self.acc = self.n = 0
    def done(self):
        if self.n:
            self.out.append(self.acc << (8 - self.n))
        return bytes(self.out)

def put_code(w, v):
    # Inverse of code(): n-1 one bits and a zero (prefix value 2^n - 2), then v - (2^n - 2) in n bits.
    n = 1
    while v > (1 << (n + 1)) - 3:
        n += 1
    w.bits((1 << n) - 2, n)
    w.bits(v - ((1 << n) - 2), n)

def encode(data, dic, window=4096, max_len=256):
    inv = {b: i for i, b in reversed(list(enumerate(dic)))}
    w, i, heads = BitWriter(), 0, {}
    while i < len(data):
        best_len = best_back = 0
        if i + 3 <= len(data):
            for j in reversed(heads.get(data[i:i + 3], [])[-64:]):
                if i - j > window:
                    break
                n = 3
                while n < max_len and i + n < len(data) and data[j + n] == data[i + n]:
                    n += 1
                if n > best_len:
                    best_len, best_back = n, i - j
        if best_len >= 3:
            put_code(w, 256 + best_back); put_code(w, best_len - 3)
            step = best_len
        else:
            put_code(w, inv[data[i]]); step = 1
        for k in range(i, i + step):
            heads.setdefault(data[k:k + 3], []).append(k)
        i += step
    return w.done()

def pack(parts, dic):
    """Rebuild an LS11 file from raw parts with the given 256-byte dictionary."""
    assert len(dic) == 256 and len(set(dic)) == 256, 'dictionary must be a permutation of 0..255'
    blobs = []
    for p in parts:
        b = encode(p, dic)
        assert decode(b, len(p), dic) == p
        blobs.append(b if len(b) < len(p) else p)
    table = bytearray()
    off = 0x110 + 12 * len(parts) + 4
    for p, b in zip(parts, blobs):
        table += len(b).to_bytes(4, 'big') + len(p).to_bytes(4, 'big') + off.to_bytes(4, 'big')
        off += len(b)
    return b'LS11' + bytes(12) + bytes(dic) + bytes(table) + bytes(4) + b''.join(blobs)
