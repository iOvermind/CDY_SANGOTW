"""Render every picture in 三國志Ⅱ (Steam San2) to PNG, for finding the images that carry Japanese text.

  python3 -I tools/img_san2.py <steam San2 dir> <out dir>
Run with the repo's .venv (Pillow). Read-only: nothing under the Steam folder is written.

San2.exe is KOEI's PC-9801 emulator; the game is the PC-98 三国志Ⅱ (1990) on three floppy images kept
compressed in the PE resource BIN/FD (docs/notes/san2-survey.md). This tool unpacks that resource
(three-layer XOR/rotate cipher, LZSS, D88, FAT12) in memory, then decodes the picture files.
The .rsrc section is not encrypted by SteamStub, so the exe is read as is.

Picture formats (found in OPEN.EXE, END.EXE and MAIN.EXE; all 640x400, 8 digital colours,
three planes B=0xA800 R=0xB000 G=0xB800, colour = B | R<<1 | G<<2):

  nibble LZ   u16 width, u16 height, then commands over 4-pixel units ("nibbles": 4 px x 3 planes = 12 bits),
              row by row (OPEN.EXE 0x18BA, the same routine is in MAIN.EXE and END.EXE):
                0nnn gggg  BBBBRRRR  literal unit (G=gggg, R, B nibbles), repeated n+1 times
                10kk nnnn             copy n+1 units from k+1 units to the left
                11kk nnnn             copy n+1 units from k+1 rows above
              Used by OPENNING, ENDING, PACKDATA and GRPDATA.
  BRG raw     uncompressed, per byte column: B byte, R byte, G byte (MAIN.EXE 0x2D6 / OPEN.EXE 0xEC6).
              KAODATA portraits (64x80, 1920 bytes), MAPDATA, HEXDATA terrain tiles, some ENDING pictures.
  row planar  uncompressed, one row = B row, R row, G row; rows stored bottom first (END.EXE 0x1B21, a
              roll-down wipe).
  column bits uncompressed bit stream, MSB first: for each column left to right, for each row bottom to top,
              B, R, G bits (END.EXE 0x875, a scroll-in wipe from the right).
  1bpp        one plane, drawn in a single colour: the OPENNING prologue text (scrolled up in the green plane,
              OPEN.EXE 0xCF2), HEXDATA battle unit masks (MAIN.EXE 0x668), FONT.DAT gaiji (16x16).

File layouts are fixed offsets taken from the code that reads them (see LAYOUT below).
The palette is the standard 8-colour digital one; the games fade it in and out but do not remap it.
Windows BITMAP and ICON resources of San2.exe and San2_Launcher.exe are written as they are.

Output: <out>/<FILE>_<nn>.png and <out>/index.tsv (name, source, offset, width, height, format, note).
"""
import io, os, struct, sys
from PIL import Image

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import rsrc  # noqa: E402

RT_BITMAP, RT_ICON = 2, 3
PAL = [0, 0, 0, 0, 0, 255, 255, 0, 0, 255, 0, 255, 0, 255, 0, 0, 255, 255, 255, 255, 0, 255, 255, 255]


# ---- BIN/FD resource: cipher, LZSS, CRC ---------------------------------------------------------

def _crc_table():
    t = []
    for i in range(256):
        c = i << 24
        for _ in range(8):
            c = ((c << 1) ^ 0x04C11DB7) & 0xffffffff if c & 0x80000000 else (c << 1) & 0xffffffff
        t.append(c)
    return t


_CRC = _crc_table()


def crc32_msb(b):
    c = 0xffffffff
    for x in b:
        c = ((c << 8) & 0xffffffff) ^ _CRC[(c >> 24) ^ x]
    return c ^ 0xffffffff


def decipher(src, seed):
    """San2.exe 0x42E4B0: LCG stream XOR, rotate by the previous byte, XOR with the previous byte."""
    b = bytearray(src)
    s = seed
    for i in range(len(b)):
        s = ((s << 12) + 0x24D69) % 0xAE529
        c = (s << 8) & 0xffffffff
        hi = (c * 0x77F2655B) >> 32
        b[i] ^= ((((c - hi) >> 1) + hi) >> 19) & 0xff
    r = (seed >> 2) & 7
    for i in range(len(b)):
        a = b[i]
        b[i] = ((a << r) | (a >> (8 - r))) & 0xff if r else a
        r = (a >> 2) & 7
    p = seed & 0xff
    for i in range(len(b)):
        a = b[i]
        b[i] = a ^ p
        p = a
    return bytes(b)


def lzss(src, n):
    """San2.exe 0x42E1C0: 4 KB ring starting at 0xFEE, match length + 3."""
    ring = bytearray(4096)
    r, i, flags, out = 0xFEE, 0, 0, bytearray()
    while len(out) < n and i < len(src):
        flags >>= 1
        if not flags & 0x100:
            flags = src[i] | 0xff00
            i += 1
            if i >= len(src):
                break
        if flags & 1:
            c = src[i]
            i += 1
            out.append(c)
            ring[r] = c
            r = (r + 1) & 0xfff
        else:
            if i + 1 >= len(src):
                break
            p = src[i] | ((src[i + 1] & 0xf0) << 4)
            ln = (src[i + 1] & 0xf) + 3
            i += 2
            for k in range(ln):
                c = ring[(p + k) & 0xfff]
                out.append(c)
                ring[r] = c
                r = (r + 1) & 0xfff
    return bytes(out[:n])


def unpack_bin(blob, key=b''):
    _, size, crc = struct.unpack_from('<3I', blob)
    x = 0xff ^ blob[12]
    for c in key:
        x ^= c
    for seed in (x, x ^ 0xff):  # CFG (no key) decodes with x, FD (keyed by the CFG title) with ~x
        out = lzss(decipher(blob[13:], seed), size)
        if len(out) == size and crc32_msb(out) == crc:
            return out
    raise ValueError('BIN resource: CRC mismatch')


def disks(exe_path):
    """{'A': {name: bytes}, 'B': ..., 'D': ...} from San2.exe BIN/CFG and BIN/FD."""
    res = {(t, n): b for t, n, _, b in rsrc.PE(open(exe_path, 'rb').read(), mapped=False).resources()}
    cfg = unpack_bin(res[('BIN', 'CFG')])
    fd = unpack_bin(res[('BIN', 'FD')], cfg[4:].split(b'\0')[0])
    out, o = {}, 0
    for letter in 'ABD':
        size = struct.unpack_from('<I', fd, o + 0x1c)[0]
        secs = []
        for t in struct.unpack_from('<164I', fd, o + 0x20):
            if not t:
                continue
            p = o + t
            for _ in range(struct.unpack_from('<H', fd, p + 4)[0]):
                c, h, r = fd[p], fd[p + 1], fd[p + 2]
                n = struct.unpack_from('<H', fd, p + 14)[0]
                secs.append(((c, h, r), fd[p + 16:p + 16 + n]))
                p += 16 + n
        out[letter] = fat12(b''.join(d for _, d in sorted(secs)))
        o += size
    return out


def fat12(img):
    """PC-98 2HD FAT12: 1024-byte sectors, FAT at 1, root directory at 5 (192 entries), data from 11."""
    fat = img[0x400:0xc00]

    def nxt(c):
        v = struct.unpack_from('<H', fat, c * 3 // 2)[0]
        return v >> 4 if c & 1 else v & 0xfff
    files = {}
    for i in range(192):
        e = img[0x1400 + 32 * i:0x1420 + 32 * i]
        if e[0] in (0, 0xe5) or e[11] & 0x18:
            continue
        name = e[:8].decode('cp932').rstrip() + '.' + e[8:11].decode('cp932').rstrip()
        c, size = struct.unpack_from('<HI', e, 26)
        data, n = bytearray(), 0
        while 2 <= c < 0xff0 and n < 4000:
            s = 11 + c - 2
            data += img[s * 1024:(s + 1) * 1024]
            c, n = nxt(c), n + 1
        files[name.rstrip('.')] = bytes(data[:size])
    return files


# ---- PC-98 picture decoders -----------------------------------------------------------------------

def _unit_table():
    """12-bit unit (G<<8 | R<<4 | B) -> 4 colour indices."""
    t = []
    for v in range(4096):
        t.append(bytes(((v >> s) & 1) | ((v >> (4 + s)) & 1) << 1 | ((v >> (8 + s)) & 1) << 2
                       for s in (3, 2, 1, 0)))
    return t


_UNITS = _unit_table()
STRIDE = 160  # units per VRAM row


def image(w, h, px):
    im = Image.new('P', (w, h))
    im.putpalette(PAL + [0] * (768 - len(PAL)))
    im.frombytes(bytes(px))
    return im


def nibble(d, o):
    """Nibble LZ at d[o:] -> (image, end offset). Copies reach outside the picture as on the real
    screen; the picture is decoded at x=0 under four blank rows."""
    w, h = struct.unpack_from('<HH', d, o)
    if not (0 < w <= 640 and 0 < h <= 400):
        raise ValueError('nibble LZ: bad header at %#x' % o)
    p, nw, top = o + 4, (w + 3) // 4, 4
    buf = [0] * (STRIDE * (h + top + 1) + 64)
    row = top * STRIDE
    for _ in range(h):
        di, left = row, nw
        while left > 0:
            b = d[p]
            p += 1
            if b & 0x80:
                n = (b & 0xf) + 1
                k = ((b >> 4) & 3) + 1
                src = di - (k * STRIDE if b & 0x40 else k)
                for i in range(n):
                    buf[di + i] = buf[src + i]
            else:
                n = ((b >> 4) & 7) + 1
                v = (b & 0xf) << 8 | d[p]
                p += 1
                buf[di:di + n] = [v] * n
            di += n
            left -= n
        row += STRIDE
    px = bytearray()
    for y in range(h):
        r = (y + top) * STRIDE
        px += b''.join(_UNITS[v] for v in buf[r:r + nw])[:w]
    return image(w, h, px), p


def _bits(b, r, g):
    return bytes(((b >> s) & 1) | ((r >> s) & 1) << 1 | ((g >> s) & 1) << 2 for s in range(7, -1, -1))


def brg(d, o, wb, h):
    """Uncompressed, B R G bytes per byte column, rows top first."""
    px = bytearray()
    for i in range(wb * h):
        px += _bits(d[o + 3 * i], d[o + 3 * i + 1], d[o + 3 * i + 2])
    return image(wb * 8, h, px)


def row_planar_bottom_up(d, o, wb, h):
    rows = []
    for i in range(h):
        q = o + i * wb * 3
        rows.append(b''.join(_bits(d[q + x], d[q + wb + x], d[q + 2 * wb + x]) for x in range(wb)))
    return image(wb * 8, h, b''.join(reversed(rows)))


def column_bits(d, o, w, h):
    px, bit = bytearray(w * h), o * 8
    for c in range(w):
        for i in range(h):
            v = 0
            for plane in range(3):
                v |= ((d[bit >> 3] >> (7 - (bit & 7))) & 1) << plane
                bit += 1
            px[(h - 1 - i) * w + c] = v
    return image(w, h, px)


def mono(d, o, wb, h, colour=7):
    px = bytearray()
    for i in range(wb * h):
        px += bytes(colour if d[o + i] >> s & 1 else 0 for s in range(7, -1, -1))
    return image(wb * 8, h, px)


# ---- file layouts ----------------------------------------------------------------------------------

def chain(d, o, end=None):
    """Consecutive nibble-LZ pictures from o up to end (or the end of the file)."""
    out = []
    end = len(d) if end is None else end
    while o < end:
        im, p = nibble(d, o)
        out.append((o, 'nibble', im, ''))
        o = p
    return out


def openning(d):
    # OPEN.EXE: logo at 0, prologue text 0x604 (0x5028 bytes, 1 plane, 38 bytes x 540 rows, scrolled
    # up in the green plane), 0x562c scene, 0xACBC five 224x96 mouth frames, 0x14A3C... six pictures.
    out = chain(d, 0, 0x604)
    out.append((0x604, '1bpp', mono(d, 0x604, 38, 540, colour=4), 'prologue text, scrolls up in green'))
    out += chain(d, 0x562c, 0xacbc)
    for i in range(5):
        out.append((0xacbc + i * 0x1f80, 'brg', brg(d, 0xacbc + i * 0x1f80, 28, 96), 'animation frame'))
    out += chain(d, 0x14a3c)
    return out


def ending(d):
    # END.EXE 0x0C6..0x2DA
    out = chain(d, 0, 0x2e98)
    out.append((0x2e98, 'column bits', column_bits(d, 0x2e98, 320, 208), 'scroll-in wipe'))
    out += chain(d, 0x9018, 0x1c3ff)
    out.append((0x1c3ff, 'row planar', row_planar_bottom_up(d, 0x1c3ff, 40, 224), 'roll-down wipe'))
    out.append((0x22cff, 'brg', brg(d, 0x22cff, 26, 192), ''))
    out.append((0x2677f, 'brg', brg(d, 0x2677f, 40, 224), ''))
    out.append((0x2d07f, 'brg', brg(d, 0x2d07f, 27, 80), ''))
    return out


def kaodata(files):
    """Portraits 64x80, 1920 bytes each. Face n: 1-95 KAODATA1, 96-191 KAODATA2, 192- KAODATA3
    (MAIN.EXE 0x319C). KAODATA3 holds 28 faces, then 8 sets of montage parts for generic officers
    (MAIN.EXE 0x3084): 5 parts x 4 variants, part i of size SIZE[i] read from set*0x37E0 + 0xD200 + BASE[i]
    + variant*SIZE[i] and put at byte AT[i] of the face (parts 2-4 are ORed on)."""
    out = []
    for name, first in (('KAODATA1.DAT', 1), ('KAODATA2.DAT', 96), ('KAODATA3.DAT', 192)):
        d = files[name]
        n = 28 if name == 'KAODATA3.DAT' else len(d) // 1920
        for i in range(n):
            out.append((name, i * 1920, 'brg', brg(d, i * 1920, 8, 80), 'face %d' % (first + i)))
    d = files['KAODATA3.DAT']
    size, at, base = (0x318, 0x468, 0x228, 0x228, 0x228), (0, 0x318, 0x1f8, 0x2b8, 0x3d8), (0, 0xc60, 0x1e00, 0x26a0, 0x2f40)
    for s in range(8):
        for v in range(4):
            face = bytearray(1920)
            for part in range(5):
                o = 0xd200 + s * 0x37e0 + base[part] + v * size[part]
                for k in range(size[part]):
                    face[at[part] + k] |= d[o + k]
            out.append(('KAODATA3.DAT', 0xd200 + s * 0x37e0, 'montage', brg(bytes(face), 0, 8, 80),
                        'generic face set %d, all parts variant %d' % (s, v)))
    return out


MAP_PIECES = [  # MAIN.EXE 0x2E32..0x2F52: offset, x byte, y, width bytes, height
    (0x0, 0, 0, 37, 400), (0xad70, 37, 0, 43, 8), (0xb178, 37, 392, 43, 8), (0xb580, 79, 8, 1, 384),
    (0xba00, 37, 122, 42, 32), (0xc9c0, 37, 154, 1, 108), (0xcb04, 78, 154, 1, 108), (0xcc48, 37, 262, 42, 32)]


def mapdata(d):
    out, screen = [], Image.new('P', (640, 400))
    screen.putpalette(PAL + [0] * (768 - len(PAL)))
    for o, x, y, wb, h in MAP_PIECES:
        im = brg(d, o, wb, h)
        screen.paste(im, (x * 8, y))
        out.append((o, 'brg', im, 'at x=%d y=%d' % (x * 8, y)))
    out.insert(0, (0, 'brg', screen, 'all pieces placed as on the strategy screen'))
    return out


def hexdata(d):
    # MAIN.EXE 0x3CCA: terrain tiles 0x31F8 (7 x 32x32, 0x180 bytes); battle units 0x3C78 (4 sets x 3 frames,
    # 48x36 1bpp, drawn in one colour by 0x668). 0..0x31F8 is map data, not pictures.
    out = [(0x31f8 + i * 0x180, 'brg', brg(d, 0x31f8 + i * 0x180, 4, 32), 'battle terrain tile %d' % i) for i in range(7)]
    out += [(0x3c78 + i * 216, '1bpp', mono(d, 0x3c78 + i * 216, 6, 36), 'battle unit %d frame %d' % (i // 3, i % 3))
            for i in range(12)]
    return out


def font(d):
    """FONT.DAT: 117 KOEI gaiji, 16x16 1bpp, row-major; sheet of 13 per row (SJIS EB9F..)."""
    cols, n = 13, len(d) // 32
    sheet = Image.new('P', (cols * 18, (n + cols - 1) // cols * 18))
    sheet.putpalette(PAL + [0] * (768 - len(PAL)))
    for i in range(n):
        sheet.paste(mono(d, i * 32, 2, 16), (i % cols * 18 + 1, i // cols * 18 + 1))
    return [(0, '1bpp', sheet, '117 gaiji glyphs, 13 per row')]


def main_exe(d):
    """Small 1bpp shapes in the MAIN.EXE data segment (paragraph 0x3046 after the 0x5C00-byte header), drawn
    in one colour by 0x450: a 8x16 block (DS 0x36AE), a 16x8 arrow (0x36F6), four 8x8 rounded corners
    (0x3706..0x371E). The 16x16 disc at 0x36D2 is not referenced by an immediate; its size is a guess."""
    base = 0x5c00 + 0x30460
    shapes = [(0x36ae, 1, 16, 'block'), (0x36d2, 2, 16, 'disc (size guessed)'), (0x36f6, 2, 8, 'arrow'),
              (0x3706, 1, 8, 'corner'), (0x370e, 1, 8, 'corner'), (0x3716, 1, 8, 'corner'), (0x371e, 1, 8, 'corner')]
    return [(base + o, '1bpp', mono(d, base + o, wb, h), 'DS %#x %s' % (o, note)) for o, wb, h, note in shapes]


def dib(b, icon=False):
    if icon:  # icon image: DIB with XOR + AND rows, header height doubled
        b = b[:8] + struct.pack('<i', struct.unpack_from('<i', b, 8)[0] // 2) + b[12:]
    hsz, _, _, _, bpp = struct.unpack_from('<IiiHH', b)
    colours = struct.unpack_from('<I', b, 32)[0] or (1 << bpp if bpp <= 8 else 0)
    head = b'BM' + struct.pack('<IHHI', 14 + len(b), 0, 0, 14 + hsz + 4 * colours)
    return Image.open(io.BytesIO(head + b)).convert('RGB')


def render(game, out):
    os.makedirs(out, exist_ok=True)
    fs = disks(os.path.join(game, 'San2.exe'))
    a, b = fs['A'], fs['B']
    rows = []

    def save(stem, items):
        for i, (o, fmt, im, note) in enumerate(items):
            name = '%s_%02d.png' % (stem, i)
            im.save(os.path.join(out, name))
            rows.append((name, stem, '%#x' % o, im.width, im.height, fmt, note))

    save('OPENNING', openning(b['OPENNING.DAT']))
    save('ENDING', ending(b['ENDING.DAT']))
    save('PACKDATA', chain(b['PACKDATA.DAT'], 0))
    save('GRPDATA', chain(a['GRPDATA.DAT'], 0))
    save('MAPDATA', mapdata(a['MAPDATA.DAT']))
    save('HEXDATA', hexdata(a['HEXDATA.DAT']))
    save('FONT', font(a['FONT.DAT']))
    save('MAINEXE', main_exe(a['MAIN.EXE']))
    count = {}
    for name, o, fmt, im, note in kaodata(b):
        stem = name.split('.')[0]
        count[stem] = count.get(stem, -1) + 1
        fn = '%s_%03d.png' % (stem, count[stem])
        im.save(os.path.join(out, fn))
        rows.append((fn, stem, '%#x' % o, im.width, im.height, fmt, note))
    for exe in ('San2.exe', 'San2_Launcher.exe'):
        for t, n, _, blob in rsrc.PE(open(os.path.join(game, exe), 'rb').read(), mapped=False).resources():
            if t in (RT_BITMAP, RT_ICON):
                kind = 'BITMAP' if t == RT_BITMAP else 'ICON'
                fn = '%s_%s_%s.png' % (exe.split('.')[0], kind, n)
                im = dib(blob, t == RT_ICON)
                im.save(os.path.join(out, fn))
                rows.append((fn, exe, '%s %s' % (kind, n), im.width, im.height, 'dib', ''))
    with open(os.path.join(out, 'index.tsv'), 'w', encoding='utf-8') as f:
        f.write('name\tsource\toffset\twidth\theight\tformat\tnote\n')
        for r in rows:
            f.write('\t'.join(map(str, r)) + '\n')
    return rows


if __name__ == '__main__':
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    print(len(render(sys.argv[1], sys.argv[2])), 'images')
