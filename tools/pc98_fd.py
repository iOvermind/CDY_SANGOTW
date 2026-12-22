"""The game disks of the Steam San1/San2 PC-98 emulators: the exe's BIN/FD resource, read and rebuilt.

  python tools/pc98_fd.py unpack EXE OUTDIR            disk0.raw, disk1.raw, ... (1024-byte sectors in C/H/R order)
  python tools/pc98_fd.py pack EXE OUT RAW0 RAW1 ...   FD resource holding these disks, the exe's D88 layout kept

A BIN resource is u32 version 1, u32 size, u32 CRC, u8 salt, then the body: LZSS (4 KB ring from 0xFEE,
matches of 3-18) under three layers of encryption keyed by the salt and, for FD, the title in BIN/CFG
(docs/notes/san1-survey.md). FD is the disks as D88 images one after another. pack keeps every D88 header
and sector header and replaces the sector data; it stores the LZSS as literals only, which the exe decodes
the same (checked against the exe's own decoder in the survey). The exe on disk is only read."""
import os, struct, sys
import pefile

M = 0xFFFFFFFF
_T = []
for i in range(256):
    c = i << 24
    for _ in range(8):
        c = ((c << 1) ^ 0x04C11DB7) & M if c & 0x80000000 else (c << 1) & M
    _T.append(c)


def crc(d):
    c = M
    for x in d:
        c = ((c << 8) & M) ^ _T[(c >> 24) ^ x]
    return ~c & M


def seed(key, salt):
    a = 0
    if key:
        a = 0xFF
        for k in key:
            a ^= k
    return ~(a ^ salt) & 0xFF


def keystream(n, s):
    e = s
    for _ in range(n):
        e = ((e << 12) + 0x24D69) % 0xAE529
        c = (e << 8) & M
        hi = (c * 0x77F2655B) >> 32
        c = (((c - hi) & M) >> 1) + hi
        yield (c >> 19) & 0xFF


def decrypt(b, key, salt):
    s = seed(key, salt)
    b = bytearray(x ^ k for x, k in zip(b, keystream(len(b), s)))
    r = (s >> 2) & 7
    for i, x in enumerate(b):
        b[i] = ((x << r) | (x >> (8 - r))) & 0xFF if r else x
        r = (x >> 2) & 7
    p = s
    for i, x in enumerate(b):
        b[i] = x ^ p
        p = x
    return bytes(b)


def encrypt(p, key, salt):
    s = seed(key, salt)
    b = bytearray(len(p))
    prev = s
    for i, x in enumerate(p):
        prev = b[i] = x ^ prev
    r = (s >> 2) & 7
    for i, y in enumerate(b):
        x = ((y >> r) | (y << (8 - r))) & 0xFF if r else y
        b[i] = x
        r = (x >> 2) & 7
    return bytes(x ^ k for x, k in zip(b, keystream(len(b), s)))


def lzss_decode(src, size):
    ring = bytearray(4096)
    r, out, i, flags = 0xFEE, bytearray(), 0, 0
    while len(out) < size and i < len(src):
        flags >>= 1
        if not flags & 0x100:
            flags = src[i] | 0xFF00
            i += 1
        if flags & 1:
            c = src[i]
            i += 1
            out.append(c)
            ring[r] = c
            r = (r + 1) & 0xFFF
        else:
            lo, hi = src[i], src[i + 1]
            i += 2
            pos, n = lo | ((hi & 0xF0) << 4), (hi & 0xF) + 3
            for k in range(n):
                c = ring[(pos + k) & 0xFFF]
                out.append(c)
                ring[r] = c
                r = (r + 1) & 0xFFF
    return bytes(out[:size])


def lzss_literal(data):
    out = bytearray()
    for i in range(0, len(data), 8):
        ch = data[i:i + 8]
        out.append((1 << len(ch)) - 1)
        out += ch
    return bytes(out)


def resources(exe):
    pe = pefile.PE(exe)
    out = {}
    for t in pe.DIRECTORY_ENTRY_RESOURCE.entries:
        if str(t.name) == 'BIN':
            for n in t.directory.entries:
                e = n.directory.entries[0].data.struct
                out[str(n.name)] = pe.get_data(e.OffsetToData, e.Size)
    return out


def unpack_blob(blob, key):
    _v, size, ck = struct.unpack_from('<III', blob)
    out = lzss_decode(decrypt(blob[13:], key, blob[12]), size)
    assert len(out) == size and crc(out) == ck, 'BIN resource does not decode'
    return out


def pack_blob(data, key, salt):
    return struct.pack('<IIIB', 1, len(data), crc(data), salt) + encrypt(lzss_literal(data), key, salt)


def key_of(res):
    cfg = unpack_blob(res['CFG'], None)
    return cfg[4:cfg.index(0, 4)]


def d88_disks(fd):
    """[(offset, size)] of the D88 images in FD."""
    out, o = [], 0
    while o < len(fd):
        size = struct.unpack_from('<I', fd, o + 0x1C)[0]
        out.append((o, size))
        o += size
    return out


def sectors(fd, o):
    """{(C, H, R): (data offset, length)} of the D88 image at o."""
    out = {}
    for t in struct.unpack_from('<164I', fd, o + 0x20):
        if not t:
            continue
        p = o + t
        for _ in range(struct.unpack_from('<H', fd, p + 4)[0]):
            c, h, r = fd[p], fd[p + 1], fd[p + 2]
            n = struct.unpack_from('<H', fd, p + 14)[0]
            out[(c, h, r)] = (p + 16, n)
            p += 16 + n
    return out


def disks(exe):
    """[raw image] of the game disks in the exe, sectors in order."""
    res = resources(exe)
    fd = unpack_blob(res['FD'], key_of(res))
    out = []
    for o, _ in d88_disks(fd):
        s = sectors(fd, o)
        out.append(b''.join(fd[p:p + n] for p, n in (s[c] for c in sorted(s))))
    return out


def unpack(exe, outdir):
    os.makedirs(outdir, exist_ok=True)
    for k, raw in enumerate(disks(exe)):
        with open(os.path.join(outdir, f'disk{k}.raw'), 'wb') as f:
            f.write(raw)
        print(f'disk{k}.raw {len(raw)} bytes')


def pack(exe, out, *raws):
    res = resources(exe)
    key = key_of(res)
    fd = bytearray(unpack_blob(res['FD'], key))
    disks = d88_disks(fd)
    assert len(raws) <= len(disks), f'{len(disks)} disks in FD'
    changed = 0
    for (o, _), path in zip(disks, raws):
        raw = open(path, 'rb').read()
        at = 0
        for c in sorted(s := sectors(fd, o)):
            p, n = s[c]
            assert at + n <= len(raw), f'{path}: shorter than the disk'
            changed += fd[p:p + n] != raw[at:at + n]
            fd[p:p + n] = raw[at:at + n]
            at += n
        assert at == len(raw), f'{path}: {len(raw)} bytes, the disk holds {at}'
    blob = pack_blob(bytes(fd), key, res['FD'][12])
    assert unpack_blob(blob, key) == bytes(fd)
    with open(out, 'wb') as f:
        f.write(blob)
    print(f'{changed} sectors changed -> {out} ({len(blob)} bytes)')


if __name__ == '__main__':
    {'unpack': unpack, 'pack': pack}[sys.argv[1]](*sys.argv[2:])
