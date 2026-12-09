"""Render every picture of 三國志Ⅳ with パワーアップキット (Steam San4WPK) to PNG, read-only.

  python3 -I tools/img_san4.py <steam dir> <out dir>
writes <out>/<FILE>/*.png and <out>/index.tsv (one row per PNG: file, part, size, format, note).
Run with the repo's .venv (Pillow).

Formats (addresses are San4WPK.exe virtual addresses):
- NPK016 / NPK16 (LOGO, HIBACK, IMBACK, PACKGRP*, REVGRP, and inside HEGRP, PREGRP): a 0x30-byte header
  ('NPK016' or 'NPK16\\0', u16 4 planes, u16 screen w, h, u16 image w, h, 16 colours of 12 bits
  0GRB) then the pixels in 4-pixel units, row by row. A flag byte (LSB first) covers 8 units: flag 0
  is a literal unit, two bytes a = plane3|plane2 nibbles, b = plane1|plane0 nibbles; flag 1 is one byte c
  copying (c&31)+1 units from 4*((c>>5&3)+1) pixels back, or from (c>>5&3)+1 rows up when c&0x80
  (0x48D9F8). Chunks are simply concatenated; each ends where the next header starts.
- Raw planar: 8 pixels are np consecutive bytes, plane 0 first, MSB = leftmost pixel. 4 planes give
  16 colours; 3-plane pictures (portraits, GRAPH buttons) use colours 8-15, and most 4-plane sprites
  set plane 3 wherever they are opaque, so they also show colours 8-15 on colour 0.
- Tile sets (HEXGRP, HKGRP, HUNIT, MAINCG, TOSHICG): 16x16 tiles of 128 bytes, plane after plane
  (32 bytes each), 2 bytes a row. TOSHICG's part ends in 0x2E1C bytes of weights (like TNNWGT.S4) from 0x9BB0.
- GRAPH.S4 (LS11, one part, 0x5A34 bytes, copied to the swap buffer at start-up, 0x4994A4): 19 command
  icons 32x32 (3 planes), the 決定/中止/残資金 buttons (offsets 0x1C80-0x2358, sizes from 0x48C889-0x48CB62),
  4 season icons and 2 ornaments 32x32, 60 command labels 32x16 in 2 planes (2 bytes per 8 pixels),
  7 single kanji 16x16 in 4 planes, four 64x48 1-bit background patterns (0x4FF4-0x5474, table 0x4E1FBC) and a 1088-byte tail.
- HIGRP: 13 duel pictures 96x96 and one strip of 40-px-wide horse sprites; NEWGRP: two such strips, three
  240x160 pictures, the 三國英雄列伝 plate 112x24, 準/決/勝 112x112 and two 32x16 2-plane labels (環境, edit).
- KAODATA.S4: 340 entries of 6 bytes (u24 offset, pad, u16 size) then, from 0x7F8, compressed 64x80
  3-plane portraits (0x427DD3): a byte stream where FE n repeats the previous byte n times (FE 01 = FE),
  read as nibbles; u16 width and height, then per row a mode nibble t and per pixel either a literal
  colour (0-7) or a run (8+n: 2-5 pixels, 12+n: 6-69) copied from t-7 rows up (t>=8) or t+1 pixels left.
  KAODATA2 (437) and KAODATAP (818, then 818 bytes more) are the same portraits uncompressed,
  0x780 bytes each. MONDATA: the new-officer face parts, 16 blocks of 0x2E80 bytes, 64 px wide.
- 256-colour data: MMAP (main map 1536x1280), HEXMP256 (88 battle maps 640x352, 0x420255), FLAG (flags
  48 px wide), TOSHI (96 px wide is a guess that does not look right), with palettes MMAPPAL / HEXPAL (768 bytes each, the bytes of
  an entry are blue, red, green). RYUANIME is 8-bit too, 160 px wide; its frame layout is a guess.
- The 16 colours the game sets for its 4-plane pictures are 16 (B,R,G) nibbles at 0x4E9780 in the
  exe's plaintext .data (0x483989). An NPK chunk whose header has the stock digital palette is shown with
  them; a chunk with its own palette (PACKGRP*) and the KOEI logo use the header. PREGRP has 4 palettes of
  16 (B,R,G) nibbles in front of its chunks.
- PE resources: launcher bitmaps (buttons and background), icons and cursors of both exes.
Not pictures: HEXMAP, HKMAP, TOSHIMAP (map tile numbers), MONKAOP (face-part table), *PAL (palettes).
"""
import io, os, struct, sys
from PIL import Image

sys.path.insert(0, os.path.dirname(__file__))
import ls11, rsrc

GLOBAL_PAL_VA = 0x4E9780
STOCK = bytes.fromhex('00000f00f000ff00000f0f0ff00fff0f77070a00a000aa00000a0a0aa00aaa0a')
LABEL = [(0, 0, 0), (200, 120, 60), (120, 200, 120), (255, 255, 220)]  # stand-in colours for 2-plane labels
FALLBACK = bytes.fromhex('000000020305030805040b090405080601020a0a0a06070a'
                         '000302080204020b04050c08020407090408080d0b0b0d0d')  # 0x4E9780, if the exe is missing


# ---------------------------------------------------------------- palettes

def pal_brg(nibbles):
    """16 colours as (blue, red, green) nibbles (the exe's and PREGRP's tables)."""
    return [(nibbles[3 * i + 1] * 17, nibbles[3 * i + 2] * 17, nibbles[3 * i] * 17) for i in range(16)]


def pal_npk(d, at):
    """The 16 colours of an NPK header: u16 0GRB."""
    out = []
    for i in range(16):
        v = struct.unpack_from('<H', d, at + 2 * i)[0]
        out.append(((v >> 4 & 15) * 17, (v >> 8 & 15) * 17, (v & 15) * 17))
    return out


def pal_256(d, at=0):
    return [(d[at + 3 * i + 1], d[at + 3 * i + 2], d[at + 3 * i]) for i in range(256)]


def flat(pal):
    p = [c for rgb in pal for c in rgb]
    return p + [0] * (768 - len(p))


def global_palette(game):
    try:
        pe = rsrc.PE(open(os.path.join(game, 'San4WPK.exe'), 'rb').read(), mapped=False)
        o = pe.off(GLOBAL_PAL_VA - 0x400000)
        return pal_brg(pe.d[o:o + 48])
    except (OSError, ValueError):
        return pal_brg(FALLBACK)


def indexed(px, w, h, pal):
    im = Image.new('P', (w, h))
    im.putpalette(flat(pal))
    im.putdata(px)
    return im


# ---------------------------------------------------------------- decoders

def npk_chunks(d):
    """Offsets of every NPK016/NPK16 chunk."""
    out, p = [], 0
    while True:
        a, b = d.find(b'NPK016\4\0', p), d.find(b'NPK16\0\4\0', p)
        hits = [x for x in (a, b) if x >= 0]
        if not hits:
            return out
        p = min(hits)
        out.append(p)
        p += 6


def npk(d, p):
    """Decode the chunk at p: (pixels, padded width, height, end offset)."""
    w, h = struct.unpack_from('<2H', d, p + 12)
    w4 = (w + 3) // 4
    W = w4 * 4
    out = bytearray(W * h)
    q, flags = p + 0x30, 0
    for y in range(h):
        x, o = 0, y * W
        while x < w4:
            if not flags & 0xff00:
                flags = d[q] | 0xff00
                q += 1
            if not flags & 1:
                a, b = d[q], d[q + 1]
                q += 2
                for _ in range(4):
                    out[o] = (b >> 3 & 1) | (b >> 6 & 2) | (a >> 1 & 4) | (a >> 4 & 8)
                    o += 1
                    a, b = a << 1 & 0xff, b << 1 & 0xff
                x += 1
            else:
                c = d[q]
                q += 1
                n = (c & 31) + 1
                back = (c >> 5 & 3) * 4 + 4
                if c & 0x80:
                    back *= W // 4
                for _ in range(4 * n):
                    out[o] = out[o - back] if o >= back else 0
                    o += 1
                x += n
            flags >>= 1
    return out, W, h, q


def planar(d, w, h, np=4, base=0):
    """np bytes per 8 pixels, plane 0 first; colour = base + planes."""
    bw = (w + 7) // 8
    px = bytearray(bw * 8 * h)
    for y in range(h):
        for xb in range(bw):
            o = (y * bw + xb) * np
            if o + np > len(d):
                continue
            g = d[o:o + np]
            for i in range(8):
                c = 0
                for pl in range(np):
                    c |= (g[pl] >> (7 - i) & 1) << pl
                px[y * bw * 8 + xb * 8 + i] = c + base
    return px, bw * 8, h


def plane_tile(t):
    """A 16x16 tile, 32 bytes per plane, 2 bytes a row."""
    px = bytearray(256)
    for pl in range(4):
        for y in range(16):
            v = t[pl * 32 + 2 * y] << 8 | t[pl * 32 + 2 * y + 1]
            for x in range(16):
                if v >> (15 - x) & 1:
                    px[y * 16 + x] |= 1 << pl
    return px


class Nibbles:
    """KAODATA's byte stream (FE n = previous byte n times), read high nibble first."""

    def __init__(self, d, p):
        self.d, self.p, self.count, self.last, self.low = d, p, 0, 0, None

    def byte(self):
        if self.count == 0:
            b = self.d[self.p]
            self.p += 1
            if b != 0xfe:
                self.last = b
                return b
            n = self.d[self.p]
            self.p += 1
            if n == 1:
                self.last = 0xfe
                return 0xfe
            self.count = n or 256
        self.count -= 1
        return self.last

    def nibble(self):
        if self.low is None:
            b = self.byte()
            self.low = b & 15
            return b >> 4
        v, self.low = self.low, None
        return v


def kao(d, p):
    """A compressed portrait (0x427DD3): 64x80 colours 0-7."""
    w, h = struct.unpack_from('<2H', d, p)
    s = Nibbles(d, p + 4)
    px = [[0] * w for _ in range(h)]
    for y in range(h):
        t, run = s.nibble(), 0
        for x in range(w):
            if run == 0:
                c = s.nibble()
                if c & 8:
                    run = ((c & 3) << 4) + s.nibble() + 6 if c & 4 else (c & 3) + 2
                else:
                    px[y][x] = c & 7
            if run:
                px[y][x] = px[y - (t - 7)][x] if t & 8 else px[y][x - (t + 1)]
                run -= 1
    return bytes(c + 8 for r in px for c in r), w, h


# ---------------------------------------------------------------- output

class Out:
    def __init__(self, root):
        self.root, self.rows = root, []

    def save(self, im, file, name, fmt, note=''):
        d = os.path.join(self.root, file)
        os.makedirs(d, exist_ok=True)
        im.save(os.path.join(d, name + '.png'))
        self.rows.append((file, name, '%dx%d' % im.size, fmt, note))

    def index(self):
        with open(os.path.join(self.root, 'index.tsv'), 'w', encoding='utf-8') as f:
            f.write('file\tpicture\tsize\tformat\tnote\n')
            for r in self.rows:
                f.write('\t'.join(r) + '\n')


def grid(ims, per, gap=2, bg=(48, 48, 56)):
    """Paste equally sized images in a grid (in order)."""
    w, h = ims[0].size
    rows = (len(ims) + per - 1) // per
    sheet = Image.new('RGB', (per * (w + gap), rows * (h + gap)), bg)
    for i, im in enumerate(ims):
        sheet.paste(im.convert('RGB'), ((i % per) * (w + gap), (i // per) * (h + gap)))
    return sheet


def fold(im, rows, gap=4, bg=(48, 48, 56)):
    """Cut a tall strip into columns of `rows` pixels."""
    cols = (im.height + rows - 1) // rows
    sheet = Image.new('RGB', (cols * (im.width + gap), min(rows, im.height)), bg)
    for c in range(cols):
        sheet.paste(im.convert('RGB').crop((0, c * rows, im.width, min(im.height, (c + 1) * rows))),
                    (c * (im.width + gap), 0))
    return sheet


def strip(d, w, np, base, pal):
    px, W, h = planar(d, w, len(d) // (w // 8 * np), np, base)
    return indexed(px, W, h, pal)


# ---------------------------------------------------------------- files

NPK_FILES = ['LOGO', 'HIBACK', 'IMBACK', 'PACKGRP', 'PACKGRP2', 'PACKGRP3', 'REVGRP', 'HEGRP', 'PREGRP']


def do_npk(game, out, name, gpal):
    d = open(os.path.join(game, name + '.S4'), 'rb').read()
    starts = npk_chunks(d)
    pre = d[:starts[0]] if starts else d
    pal_prefix = None
    if name == 'PREGRP':
        pal_prefix = [pal_brg(pre[48 * k:48 * k + 48]) for k in range(len(pre) // 48)]
        out.save(grid([indexed(bytes(range(16)), 16, 1, p).resize((128, 8), Image.NEAREST) for p in pal_prefix], 1),
                 name, name + '_palettes', 'palette', '4 palettes in front of the NPK chunks')
    if name == 'HEGRP':
        im = strip(pre, 32, 4, 0, gpal)
        out.save(fold(im, 352), name, name + '_raw', 'planar 4, 32 px wide',
                 '0x%X bytes in front of the NPK chunks; sprite heights unknown' % len(pre))
    for i, s in enumerate(starts):
        px, W, h, end = npk(d, s)
        head = d[s + 0x10:s + 0x30]
        if pal_prefix:
            pal, src = pal_prefix[0], 'PREGRP palette 0'
        elif name == 'LOGO' or head != STOCK:
            pal, src = pal_npk(d, s + 0x10), 'header palette'
        else:
            pal, src = gpal, 'exe palette 0x4E9780'
        nxt = starts[i + 1] if i + 1 < len(starts) else len(d)
        note = src + ('' if end == nxt else '; ends at 0x%X, next at 0x%X' % (end, nxt))
        out.save(indexed(px, W, h, pal), name, '%s_%02d' % (name, i), 'NPK @0x%X' % s, note)


def parts(game, name):
    return list(ls11.unpack(open(os.path.join(game, name + '.S4'), 'rb').read()))


def do_graph(game, out, gpal):
    d = parts(game, 'GRAPH')[0]
    icons = [indexed(*planar(d[k * 384:(k + 1) * 384], 32, 32, 3, 8), gpal) for k in range(19)]
    for k, im in enumerate(icons):
        out.save(im, 'GRAPH', 'GRAPH_icon%02d' % k, 'planar 3 +8, 32x32 @0x%X' % (k * 384), 'command icon')
    for o, w, h in [(0x1C80, 40, 24), (0x1DE8, 48, 24), (0x1F98, 56, 20), (0x213C, 72, 20), (0x2358, 72, 20)]:
        out.save(indexed(*planar(d[o:], w, h, 3, 8), gpal), 'GRAPH', 'GRAPH_btn%04X' % o,
                 'planar 3 +8, %dx%d @0x%X' % (w, h, o), 'button (0x48C889-0x48CB62)')
    for k in range(6):
        o = 0x2574 + k * 384
        out.save(indexed(*planar(d[o:o + 384], 32, 32, 3, 8), gpal), 'GRAPH', 'GRAPH_season%d' % k,
                 'planar 3 +8, 32x32 @0x%X' % o, 'season icon' if k < 4 else 'ornament')
    for k in range(67):
        o = 0x2E74 + k * 128
        if k < 60:
            out.save(indexed(*planar(d[o:o + 128], 32, 16, 2, 0), LABEL), 'GRAPH', 'GRAPH_label%02d' % k,
                     'planar 2, 32x16 @0x%X' % o, 'command label; its 4 colours are not known, stand-in colours')
        else:
            out.save(indexed(*planar(d[o:o + 128], 16, 16), gpal), 'GRAPH', 'GRAPH_label%02d' % k,
                     'planar 4, 16x16 @0x%X' % o, 'one kanji: planes 0-1 plain, planes 2-3 bold')
    for k in range(4):
        o = 0x4FF4 + k * 0x180
        im = Image.frombytes('1', (64, 48), d[o:o + 0x180])
        out.save(im, 'GRAPH', 'GRAPH_pattern%d' % k, '1 bit, 64x48 @0x%X' % o, 'window background pattern')
    tail = d[0x55F4:]
    out.save(Image.frombytes('1', (64, len(tail) * 8 // 64), tail), 'GRAPH', 'GRAPH_tail', '1 bit, 64 wide?',
             'last 0x%X bytes, layout unknown' % len(tail))


def do_tiles(game, out, name, gpal, per=32):
    for k, part in enumerate(parts(game, name)):
        if name == 'TOSHICG':  # from 0x9BB0 the part holds neural-net weights laid out like TNNWGT.S4
            part = part[:0x9BB0]
        n = len(part) // 128
        ims = [indexed(plane_tile(part[i * 128:(i + 1) * 128]), 16, 16, gpal) for i in range(n)]
        note = '%d tiles' % n + ('' if len(part) % 128 == 0 else ', %d bytes left over' % (len(part) % 128))
        out.save(grid(ims, per, gap=1), name, '%s_p%02d' % (name, k), '16x16 tiles, plane after plane', note)


def do_higrp(game, out, gpal):
    for k, part in enumerate(parts(game, 'HIGRP')):
        if len(part) == 4608:
            out.save(indexed(*planar(part, 96, 96), gpal), 'HIGRP', 'HIGRP_p%02d' % k, 'planar 4, 96x96', 'duel portrait')
        else:
            out.save(fold(strip(part, 40, 4, 0, gpal), 360), 'HIGRP', 'HIGRP_p%02d' % k, 'planar 4, 40 px wide',
                     'sprites with plane 3 as mask; frame height unknown')


def do_newgrp(game, out, gpal):
    for k, part in enumerate(parts(game, 'NEWGRP')):
        n = len(part)
        if n == 34992:
            out.save(fold(strip(part, 40, 4, 0, gpal), 360), 'NEWGRP', 'NEWGRP_p%02d' % k, 'planar 4, 40 px wide',
                     'cavalry sprites; frame height unknown')
            continue
        if n == 128:  # a command label like GRAPH's: 32x16, 2 planes
            out.save(indexed(*planar(part, 32, 16, 2, 0), LABEL), 'NEWGRP', 'NEWGRP_p%02d' % k, 'planar 2, 32x16',
                     'command label; stand-in colours')
            continue
        w, h = {19200: (240, 160), 1344: (112, 24), 6272: (112, 112)}[n]
        out.save(indexed(*planar(part, w, h), gpal), 'NEWGRP', 'NEWGRP_p%02d' % k, 'planar 4, %dx%d' % (w, h))


def do_kao(game, out, gpal):
    d = open(os.path.join(game, 'KAODATA.S4'), 'rb').read()
    ims = []
    for k in range(0x7F8 // 6):
        off = d[6 * k] | d[6 * k + 1] << 8 | d[6 * k + 2] << 16
        ims.append(indexed(*kao(d, off + 0x7F8), gpal))
    for name, items in [('KAODATA', ims)] + [(n, None) for n in ('KAODATA2', 'KAODATAP')]:
        if items is None:
            d = open(os.path.join(game, name + '.S4'), 'rb').read()
            items = [indexed(*planar(d[k * 0x780:(k + 1) * 0x780], 64, 80, 3, 8), gpal) for k in range(len(d) // 0x780)]
        for s in range(0, len(items), 100):
            out.save(grid(items[s:s + 100], 20), name, '%s_%03d-%03d' % (name, s, min(len(items), s + 100) - 1),
                     '64x80 portraits, 3 planes' + (', compressed' if name == 'KAODATA' else ''),
                     'grid of 20, in file order from %d' % s)
    d = open(os.path.join(game, 'MONDATA.S4'), 'rb').read()
    for k in range(len(d) // 0x2E80):
        out.save(fold(strip(d[k * 0x2E80:(k + 1) * 0x2E80], 64, 3, 8, gpal), 256), 'MONDATA', 'MONDATA_%02d' % k,
                 'planar 3 +8, 64 px wide', 'face parts of block %d (0x427A80)' % k)


def do_8bit(game, out):
    rd = lambda n: open(os.path.join(game, n + '.S4'), 'rb').read()
    mpal, hpal = rd('MMAPPAL'), rd('HEXPAL')
    pal = pal_256(mpal)
    im = Image.frombytes('P', (1536, 1280), rd('MMAP'))
    im.putpalette(flat(pal))
    out.save(im, 'MMAP', 'MMAP', '8 bit 1536x1280', 'MMAPPAL palette 0 of %d' % (len(mpal) // 768))
    d = rd('HEXMP256')
    for k in range(len(d) // 0x37000):
        im = Image.frombytes('P', (640, 352), d[k * 0x37000:(k + 1) * 0x37000])
        im.putpalette(flat(pal_256(hpal)))
        out.save(im, 'HEXMP256', 'HEXMP256_%02d' % k, '8 bit 640x352', 'HEXPAL palette 0 of %d' % (len(hpal) // 768))
    for name, w, rows, note in [('FLAG', 48, 512, 'flags, 48 px wide'), ('TOSHI', 96, 400, 'guess: 96 px wide; layout not known'),
                                ('RYUANIME', 160, 1200, 'dragon animation; 160 px wide, frame layout unknown')]:
        d = rd(name)
        im = Image.frombytes('P', (w, len(d) // w), d[:len(d) // w * w])
        im.putpalette(flat(pal))
        if name == 'RYUANIME':  # mostly empty: show it at half size in columns
            for s in range(0, im.height, 4800):
                part = im.crop((0, s, w, min(im.height, s + 4800)))
                out.save(fold(part, rows), name, '%s_rows%05d' % (name, s), '8 bit', note + '; MMAPPAL 0')
        else:
            out.save(fold(im, rows), name, name, '8 bit', note + '; MMAPPAL 0')


def do_misc(game, out, gpal):
    rd = lambda n: open(os.path.join(game, n + '.S4'), 'rb').read()
    out.save(indexed(*planar(rd('SMODE1'), 640, 400), gpal), 'SMODE1', 'SMODE1', 'planar 4, 640x400',
             'sound check screen (0x4B0E9F)')
    out.save(fold(strip(rd('SMODE2'), 32, 4, 0, gpal), 400), 'SMODE2', 'SMODE2', 'planar 4, 32 px wide',
             'sound check buttons; heights unknown')
    d = rd('HWGRP')
    out.save(grid([indexed(*planar(d[k * 512:(k + 1) * 512], 32, 32), gpal) for k in range(len(d) // 512)], 16),
             'HWGRP', 'HWGRP', 'planar 4, 32x32', '%d sprites' % (len(d) // 512))
    d = rd('FONT')
    glyphs = [Image.frombytes('1', (16, 16), d[k * 32:(k + 1) * 32]) for k in range(len(d) // 32)]
    out.save(grid(glyphs, 23), 'FONT', 'FONT', '1 bit 16x16', 'external characters, SJIS EB9F-EBFA')


def do_pe(game, out):
    for exe in ('San4WPK.exe', 'San4WPK_Launcher.exe'):
        tag = exe[:-4]
        res = rsrc.PE(open(os.path.join(game, exe), 'rb').read(), mapped=False).resources()
        for t, n, _, b in res:
            if t == 2:  # RT_BITMAP
                hsz, _, _, _, bpp = struct.unpack_from('<IiiHH', b)
                colours = struct.unpack_from('<I', b, 32)[0] or (1 << bpp if bpp <= 8 else 0)
                head = b'BM' + struct.pack('<IHHI', 14 + len(b), 0, 0, 14 + hsz + 4 * colours)
                out.save(Image.open(io.BytesIO(head + b)).convert('RGB'), tag, 'BITMAP_%s' % n, 'PE bitmap')
            elif t in (1, 3):  # RT_CURSOR, RT_ICON
                body = b[4:] if t == 1 else b
                if body[:4] == b'\x89PNG':
                    im = Image.open(io.BytesIO(body))
                else:
                    w, h2 = struct.unpack_from('<ii', body, 4)
                    ico = struct.pack('<HHH', 0, 1, 1) + struct.pack('<BBBBHHII', w & 255, (h2 // 2) & 255, 0, 0, 1,
                                                                    struct.unpack_from('<H', body, 14)[0], len(body), 22)
                    try:
                        im = Image.open(io.BytesIO(ico + body))
                        im.load()
                    except Exception as e:  # noqa: BLE001 - odd DIBs are reported, not fatal
                        out.rows.append((tag, '%s_%s' % ('ICON' if t == 3 else 'CURSOR', n), '', 'PE', 'unreadable: %s' % e))
                        continue
                out.save(im.convert('RGBA'), tag, '%s_%s' % ('ICON' if t == 3 else 'CURSOR', n), 'PE icon/cursor')


def main(game, root):
    out = Out(root)
    gpal = global_palette(game)
    for name in NPK_FILES:
        do_npk(game, out, name, gpal)
    do_graph(game, out, gpal)
    for name in ('HEXGRP', 'HKGRP', 'HUNIT', 'MAINCG', 'TOSHICG'):
        do_tiles(game, out, name, gpal)
    do_higrp(game, out, gpal)
    do_newgrp(game, out, gpal)
    do_kao(game, out, gpal)
    do_8bit(game, out)
    do_misc(game, out, gpal)
    do_pe(game, out)
    out.index()
    print('%d pictures in %s' % (len(out.rows), root))


if __name__ == '__main__':
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    main(sys.argv[1], sys.argv[2])
