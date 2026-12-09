"""Render every picture of 三國志Ⅴ PK (Steam San5WPK) to PNG, read-only on the game files.

  python3 -I tools/img_san5.py <game dir> <out dir>

Writes <out dir>/<FILE>/<name>.png for each picture and <out dir>/index.json (file, name, size, how sure
the layout is, note). Run with the repo's .venv (Pillow). Nothing in the game directory is written.

Formats found in the game (palettes are read from San5WPK.exe's .data, which SteamStub leaves in clear):

- Palettes. The game keeps colours as byte triples in B, R, G order (the setter at 0x41E000 writes byte 0
  to blue, 1 to red, 2 to green). The 16-colour UI palette is at VA 0x4C1A08 (8-bit) and 0x4C19D8
  (the same in 4-bit). 256-colour tables are logical: logical index i is hardware index i+16, so pixel v
  takes entry v-16. PRE_END uses the table at 0x4C4798, the sound-check screen the one at 0x4C4B60.
  PAL256.S5 is four 213-colour tables (one per season) for pixel values 32..244 of MAP256.
- 4-plane bitmaps (most .S5 files): each 8 pixels are 4 bytes, plane 0..3, MSB first; colour =
  p0 + 2 p1 + 4 p2 + 8 p3. Widths are not stored; drawing at twice the width shows two look-alike
  halves (even and odd rows) with dither turned into stripes, so that is the test for the right width.
- 3-plane bitmaps: faces (KAODATA, KAODATAP, KAOEX, 64x80, 1920 bytes each) and event stills
  (ESTL.S5, LS11, 34 parts of 240x160); 3 bytes per 8 pixels, colours 0-7 of the UI palette.
- MAINMAP.S5: 800x592, 50 column strips of 16 px; each strip holds plane 0..3 one after another, 2 bytes
  per row. MAP256.S5: the same map in 8 bits, 50 strips of 16x592 bytes; PAL256.S5 gives the colours.
- LOGO.S5: 48-byte palette (4-bit B,R,G) then five NPK16 pictures. NPK16 header: 'NPK16', 00, 04 00,
  screen w, h, picture w, h, 16 words; data from +0x30. A flag byte gives 8 operations, LSB first:
  0 = two bytes a, c make 4 pixels (bit 7-k of a = 8, bit 3-k of a = 4, bit 7-k of c = 2, bit 3-k of c = 1);
  1 = one byte d copies (d & 0x1F) + 1 four-pixel units from ((d >> 5) & 3) + 1 units back, or that many
  rows up if d & 0x80 (decoder at 0x47DC90).
- SOUNDGRP.S5: 0x15A0 bytes of sprites, a 640x400 4-plane screen, an 800x592 8-bit picture.
- CANMA/CANMB/CANMD.S5: u16 count, then (u32 offset, u16 length) per entry, offsets from the end of the
  table. CANMA and CANMB entries are 4-plane bitmaps; CANMD entries carry a header not worked out.
- FONT.S5: 92 gaiji, 16x16 1 bpp.
- Launcher BITMAP resources and the Game Explorer thumbnail in San5WPK_gdf.dll.

Where the layout inside a sprite bank is not known the bank is drawn as columns at the most likely width;
index.json marks those 'guess'. HUNIT.S5, HEXGRP.S5 and the CANMD entries are not decoded ('guess')."""
import io, json, os, struct, sys
from PIL import Image

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ls11

# --------------------------------------------------------------------------------------------- exe


class Exe:
    """Maps virtual addresses of a PE file to bytes; only for sections stored in clear."""
    def __init__(self, path):
        self.d = open(path, 'rb').read()
        pe = struct.unpack_from('<I', self.d, 0x3C)[0]
        nsec = struct.unpack_from('<H', self.d, pe + 6)[0]
        opt = struct.unpack_from('<H', self.d, pe + 20)[0]
        self.base = struct.unpack_from('<I', self.d, pe + 24 + 28)[0]
        self.secs = []
        for i in range(nsec):
            o = pe + 24 + opt + 40 * i
            name = self.d[o:o + 8].rstrip(b'\0')
            vsize, va, rsize, raw = struct.unpack_from('<4I', self.d, o + 8)
            self.secs.append((name, va, max(vsize, rsize), raw))

    def read(self, va, n):
        rva = va - self.base
        for name, sva, size, raw in self.secs:
            if sva <= rva < sva + size:
                return self.d[raw + rva - sva: raw + rva - sva + n]
        raise ValueError(hex(va))


def brg(b, scale=1):
    return tuple(min(255, c * scale) for c in (b[1], b[2], b[0]))


def pal16(raw, scale=1):
    return [brg(raw[3 * i:3 * i + 3], scale) for i in range(16)]


def pal256_logical(raw, shift=16):
    p = [(0, 0, 0)] * 256
    for v in range(shift, 256):
        o = 3 * (v - shift)
        if o + 3 <= len(raw):
            p[v] = brg(raw[o:o + 3])
    return p


# ------------------------------------------------------------------------------------------ pixels


def planar_px(d, n=4):
    """n-plane, n bytes per 8 pixels, MSB first."""
    px = bytearray()
    for o in range(0, len(d) - n + 1, n):
        bs = d[o:o + n]
        for bit in range(7, -1, -1):
            v = 0
            for k in range(n):
                v |= ((bs[k] >> bit) & 1) << k
            px.append(v)
    return px


def to_image(px, w, pal, h=None):
    h = h if h is not None else len(px) // w
    im = Image.new('P', (w, h))
    im.putdata(bytes(px[:w * h]).ljust(w * h, b'\0'))
    flat = [c for t in pal for c in t]
    im.putpalette(flat + [0] * (768 - len(flat)))
    return im.convert('RGB')


def planar(d, w, pal, n=4, h=None):
    return to_image(planar_px(d, n), w, pal, h)


def columns(im, colh, gap=4, bg=(64, 64, 64)):
    """A tall sprite strip cut into columns so it fits on a page."""
    if im.height <= colh:
        return im
    cols = (im.height + colh - 1) // colh
    out = Image.new('RGB', ((im.width + gap) * cols - gap, colh), bg)
    for k in range(cols):
        out.paste(im.crop((0, colh * k, im.width, min(im.height, colh * k + colh))), ((im.width + gap) * k, 0))
    return out


def npk16(d, o):
    """One NPK16 picture at offset o; returns (image indices, w, h, end offset)."""
    if d[o:o + 5] != b'NPK16':
        raise ValueError('no NPK16 at %#x' % o)
    w, h = struct.unpack_from('<2H', d, o + 12)
    s, w4 = o + 0x30, (w + 3) // 4
    pitch = w4 * 4
    margin = pitch * 5
    buf = bytearray(margin + pitch * (h + 1) + 32 * 4)
    flags = 0
    for y in range(h):
        x, p = 0, margin + y * pitch
        while x < w4:
            if not flags & 0xFF00:
                flags = d[s] | 0xFF00
                s += 1
            if not flags & 1:
                a, c = d[s], d[s + 1]
                s += 2
                for k in range(4):
                    buf[p + k] = (((a >> (7 - k)) & 1) << 3 | ((a >> (3 - k)) & 1) << 2 |
                                  ((c >> (7 - k)) & 1) << 1 | ((c >> (3 - k)) & 1))
                p += 4
                x += 1
            else:
                op = d[s]
                s += 1
                n, back = (op & 0x1F) + 1, ((op >> 5) & 3) + 1
                back = back * pitch if op & 0x80 else back * 4
                for i in range(n * 4):
                    buf[p + i] = buf[p - back + i]
                p += n * 4
                x += n
            flags >>= 1
    px = bytearray()
    for y in range(h):
        px += buf[margin + y * pitch: margin + y * pitch + w]
    return px, w, h, s


def container(d):
    n = struct.unpack_from('<H', d)[0]
    base = 2 + 6 * n
    return [d[base + o: base + o + ln] for o, ln in (struct.unpack_from('<IH', d, 2 + 6 * i) for i in range(n))]


# ------------------------------------------------------------------------------------------ render


class Out:
    def __init__(self, root):
        self.root, self.index = root, []

    def save(self, file, name, im, sure='yes', note=''):
        d = os.path.join(self.root, file)
        os.makedirs(d, exist_ok=True)
        path = os.path.join(d, name + '.png')
        im.save(path)
        self.index.append({'file': file, 'name': name, 'png': os.path.relpath(path, self.root),
                           'w': im.width, 'h': im.height, 'sure': sure, 'note': note})


def find(game, name):
    for f in os.listdir(game):
        if f.lower() == name.lower():
            return os.path.join(game, f)
    return None


def load(game, name):
    p = find(game, name)
    return open(p, 'rb').read() if p else None


def render(game, out_dir):
    out = Out(out_dir)
    exe = Exe(find(game, 'San5WPK.exe'))
    UI = pal16(exe.read(0x4C1A08, 48))
    PRE = pal256_logical(exe.read(0x4C4798, 768))
    SND = pal256_logical(exe.read(0x4C4B60, 768))

    def bank(file, d, w, sure, note, name='all', colh=640, pal=UI, n=4):
        out.save(file, name, columns(planar(d, w, pal, n), colh), sure, note)

    # LOGO.S5: palette + five NPK16 pictures
    d = load(game, 'LOGO.S5')
    lp = [brg(d[3 * i:3 * i + 3], 17) for i in range(16)]
    o = 0x30
    for i in range(5):
        px, w, h, o = npk16(d, o)
        out.save('LOGO.S5', '%d' % i, to_image(px, w, lp, h), 'yes', 'NPK16 %dx%d' % (w, h))

    # PRE_END.s5: 640x400 8-bit, four 0xFA00 bands
    d = load(game, 'PRE_END.S5')
    out.save('PRE_END.S5', '0', to_image(d, 640, PRE, 400), 'yes', 'ending picture, palette 0x4C4798')

    # MAP256.S5 + PAL256.S5: 800x592 in 16-px column strips, four season palettes
    d, p = load(game, 'MAP256.S5'), load(game, 'PAL256.S5')
    strips = len(d) // (16 * 592)
    px = bytearray(16 * strips * 592)
    W = 16 * strips
    for c in range(strips):
        for y in range(592):
            o = (c * 592 + y) * 16
            px[y * W + c * 16: y * W + c * 16 + 16] = d[o:o + 16]
    for k in range(len(p) // 639):
        pal = [(0, 0, 0)] * 256
        for i in range(213):
            pal[32 + i] = brg(p[639 * k + 3 * i: 639 * k + 3 * i + 3])
        out.save('MAP256.S5', 'season%d' % k, to_image(px, W, pal, 592), 'yes', 'PAL256 table %d' % k)

    # MAINMAP.S5: 16-colour map, 16-px strips, plane-sequential inside each strip
    d = load(game, 'MAINMAP.S5')
    px = bytearray(800 * 592)
    for c in range(len(d) // 4736):
        for y in range(592):
            for j in range(2):
                bs = [d[c * 4736 + k * 1184 + 2 * y + j] for k in range(4)]
                for bit in range(8):
                    px[y * 800 + c * 16 + j * 8 + bit] = sum(((bs[k] >> (7 - bit)) & 1) << k for k in range(4))
    out.save('MAINMAP.S5', '0', to_image(px, 800, UI, 592), 'yes', '16-colour map')

    # FMAP.S5: 360x360 overview map
    d = load(game, 'FMAP.S5')
    out.save('FMAP.S5', '0', planar(d, 360, UI), 'yes', 'overview map 360x360')

    # MAINWIN.S5: main panel 272x304
    d = load(game, 'MAINWIN.S5')
    out.save('MAINWIN.S5', '0', planar(d, 272, UI), 'yes', 'main panel 272x304')

    # BTNGRP.S5
    d = load(game, 'BTNGRP.S5')
    # 26 command buttons 40x24 (normal, pressed); the green ones (from 13) are stored 8 px rotated,
    # so they read cleanly 16 bytes on
    for i in range(26):
        o = 480 * i + (16 if i >= 14 else 0)
        out.save('BTNGRP.S5', 'cmd%02d' % i, planar(d[o:o + 480], 40, UI, h=24), 'yes',
                 'command button 40x24 (pairs: normal, pressed)')
    out.save('BTNGRP.S5', 'icons', columns(planar(d[0x30C0:0x3680], 24, UI), 320), 'guess', 'small icons, 24 px wide')
    for i in range(4):
        out.save('BTNGRP.S5', 'ok%d' % i, planar(d[0x3680 + 400 * i: 0x3680 + 400 * (i + 1)], 40, UI), 'yes',
                 '40x20 button')
    out.save('BTNGRP.S5', 'plates', planar(d[0x3CC0:0x42C0], 64, UI), 'yes', 'blank button plates, 64 px wide')
    # 32x16 labels: 96 from 0x42C0, then colour bars, then 3 more labels half a label off
    offs = [0x42C0 + 256 * i for i in range(96)] + [0x42C0 + 27776 + 256 * i for i in range(3)]
    for i, o in enumerate(offs):
        out.save('BTNGRP.S5', 'lab%03d' % i, planar(d[o:o + 256], 32, UI), 'yes', 'command label 32x16')
    out.save('BTNGRP.S5', 'bars', planar(d[0x42C0 + 96 * 256: 0x42C0 + 27776], 32, UI), 'guess', 'colour bars, 32 px wide')

    # CALC.S5: number pad, two 192-px variants, then 32-px keys
    d = load(game, 'CALC.S5')
    out.save('CALC.S5', 'panel', planar(d[:0x3C00], 192, UI), 'yes', 'number pad frame 192x160')
    bank('CALC.S5', d[0x3C00:], 32, 'guess', 'keys, 32 px wide', 'keys', 320)

    # SOUNDGRP.S5
    d = load(game, 'SOUNDGRP.S5')
    sp = SND[16:32]
    bank('SOUNDGRP.S5', d[:0x15A0], 32, 'guess', 'sprites, width guessed', 'sprites', 320, sp)
    out.save('SOUNDGRP.S5', 'screen', planar(d[0x15A0:0x209A0], 640, sp), 'yes', 'sound check screen 640x400')
    out.save('SOUNDGRP.S5', 'art', to_image(d[0x209A0:0x943A0], 800, SND, 592), 'yes', '800x592 8-bit, palette 0x4C4B60')

    # Simple 4-plane screens and banks
    d = load(game, 'BUDOUKAI.S5')
    out.save('BUDOUKAI.S5', '0', planar(d, 328, UI), 'yes', 'tournament bracket 328 wide; 64 bytes left over')
    d = load(game, 'IKKIHAI.S5')
    out.save('IKKIHAI.S5', '0', columns(planar(d, 320, UI), 700), 'guess', 'duel panels, 320 wide; the tail is wider')
    d = load(game, 'IMODE.S5')
    for i in range(2):
        out.save('IMODE.S5', '%d' % i, planar(d[64000 * i: 64000 * (i + 1)], 320, UI), 'yes', '320x400')
    bank('IMODE.S5', d[128000:], 320, 'guess', 'rest at 320 wide', 'rest', 400)
    d = load(game, 'ITEM.S5')
    for i in range(len(d) // 3200):
        out.save('ITEM.S5', '%02d' % i, planar(d[3200 * i: 3200 * (i + 1)], 80, UI), 'yes', 'treasure 80x80')
    d = load(game, 'GRAPH.S5')
    bank('GRAPH.S5', d[:0x30C0], 32, 'guess', 'figures, 32 px wide', 'figures', 400)
    bank('GRAPH.S5', d[0x30C0:0x3A00], 24, 'guess', 'icons, 24 px wide', 'icons', 200)
    bank('GRAPH.S5', d[0x3A00:], 16, 'guess', '16 px wide (年, 月 glyphs, then tiles)', 'rest', 320)
    d = load(game, 'MAPANM.S5')
    bank('MAPANM.S5', d[:0x2F90], 48, 'guess', 'map animation frames, 48 px wide', 'anim', 300)
    out.save('MAPANM.S5', 'hex', planar(d[0x2F90:], 160, UI), 'yes', 'unit stat hexagon 160x127')
    d = load(game, 'HANIME.S5')
    bank('HANIME.S5', d[:0x7000], 32, 'guess', 'spell effects, 32 px wide', 'effects', 640)
    bank('HANIME.S5', d[0x7000:], 64, 'guess', 'spell casters, 64 px wide; the tail is another width', 'casters', 640)
    for f, w, colh in (('HENV.S5', 32, 480), ('IKKI1.S5', 64, 640), ('IKKI2.S5', 64, 640)):
        bank(f, load(game, f), w, 'guess', 'sprite bank drawn %d px wide' % w, 'all', colh)
    bank('HUNIT.S5', load(game, 'HUNIT.S5'), 16, 'guess', 'not decoded; drawn 16 px wide', 'all', 640)

    # 3-plane faces and event stills
    for f in ('KAODATA.S5', 'KAODATAP.S5', 'KAOEX.S5'):
        d = load(game, f)
        n = len(d) // 1920
        cols = 30
        sheet = Image.new('RGB', (64 * cols, 80 * ((n + cols - 1) // cols)))
        for i in range(n):
            sheet.paste(planar(d[1920 * i: 1920 * (i + 1)], 64, UI, 3), (64 * (i % cols), 80 * (i // cols)))
        out.save(f, 'sheet', sheet, 'yes', '%d faces 64x80, 3 planes, in rows of %d' % (n, cols))
    parts = ls11_parts(find(game, 'ESTL.S5'))
    for i, b in enumerate(parts):
        out.save('ESTL.S5', '%02d' % i, planar(b, 240, UI, 3), 'yes', 'event still 240x160, 3 planes')
    hp = ls11_parts(find(game, 'HEXGRP.S5'))
    for i, b in enumerate(hp):
        out.save('HEXGRP.S5', '%d' % i, columns(planar(b, 32, UI), 640), 'guess', 'not decoded; drawn 32 px wide')

    # CANM containers
    for i, b in enumerate(container(load(game, 'CANMA.S5'))):
        if b:
            out.save('CANMA.S5', '%03d' % i, planar(b, 32, UI), 'guess', 'figure sprites, 32 px wide')
    for i, b in enumerate(container(load(game, 'CANMB.S5'))):
        w = 256 if len(b) in (26624, 26496) else 32
        out.save('CANMB.S5', '%02d' % i, columns(planar(b, w, UI), 400), 'yes' if w == 256 else 'guess',
                 'room backdrop 256x208' if w == 256 else 'not decoded; drawn 32 wide')
    for i, b in enumerate(container(load(game, 'CANMD.S5'))):
        if len(b) > 28:
            out.save('CANMD.S5', '%02d' % i, planar(b[28:], 40, UI), 'guess', 'not decoded; header skipped, 40 wide')

    # FONT.S5 gaiji
    d = load(game, 'FONT.S5')
    n = len(d) // 32
    sheet = Image.new('RGB', (18 * 23, 18 * ((n + 22) // 23)), (40, 40, 40))
    for i in range(n):
        g = Image.new('RGB', (16, 16))
        g.putdata([(255, 255, 255) if (d[32 * i + 2 * y + x // 8] >> (7 - x % 8)) & 1 else (0, 0, 0)
                   for y in range(16) for x in range(16)])
        sheet.paste(g, (18 * (i % 23) + 1, 18 * (i // 23) + 1))
    out.save('FONT.S5', 'gaiji', sheet, 'yes', '92 gaiji 16x16 (SJIS EB9F..)')

    # PE resources
    for f in ('San5WPK_Launcher.exe', 'San5WPK.exe', 'San5WPK_gdf.dll'):
        p = find(game, f)
        if p:
            pe_images(out, f, p)

    with open(os.path.join(out_dir, 'index.json'), 'w', encoding='utf-8') as fp:
        json.dump(out.index, fp, ensure_ascii=False, indent=1)
    return out.index


def ls11_parts(path):
    return list(ls11.unpack(open(path, 'rb').read()))


def pe_images(out, name, path):
    """BITMAP resources and DATA blobs that are pictures."""
    d = open(path, 'rb').read()
    exe = Exe(path)
    rs = [s for s in exe.secs if s[0] == b'.rsrc']
    if not rs:
        return
    _, sva, _, raw = rs[0]

    def walk(off, depth, path_):
        named, ids = struct.unpack_from('<HH', d, raw + off + 12)
        for i in range(named + ids):
            nid, child = struct.unpack_from('<II', d, raw + off + 16 + 8 * i)
            if nid & 0x80000000:
                o = raw + (nid & 0x7FFFFFFF)
                ln = struct.unpack_from('<H', d, o)[0]
                key = d[o + 2:o + 2 + 2 * ln].decode('utf-16le')
            else:
                key = nid
            if child & 0x80000000:
                yield from walk(child & 0x7FFFFFFF, depth + 1, path_ + [key])
            else:
                rva, size = struct.unpack_from('<II', d, raw + child)
                yield path_ + [key], d[raw + rva - sva: raw + rva - sva + size]

    for keys, blob in walk(0, 0, []):
        typ, rid = keys[0], keys[1]
        im = None
        if typ == 2:  # RT_BITMAP
            hdr = struct.unpack_from('<I', blob)[0]
            bpp = struct.unpack_from('<H', blob, 14)[0]
            ncol = struct.unpack_from('<I', blob, 32)[0] or (1 << bpp if bpp <= 8 else 0)
            off = 14 + hdr + 4 * ncol
            bf = b'BM' + struct.pack('<IHHI', 14 + len(blob), 0, 0, off)
            try:
                im = Image.open(io.BytesIO(bf + blob)).convert('RGB')
            except Exception:
                im = None
        elif blob[:8] == b'\x89PNG\r\n\x1a\n' or blob[:2] == b'\xff\xd8' or blob[:2] == b'BM':
            im = Image.open(io.BytesIO(blob)).convert('RGB')
        if im is not None:
            out.save(name, 'res_%s_%s' % (typ, rid), im, 'yes', 'PE resource %s/%s' % (typ, rid))


if __name__ == '__main__':
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    idx = render(sys.argv[1], sys.argv[2])
    print('%d pictures written to %s' % (len(idx), sys.argv[2]))
