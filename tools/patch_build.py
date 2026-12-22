"""Patches that turn the player's own Steam files into the Traditional Chinese files, so a release ships none
of the original game (docs/notes/no-original-plan.md). tools/data/derived.tsv lists each output file that is
made from an original: its source, its codec and the pictures in it that are encoded again.

  python3 -I tools/patch_build.py build TARGETS OUTDIR    OUTDIR/<game>.sgp from original/ and TARGETS/<game>/...,
                                                         for each game folder TARGETS has
  python3 -I tools/patch_build.py check TARGETS OUTDIR    apply each patch to original/, compare with TARGETS, audit
  python3 -I tools/patch_build.py pictures TARGETS        rewrite the bmp and ico rows of derived.tsv from the
                                                         pictures TARGETS holds (see pictures())

TARGETS holds the built files as they install (San6WPK/message.s6, San4WPK/san4cht/GRAPH.S4, ...).
Run with the repo's .venv (Pillow). src/setup/patch.c applies the same files in the installer.

Decoded data. Each codec turns a file into one byte string, and the delta works on that string:
  raw   the file.
  ls11  the parts of the LS11 container one after another (tools/ls11.py); encoding packs the parts again
        with ls11.pack() and the source's dictionary.
  npk   the file; its picture (chunk 0 of PACKGRP2.S4) is encoded again with san4_pictures.encode().
  pc98  the FD resource of the emulator exe, decrypted and LZSS-decoded: the D88 disks (tools/pc98_fd.py);
        encoding is pc98_fd.pack_blob() with the key from BIN/CFG and the source's salt. San1's PACKDATA
        pictures in it are encoded again with san1_pictures.encode().
  bmp   a BITMAP resource (type 2) as a .bmp file: a BITMAPFILEHEADER made from its BITMAPINFOHEADER, then
        the resource's bytes. The output is the file as it is.
  ico   a GROUP_ICON resource (type 14) as a .ico file: an ICONDIR with an entry per image, then the
        images (the ICON resources it names) in its order. The output is the file as it is.
A picture's bytes in the file are zeros in the decoded string, and its pixels (one byte each, W x H) follow
the file's bytes, in the order of the entry's picture list. Encoding writes each picture's bytes over its
spans and pads them with zeros.

Patch file, little-endian:
  "SGTWPAT1", u32 entry count, then each entry:
    str   output path, relative to the game folder, '/' between folders
    str   source path, relative to the game folder
    str   resource type, str resource name: both empty when the source is the file itself; a number is in
          decimal ("2", "125"), a name as it is ("BIN", "FD")
    u8    codec: 0 raw, 1 ls11, 2 npk, 3 pc98, 4 bmp, 5 ico
    32    SHA-256 of the source (the file, or the resource's bytes; for bmp and ico the file the codec makes)
    32    SHA-256 of the output
    u32   output size
    u32   decoded output size
    ls11 only: u32 part count, u32 size of each part (of the output)
    u32   picture count, then each: u8 kind (1 NPK, 2 San1 PACKDATA), u16 width, u16 height (pixels; an
          NPK width is the padded one), u32 span count, (u32 offset, u32 length) per span in the decoded string
    u32   length of the ops, then the ops, which build the decoded output from the decoded source:
          varint v, n = v >> 1; v & 1: n bytes of our data follow; else a copy of n bytes from the decoded
          source at cursor + zigzag(varint). The cursor starts at 0, moves on by n after data and is set to
          the copy's end after a copy.
  str is u16 length, the UTF-8 bytes, then a 0 byte. varint is LEB128; zigzag maps 0, -1, 1, -2 to 0, 1, 2, 3.

The audit fails when a data op holds 16 bytes or more that also occur in the decoded original, unzeroed."""
import hashlib
import os
import struct
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import img_san1
import img_san4
import ls11
import pc98_disk
import pc98_fd
import pc98_text
import rsrc
import san1_pictures
import san4_pictures

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ORIGINAL = os.path.join(ROOT, 'original')
TSV = os.path.join(ROOT, 'tools', 'data', 'derived.tsv')
MAGIC = b'SGTWPAT1'
CODECS = {'raw': 0, 'ls11': 1, 'npk': 2, 'pc98': 3, 'bmp': 4, 'ico': 5}
NPK, SAN1 = 1, 2
AUDIT = 16          # a data run this long must not occur in the original
GRAM, CAP = 8, 64   # the delta's source index: 8-byte grams every 8 bytes, at most 64 places each


# ---- sources and codecs ----

def bmp_file(dib):
    """A BITMAP resource behind its BITMAPFILEHEADER."""
    hsz, _, _, _, bpp, comp = struct.unpack_from('<IiiHHI', dib)
    assert hsz >= 40, 'a BITMAPCOREHEADER'
    colours = struct.unpack_from('<I', dib, 32)[0] or (1 << bpp if bpp <= 8 else 0)
    masks = 12 if hsz == 40 and comp == 3 else 0
    return b'BM' + struct.pack('<IHHI', 14 + len(dib), 0, 0, 14 + hsz + masks + 4 * colours) + dib


def ico_file(group, res):
    """A GROUP_ICON resource and the ICON resources it names, as a .ico file."""
    count = struct.unpack_from('<H', group, 4)[0]
    heads, images = b'', []
    at = 6 + 16 * count
    for k in range(count):
        e = group[6 + 14 * k:6 + 14 * k + 14]
        img = res[('3', str(struct.unpack_from('<H', e, 12)[0]))]
        heads += e[:8] + struct.pack('<II', len(img), at)
        images.append(img)
        at += len(img)
    return group[:6] + heads + b''.join(images)


class Source:
    """A source of one entry: the file, the resource bytes, and what the codec needs from the source."""

    def __init__(self, game, spec, codec):
        path, _, res = spec.partition(':')
        assert path.split('/')[0] == game, spec
        self.path = path.split('/', 1)[1]
        self.file = open(os.path.join(ORIGINAL, path), 'rb').read()
        self.type, _, self.name = res.partition('/')
        self.data = self.file
        if res:
            found = {}
            for t, n, _lang, b in rsrc.PE(self.file, mapped=False).resources():
                found.setdefault((str(t), str(n)), b)
            self.data = found[(self.type, self.name)]
            self.res = found
            if codec == 'bmp':
                self.data = bmp_file(self.data)
            elif codec == 'ico':
                self.data = ico_file(self.data, found)


def key_salt(src):
    cfg = pc98_fd.unpack_blob(src.res[('BIN', 'CFG')], None)
    return cfg[4:cfg.index(0, 4)], src.data[12]


def unpack(codec, data, src):
    """(the file's decoded bytes, ls11 part sizes or None)."""
    if codec == 'ls11':
        parts = list(ls11.unpack(data))
        return b''.join(parts), [len(p) for p in parts]
    if codec == 'pc98':
        return pc98_fd.unpack_blob(data, key_salt(src)[0]), None
    return data, None


def gather(buf, spans):
    return b''.join(buf[o:o + n] for o, n in spans)


def pixels_of(kind, w, h, body):
    """Pixels of a picture from its bytes; an NPK picture's header (before its spans) is not needed."""
    if kind == NPK:
        head = bytearray(0x30)
        struct.pack_into('<2H', head, 12, w, h)
        return bytes(img_san4.npk(bytes(head) + body, 0)[0])
    s, wb, hh, _ = img_san1.pack_planes(body, 0)
    assert (wb * 8, hh) == (w, h)
    return s.image(0, 0, wb, h).tobytes()


def encode_picture(kind, w, h, px):
    if kind == NPK:
        return san4_pictures.encode(bytearray(px), w, h)
    return san1_pictures.encode([px[y * w:(y + 1) * w] for y in range(h)], w // 8, h)


def decoded(codec, data, src, pictures):
    """(decoded string, the same with the pictures' bytes kept, ls11 part sizes)."""
    cont, sizes = unpack(codec, data, src)
    zeroed, pix = bytearray(cont), b''
    for kind, w, h, spans in pictures:
        pix += pixels_of(kind, w, h, gather(cont, spans))
        for o, n in spans:
            zeroed[o:o + n] = bytes(n)
    return bytes(zeroed) + pix, cont + pix, sizes


def encode(codec, dec, src, sizes, pictures):
    cont = bytearray(dec[:len(dec) - sum(w * h for _, w, h, _ in pictures)])
    at = len(cont)
    for kind, w, h, spans in pictures:
        body = encode_picture(kind, w, h, dec[at:at + w * h])
        at += w * h
        room = sum(n for _, n in spans)
        assert len(body) <= room, f'picture: {len(body)} bytes, room for {room}'
        body += bytes(room - len(body))
        k = 0
        for o, n in spans:
            cont[o:o + n] = body[k:k + n]
            k += n
    if codec == 'ls11':
        parts, k = [], 0
        for n in sizes:
            parts.append(bytes(cont[k:k + n]))
            k += n
        return ls11.pack(parts, src.data[0x10:0x110])
    if codec == 'pc98':
        key, salt = key_salt(src)
        return pc98_fd.pack_blob(bytes(cont), key, salt)
    return bytes(cont)


def pictures_of(game, codec, spec, src):
    """[(kind, width, height, spans)] of the pictures an entry encodes again, from the source's layout."""
    if spec == '-':
        return []
    if codec == 'npk':
        out = []
        for p in map(int, spec.split(',')):
            _, W, h, end = img_san4.npk(src.data, p)
            out.append((NPK, W, h, [(p + 0x30, end - p - 0x30)]))
        return out
    disk_no, rest = spec.split('/', 1)
    name, kbs = rest.split(':')
    fd = pc98_fd.unpack_blob(src.data, key_salt(src)[0])
    o, _ = pc98_fd.d88_disks(fd)[int(disk_no)]
    secs = pc98_fd.sectors(fd, o)
    runs, raw_at = [], 0                      # (raw offset, fd offset, length) of each sector
    for c in sorted(secs):
        p, n = secs[c]
        runs.append((raw_at, p, n))
        raw_at += n
    raw = b''.join(fd[p:p + n] for _, p, n in runs)
    disk = pc98_disk.Disk(raw, pc98_text.GAMES[game.lower()]['geometry'])
    file_spans = disk._spans(name)
    pack = disk.read(name)

    def fd_spans(lo, hi):
        out, at = [], 0
        for a, n in file_spans:
            s, e = max(lo, at), min(hi, at + n)
            if s < e:
                r = a + s - at
                for ra, fo, sn in runs:
                    x, y = max(r, ra), min(r + e - s, ra + sn)
                    if x < y:
                        if out and out[-1][0] + out[-1][1] == fo + x - ra:
                            out[-1] = (out[-1][0], out[-1][1] + y - x)
                        else:
                            out.append((fo + x - ra, y - x))
            at += n
        return out

    out = []
    for kb in map(int, kbs.split(',')):
        _, wb, h, end = img_san1.pack_planes(pack, kb * 1024)
        room = ((end + 1023) & ~1023) - kb * 1024
        out.append((SAN1, wb * 8, h, fd_spans(kb * 1024, kb * 1024 + room)))
    return out


# ---- delta ----

def common(a, p, b, i):
    """Length of the common prefix of a[p:] and b[i:]."""
    n = min(len(a) - p, len(b) - i)
    if n <= 0 or a[p] != b[i]:
        return 0
    k, step = 1, 16
    while k < n:
        s = min(step, n - k)
        if a[p + k:p + k + s] == b[i + k:i + k + s]:
            k += s
            step *= 2
            continue
        lo, hi = 0, s
        while hi - lo > 1:
            mid = (lo + hi) // 2
            if a[p + k:p + k + mid] == b[i + k:i + k + mid]:
                lo = mid
            else:
                hi = mid
        return k + lo
    return k


def delta(src, tgt):
    """[('c', offset, length) | ('d', bytes)] building tgt. A run of AUDIT bytes that src holds is always a
    copy: every such run of src contains a gram at a multiple of GRAM. A rare gram is found in idx where the
    run passes it and the match extends back over the data before; a run around a common gram (more than
    CAP places) is in wins, every AUDIT-byte window of src that holds one."""
    grams = {}
    for p in range(0, len(src) - GRAM + 1, GRAM):
        grams.setdefault(src[p:p + GRAM], []).append(p)
    idx, wins = {}, {}
    for g, lst in grams.items():
        idx[g] = lst[:CAP]
        if len(lst) > CAP:
            for s in lst:
                for k in range(max(0, s + GRAM - AUDIT), min(s, len(src) - AUDIT) + 1):
                    wins.setdefault(src[k:k + AUDIT], k)
    ops, pend = [], bytearray()

    def copy(off, n):
        if pend:
            ops.append(('d', bytes(pend)))
            pend.clear()
        if ops and ops[-1][0] == 'c' and ops[-1][1] + ops[-1][2] == off:
            ops[-1] = ('c', ops[-1][1], ops[-1][2] + n)
        else:
            ops.append(('c', off, n))

    i = c = 0
    n = len(tgt)
    while i < n:
        a = common(src, c, tgt, i) if c < len(src) else 0
        if a >= AUDIT:
            copy(c, a)
            i, c = i + a, c + a
            continue
        best = None
        cands = idx.get(tgt[i:i + GRAM], []) if i + GRAM <= n else []
        if wins and i + AUDIT <= n and tgt[i:i + AUDIT] in wins:
            cands = cands + [wins[tgt[i:i + AUDIT]]]
        for p in cands:
            f = common(src, p, tgt, i)
            b = 0
            while b < len(pend) and p - b > 0 and src[p - b - 1] == tgt[i - b - 1]:
                b += 1
            if best is None or f + b > best[0] or (f + b == best[0] and abs(p - c) < abs(best[1] - c)):
                best = (f + b, p, f, b)
        if best and best[0] >= AUDIT:
            tot, p, f, b = best
            if b:
                del pend[len(pend) - b:]
            copy(p - b, tot)
            i, c = i + f, p + f
            continue
        if a >= 4:
            copy(c, a)
            i, c = i + a, c + a
            continue
        pend.append(tgt[i])
        i, c = i + 1, c + 1
    if pend:
        ops.append(('d', bytes(pend)))
    return ops


def varint(v):
    out = bytearray()
    while True:
        out.append((v & 0x7F) | (0x80 if v > 0x7F else 0))
        v >>= 7
        if not v:
            return bytes(out)


def encode_ops(ops):
    out, cur = bytearray(), 0
    for op in ops:
        if op[0] == 'd':
            out += varint(len(op[1]) << 1 | 1) + op[1]
            cur += len(op[1])
        else:
            _, off, n = op
            d = off - cur
            out += varint(n << 1) + varint(d << 1 if d >= 0 else (-d << 1) - 1)
            cur = off + n
    return bytes(out)


# ---- patch file ----

def pstr(s):
    b = s.encode('utf-8')
    return struct.pack('<H', len(b)) + b + b'\0'


def rows():
    with open(TSV, encoding='utf-8') as f:
        lines = [l.rstrip('\n').split('\t') for l in f if l.strip()]
    assert lines[0] == ['output', 'source', 'codec', 'pictures'], lines[0]
    return lines[1:]


def build_entry(game, out, spec, codec, pics, targets):
    src = Source(game, spec, codec)
    target = open(os.path.join(targets, out), 'rb').read()
    pictures = pictures_of(game, codec, pics, src)
    dsrc, _, _ = decoded(codec, src.data, src, pictures)
    dtgt, _, sizes = decoded(codec, target, src, pictures)
    rel = out.split('/', 1)[1]
    head = pstr(rel) + pstr(src.path) + pstr(src.type) + pstr(src.name) + bytes([CODECS[codec]])
    head += hashlib.sha256(src.data).digest() + hashlib.sha256(target).digest()
    head += struct.pack('<II', len(target), len(dtgt))
    if codec == 'ls11':
        head += struct.pack('<I', len(sizes)) + b''.join(struct.pack('<I', n) for n in sizes)
    head += struct.pack('<I', len(pictures))
    for kind, w, h, spans in pictures:
        head += struct.pack('<BHHI', kind, w, h, len(spans)) + b''.join(struct.pack('<II', *s) for s in spans)
    ops = encode_ops(delta(dsrc, dtgt))
    return head + struct.pack('<I', len(ops)) + ops


def build(targets, outdir):
    games = {}
    for out, spec, codec, pics in rows():
        if os.path.isdir(os.path.join(targets, out.split('/')[0])):
            games.setdefault(out.split('/')[0], []).append((out, spec, codec, pics))
    os.makedirs(outdir, exist_ok=True)
    for game, entries in games.items():
        blob = MAGIC + struct.pack('<I', len(entries))
        for e in entries:
            blob += build_entry(game, *e, targets)
        with open(os.path.join(outdir, game + '.sgp'), 'wb') as f:
            f.write(blob)
        print(f'{game}.sgp: {len(entries)} files, {len(blob)} bytes')


# ---- reference applier and audit ----

class Reader:
    def __init__(self, b):
        self.b, self.p = b, 0

    def take(self, n):
        self.p += n
        assert self.p <= len(self.b), 'patch truncated'
        return self.b[self.p - n:self.p]

    def u(self, fmt):
        return struct.unpack('<' + fmt, self.take(struct.calcsize(fmt)))[0]

    def str(self):
        s = self.take(self.u('H')).decode('utf-8')
        assert self.take(1) == b'\0'
        return s


def parse(blob):
    r = Reader(blob)
    assert r.take(8) == MAGIC
    out = []
    for _ in range(r.u('I')):
        e = dict(out=r.str(), src=r.str(), type=r.str(), name=r.str(), codec=r.u('B'),
                 src_sha=r.take(32), out_sha=r.take(32), size=r.u('I'), dsize=r.u('I'))
        e['sizes'] = [r.u('I') for _ in range(r.u('I'))] if e['codec'] == 1 else None
        e['pictures'] = []
        for _ in range(r.u('I')):
            kind, w, h, n = struct.unpack('<BHHI', r.take(9))
            e['pictures'].append((kind, w, h, [struct.unpack('<II', r.take(8)) for _ in range(n)]))
        e['ops'] = r.take(r.u('I'))
        out.append(e)
    assert r.p == len(blob), 'trailing bytes'
    return out


def run_ops(ops, src, size):
    """(decoded output, [data runs])."""
    out, runs, cur, p = bytearray(), [], 0, 0

    def var():
        nonlocal p
        v = s = 0
        while True:
            x = ops[p]
            p += 1
            v |= (x & 0x7F) << s
            s += 7
            if not x & 0x80:
                return v

    while p < len(ops):
        v = var()
        n = v >> 1
        if v & 1:
            runs.append(ops[p:p + n])
            out += ops[p:p + n]
            p += n
            cur += n
        else:
            z = var()
            cur += -(z + 1 >> 1) if z & 1 else z >> 1
            assert 0 <= cur and cur + n <= len(src), 'copy out of the source'
            out += src[cur:cur + n]
            cur += n
    assert len(out) == size, 'decoded size'
    return bytes(out), runs


def apply_entry(game, e):
    """(output bytes, data runs, decoded original with its pictures' bytes)."""
    codec = {v: k for k, v in CODECS.items()}[e['codec']]
    spec = f'{game}/{e["src"]}' + (f':{e["type"]}/{e["name"]}' if e['type'] else '')
    src = Source(game, spec, codec)
    assert hashlib.sha256(src.data).digest() == e['src_sha'], f'{spec}: not the Steam file'
    dsrc, ref, _ = decoded(codec, src.data, src, e['pictures'])
    dout, runs = run_ops(e['ops'], dsrc, e['dsize'])
    out = encode(codec, dout, src, e['sizes'], e['pictures'])
    assert len(out) == e['size'] and hashlib.sha256(out).digest() == e['out_sha'], f'{e["out"]}: output differs'
    return out, runs, ref


def audit(runs, ref):
    """Offsets in ref of AUDIT-byte runs that a data run also holds."""
    win = set()
    for r in runs:
        for k in range(len(r) - AUDIT + 1):
            win.add(r[k:k + AUDIT])
    if not win:
        return []
    return [p for p in range(len(ref) - AUDIT + 1) if ref[p:p + AUDIT] in win]


def check(targets, outdir):
    bad = 0
    for name in sorted(os.listdir(outdir)):
        if not name.endswith('.sgp'):
            continue
        game = name[:-4]
        blob = open(os.path.join(outdir, name), 'rb').read()
        data = same = 0
        for e in parse(blob):
            out, runs, ref = apply_entry(game, e)
            ok = out == open(os.path.join(targets, game, e['out']), 'rb').read()
            hits = audit(runs, ref)
            same += ok
            data += sum(len(r) for r in runs)
            if not ok or hits:
                bad += 1
                print(f'  {game}/{e["out"]}: {"" if ok else "differs from the target; "}'
                      f'{len(hits)} original runs in the data' + (f' (first at {hits[0]})' if hits else ''))
        print(f'{game}: {same} files identical, {data} data bytes, patch {len(blob)} bytes')
    print('audit and apply: ' + ('OK' if not bad else f'{bad} files FAILED'))
    return bad


def pictures(targets):
    """The bmp and ico rows: each <game>/<cht>/bmp/<name>.bmp|ico of TARGETS is the game exe's resource
    <name> (BITMAP or GROUP_ICON), each <game>/<cht>/launcher/<name>.bmp the launcher's BITMAP <name>."""
    keep = [r for r in rows() if r[2] not in ('bmp', 'ico')]
    made = []
    for game in sorted(os.listdir(targets)):
        for cht in sorted(os.listdir(os.path.join(targets, game))) if os.path.isdir(os.path.join(targets, game)) else []:
            for sub, exe in (('bmp', game + '.exe'), ('launcher', game + '_Launcher.exe')):
                d = os.path.join(targets, game, cht, sub)
                for f in sorted(os.listdir(d)) if os.path.isdir(d) else []:
                    name, ext = os.path.splitext(f)
                    if ext in ('.bmp', '.ico'):
                        typ = 2 if ext == '.bmp' else 14
                        made.append([f'{game}/{cht}/{sub}/{f}', f'{game}/{exe}:{typ}/{name}', ext[1:], '-'])
    with open(TSV, 'w', encoding='utf-8') as f:
        for r in [['output', 'source', 'codec', 'pictures']] + keep + made:
            f.write('\t'.join(r) + '\n')
    print(f'derived.tsv: {len(keep)} rows kept, {len(made)} picture rows')


if __name__ == '__main__':
    cmd, targets = sys.argv[1:3]
    outdir = sys.argv[3] if len(sys.argv) > 3 else None
    if cmd == 'pictures':
        pictures(targets)
    elif cmd == 'build':
        build(targets, outdir)
    else:
        sys.exit(1 if check(targets, outdir) else 0)
