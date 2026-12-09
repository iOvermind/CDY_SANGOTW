"""Render every image of 三國志 (Steam San1) to PNG, read-only.

San1.exe is a PC-9801 emulator; the 1987 PC-98 game sits on two 2HD floppy images in the exe resource
BIN/FD (see docs/notes/san1-survey.md). This tool reads the resource from the PE file on disk (.rsrc is
plain text under SteamStub), decrypts and unpacks it, splits the D88 images, reads the FAT12 file systems
and decodes the graphics:

  PACKDATA.DAT  (A disk)  full-screen and inset pictures. One picture starts on each 1 KB boundary the
                previous one ends before: u16 width in pixels, u16 height, then the planes byte-interleaved
                (B, R, G per 8-pixel column). The first two rows are raw; after that byte 0x96 n repeats
                the byte two rows above for n bytes (n=1 is a literal 0x96, n=0 means 256), the count running
                on across planes, columns and rows. SANMAIN.EXE 0x463 (load at n KB) and 0x8A8 (decode).
  PICDATA.DAT   (B disk)  48x40 portraits, 720 bytes each (6 bytes x 40 rows x B,R,G), from offset 0;
                SANMAIN 0x31E4 also builds faces from the top 15, middle 10 and bottom 15 rows of
                faces in the same table. After them come animation scripts, one per 512-byte block,
                each followed by the sprite data it reads with B; SANMAIN 0x2EAA runs them. The script draws
                sprites (P/Q/V, plain copy), XOR deltas (M, 0x96 n skips n bytes), filled boxes (C) and
                PACKDATA pictures (U) on the screen. This tool runs each script on a blank screen and keeps a
                frame at each wait (W), so a scene that is drawn over a PACKDATA backdrop shows it too.
  KANJIF.DAT    (A disk)  the game's own 16x16 kanji for the graphic screens: glyphs (32 bytes, big-endian
                rows) from 0x4000; slots 0-127 are the gaiji 0x7620 + slot, slot 128 + i is the i-th JIS
                code (u16 little-endian) of the table at 0x3800. The first 0x3800 bytes are game tables
                and the tail after the last glyph is leftover Z80 code, neither of them graphics.
  USKCG.SYS     (A disk)  KOEI's gaiji: u16 count, then u16 JIS code + 32-byte glyph each.
  exe resources San1.exe and San1_Launcher.exe icons; the launcher's BITMAPs.

The game runs in the PC-98 640x200 graphic mode with the default 8-colour digital palette (it never
writes the palette ports), so PC-98 pictures are written line-doubled (x1, y2) to look as on screen;
--native keeps the stored size.

  python3 -I tools/img_san1.py <original/San1> <out dir> [--native]
Run with the repo's .venv (Pillow).
"""
import io, os, struct, sys
from PIL import Image
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import rsrc

M32 = 0xffffffff
# PC-98 digital palette: index = G<<2 | R<<1 | B
PALETTE = [(0, 0, 0), (0, 0, 255), (255, 0, 0), (255, 0, 255),
           (0, 255, 0), (0, 255, 255), (255, 255, 0), (255, 255, 255)]


# ---- BIN resource codec (LZSS + three XOR stages + CRC-32), as SAN1.exe 0x4137A0 ----

def _keystream(n, s):
    e = s
    for _ in range(n):
        e = ((e << 12) + 0x24d69) % 0xae529
        c = (e << 8) & M32
        hi = (c * 0x77f2655b) >> 32
        c = (((c - hi) & M32) >> 1) + hi
        yield (c >> 19) & 0xff


def _decrypt(b, key, salt):
    a = 0
    if key:
        a = 0xff
        for k in key:
            a ^= k
    s = (~(a ^ salt)) & 0xff
    b = bytearray(x ^ k for x, k in zip(b, _keystream(len(b), s)))
    r = (s >> 2) & 7
    for i, x in enumerate(b):
        b[i] = ((x << r) | (x >> (8 - r))) & 0xff if r else x
        r = (x >> 2) & 7
    p = s
    for i, x in enumerate(b):
        b[i] = x ^ p
        p = x
    return bytes(b)


def _lzss(src, size):
    ring, r, out, i, flags = bytearray(4096), 0xfee, bytearray(), 0, 0
    while len(out) < size and i < len(src):
        flags >>= 1
        if not flags & 0x100:
            flags = src[i] | 0xff00
            i += 1
        if flags & 1:
            c = src[i]
            i += 1
            out.append(c)
            ring[r] = c
            r = (r + 1) & 0xfff
        else:
            pos, ln = src[i] | ((src[i + 1] & 0xf0) << 4), (src[i + 1] & 0xf) + 3
            i += 2
            for k in range(ln):
                c = ring[(pos + k) & 0xfff]
                out.append(c)
                ring[r] = c
                r = (r + 1) & 0xfff
    return bytes(out[:size])


_CRC = []
for _i in range(256):
    _c = _i << 24
    for _ in range(8):
        _c = ((_c << 1) ^ 0x04c11db7) & M32 if _c & 0x80000000 else (_c << 1) & M32
    _CRC.append(_c)


def _crc(d):
    c = M32
    for x in d:
        c = ((c << 8) & M32) ^ _CRC[(c >> 24) ^ x]
    return (~c) & M32


def unpack_bin(blob, key):
    _, size, ck = struct.unpack_from('<III', blob)
    out = _lzss(_decrypt(blob[13:], key, blob[12]), size)
    assert _crc(out) == ck, 'BIN resource CRC mismatch'
    return out


# ---- D88 + FAT12 ----

def d88_disks(fd):
    disks, off = [], 0
    while off < len(fd):
        size = struct.unpack_from('<I', fd, off + 0x1c)[0]
        img = fd[off:off + size]
        off += size
        secs = {}
        for to in struct.unpack_from('<164I', img, 0x20):
            if not to:
                continue
            p, n = to, struct.unpack_from('<H', img, to + 4)[0]
            for _ in range(n):
                c, h, r = img[p], img[p + 1], img[p + 2]
                ln = struct.unpack_from('<H', img, p + 14)[0]
                secs[(c, h, r)] = img[p + 16:p + 16 + ln]
                p += 16 + ln
        disks.append(b''.join(secs[k] for k in sorted(secs)))
    return disks


def fat12_files(d):
    bps, spc, res, nf, nroot, _, _, spf = struct.unpack_from('<HBHBHHBH', d, 11)
    fat = d[res * bps:(res + spf) * bps]
    root = (res + nf * spf) * bps
    data = root + nroot * 32
    files = {}
    for i in range(nroot):
        e = d[root + 32 * i:root + 32 * i + 32]
        if e[0] == 0:
            break
        if e[0] == 0xe5 or e[11] & 0x18:
            continue
        name = (e[:8].rstrip() + (b'.' + e[8:11].rstrip() if e[8:11].strip() else b'')).decode('cp932')
        c, size, out = struct.unpack_from('<H', e, 26)[0], struct.unpack_from('<I', e, 28)[0], []
        while 2 <= c < 0xff0:
            out.append(d[data + (c - 2) * spc * bps:data + (c - 1) * spc * bps])
            v = struct.unpack_from('<H', fat, c * 3 // 2)[0]
            c = v >> 4 if c & 1 else v & 0xfff
        files[name] = b''.join(out)[:size]
    return files


def game_files(game):
    """{name: bytes} of both floppies, read from San1.exe's BIN resources."""
    res = {(t, n): b for t, n, _, b in rsrc.PE(open(os.path.join(game, 'San1.exe'), 'rb').read(),
                                                mapped=False).resources()}
    cfg = unpack_bin(res[('BIN', 'CFG')], None)
    key = cfg[4:cfg.index(0, 4)]  # 三國志 in Shift-JIS
    files = {}
    for disk in d88_disks(unpack_bin(res[('BIN', 'FD')], key)):
        files.update(fat12_files(disk))
    return files


# ---- PC-98 planar graphics ----

class Screen:
    """640x400 three-plane VRAM, 80 bytes a row, as A800 (B), B000 (R), B800 (G)."""

    def __init__(self, rows=400):
        self.rows = rows
        self.p = [bytearray(80 * rows) for _ in range(3)]
        self.used = 0

    def touch(self, y):
        self.used = max(self.used, y + 1)

    def image(self, x0=0, y0=0, wb=80, h=None):
        h = h or self.rows
        im = Image.new('P', (wb * 8, h))
        im.putpalette(sum(PALETTE, ()))
        px = bytearray(wb * 8 * h)
        for y in range(h):
            for xb in range(wb):
                o = (y0 + y) * 80 + x0 + xb
                b, r, g = self.p[0][o], self.p[1][o], self.p[2][o]
                base = (y * wb + xb) * 8
                for i in range(8):
                    m = 0x80 >> i
                    px[base + i] = (b & m and 1) | (r & m and 2) | (g & m and 4)
        im.putdata(px)
        return im


def interleaved(data, wb, h, off=0):
    """A raw byte-interleaved (B, R, G) sprite as an image."""
    s = Screen(h)
    for y in range(h):
        for x in range(wb):
            for k in range(3):
                s.p[k][y * 80 + x] = data[off + (y * wb + x) * 3 + k]
    return s.image(0, 0, wb, h)


def pack_planes(d, off):
    """Decode the PACKDATA picture at off: (Screen holding it at 0,0, width in bytes, height, end offset)
    or None."""
    if off + 4 > len(d):
        return None
    w, h = struct.unpack_from('<HH', d, off)
    wb, p = w // 8, off + 4
    if not (0 < wb <= 80 and 2 <= h <= 400):
        return None
    s = Screen(h)
    pl = s.p
    try:
        for y in range(2):
            for x in range(wb):
                for k in range(3):
                    pl[k][y * 80 + x] = d[p]
                    p += 1
        run = 0
        for y in range(2, h):
            for x in range(wb):
                o = y * 80 + x
                for k in range(3):
                    if run:
                        run -= 1
                        pl[k][o] = pl[k][o - 160]
                        continue
                    a = d[p]
                    p += 1
                    if a != 0x96:
                        pl[k][o] = a
                        continue
                    n = d[p]
                    p += 1
                    if n == 1:
                        pl[k][o] = 0x96
                        continue
                    run = (n or 256) - 1
                    pl[k][o] = pl[k][o - 160]
    except IndexError:
        return None
    return s, wb, h, p


def pack_picture(d, off):
    """(image, end offset) or None."""
    r = pack_planes(d, off)
    return r and (r[0].image(0, 0, r[1], r[2]), r[3])


def pack_pictures(d):
    """[(KB index, image)] following the chain from offset 0."""
    out, off = [], 0
    while off < len(d):
        r = pack_picture(d, off)
        if not r:
            off += 1024
            continue
        out.append((off // 1024, r[0]))
        off = (r[1] + 1023) & ~1023
    return out


def blit_pack(screen, d, kb, x, y):
    src, wb, h, _ = pack_planes(d, kb * 1024)
    for yy in range(min(h, screen.rows - y)):
        for xb in range(min(wb, 80 - x)):
            for k in range(3):
                screen.p[k][(y + yy) * 80 + x + xb] = src.p[k][yy * 80 + xb]
        screen.touch(y + yy)


FACE = 720  # 6 bytes x 40 rows x 3 planes


def script_starts(pic):
    """Offsets of the animation scripts: 512-byte blocks that parse as a script ending in 0xFF, reading
    sprite data with B and drawing something. Scripts may overlap the data another script reads."""
    return [o for o in range(0, len(pic), 512) if _script_ok(pic, o)]


ARGS = {'A': 2, 'B': 1, 'C': 5, 'D': 6, 'E': 0, 'F': 1, 'G': 0, 'H': 0, 'I': 1, 'J': 2, 'L': 0, 'M': 0,
        'O': 0, 'P': 2, 'Q': 3, 'R': 0, 'S': 2, 'T': 1, 'U': 3, 'V': 1, 'W': 0, 'X': 1, 'Y': 1}


def _ops(pic, off):
    s, p = pic[off:off + 512], 0
    while p < 512:
        c = chr(s[p]) if 0x41 <= s[p] <= 0x59 else None
        if c is None or c not in ARGS:
            return
        n = ARGS[c] + (c == 'V' and p >= 1 and s[p - 1] == 0x51)  # see run_script: the byte 3 back is Q
        yield p, c, s[p + 1:p + 1 + n]
        p += 1 + n


def _script_ok(pic, off):
    ops = list(_ops(pic, off))
    if not ops:
        return False
    p, _, args = ops[-1]
    end = off + p + 1 + len(args)
    return (end < len(pic) and pic[end] == 0xff and any(c == 'B' for _, c, _ in ops)
            and any(c in 'MPQU' for _, c, _ in ops))


def run_script(pic, pack, off):
    """Frames of the script at off, [(label, image)] one per wait plus the final screen, and the sprites
    it draws, [(index in 360-byte units, image)]."""
    s = pic[off:off + 512]
    fpos, buf = off + 512, b''
    scr = Screen(400)
    st = dict(w=1, h=1, x=0, y=0, ptr=0, scroll=0)
    frames, p, last, sprites = [], 0, None, {}

    def snap(tag):
        nonlocal last
        h = 200 if scr.used <= 200 else 400
        im = scr.image(0, 0, 80, h)
        b = im.tobytes()
        if b != last:
            frames.append((tag, im))
            last = b

    def fill(x0, y0, x1, y1, c):
        for y in range(y0, min(y1, scr.rows - 1) + 1):
            for x in range(x0, min(x1, 79) + 1):
                for k in range(3):
                    scr.p[k][y * 80 + x] = 0xff if c >> k & 1 else 0
            scr.touch(y)

    while p < 512:
        op = s[p]
        p += 1
        if not 0x41 <= op <= 0x59:
            break
        c = chr(op)
        if c == 'A':
            st['w'], st['h'] = s[p], s[p + 1]
            p += 2
        elif c == 'B':
            buf = pic[fpos:fpos + s[p] * 256]
            fpos += s[p] * 256
            p += 1
        elif c == 'C':
            fill(*s[p:p + 5])
            p += 5
        elif c == 'D':
            p += 6
        elif c in 'FIT':
            if c == 'T':
                st['t'] = s[p]
            p += 1
        elif c == 'J':
            p += 2
        elif c in 'EGHKN':
            if c in 'KN':
                break
        elif c == 'L':
            st['scroll'] = 1
        elif c == 'R':
            st['scroll'] = 2
        elif c == 'O':
            st['scroll'] = 0
        elif c in 'PQV':
            if c != 'V':
                n = s[p]
                p += 1
                st['sprite'] = buf[n * 360:n * 360 + st['w'] * st['h'] * 3]
                if len(st['sprite']) == st['w'] * st['h'] * 3:
                    sprites.setdefault((n, st['w'], st['h']), st['sprite'])
            x = s[p]
            p += 1
            if s[p - 3] == 0x51:  # SANMAIN 0x3005: the byte three back is Q -> a y follows
                y = s[p]
                p += 1
            else:
                y = st['y']
            spr, w, h = st.get('sprite', b''), st['w'], st['h']
            for yy in range(h):
                for xx in range(w):
                    i = (yy * w + xx) * 3
                    if i + 2 >= len(spr) or x + xx >= 80 or y + yy >= scr.rows:
                        continue
                    for k in range(3):
                        scr.p[k][(y + yy) * 80 + x + xx] = spr[i + k]
                scr.touch(min(y + yy, scr.rows - 1))
            if st['scroll']:
                cx = x - 1 if st['scroll'] == 1 else x + w
                if 0 <= cx < 80:
                    fill(cx, y, cx, y + h - 1, 0)
        elif c == 'S':
            st['ptr'] = s[p] | s[p + 1] << 8
            p += 2
        elif c == 'M':
            run, q = 0, st['ptr']
            for yy in range(st['h']):
                for xx in range(st['w']):
                    o = (st['y'] + yy) * 80 + st['x'] + xx
                    for k in range(3):
                        if run:
                            run -= 1
                            continue
                        a = buf[q] if q < len(buf) else 0
                        q += 1
                        if a != 0x96:
                            if o < 80 * scr.rows:
                                scr.p[k][o] ^= a
                            continue
                        n = (buf[q] if q < len(buf) else 1) - 1 & 0xff
                        q += 1
                        if n == 0 and o < 80 * scr.rows:
                            scr.p[k][o] ^= 0x96
                        run = n
                scr.touch(min(st['y'] + yy, scr.rows - 1))
            st['ptr'] = q
        elif c == 'U':
            x, y, n = s[p:p + 3]
            p += 3
            try:
                blit_pack(scr, pack, n, x, y)
            except (TypeError, struct.error):
                pass
            snap('U')
        elif c == 'W':
            snap('W')
        elif c == 'X':
            st['x'] = s[p]
            p += 1
        elif c == 'Y':
            st['y'] = s[p]
            p += 1
    snap('end')
    return frames, [(n, interleaved(b, w, h)) for (n, w, h), b in sorted(sprites.items())]


def glyph(b, scale=1):
    im = Image.new('1', (16, 16))
    for y in range(16):
        row = b[2 * y] << 8 | b[2 * y + 1]
        for x in range(16):
            if row & (0x8000 >> x):
                im.putpixel((x, y), 1)
    return im


def jis_char(code):
    hi, lo = code >> 8, code & 0xff
    if 0x21 <= hi <= 0x7e and 0x21 <= lo <= 0x7e:
        try:
            return bytes([0x1b, 0x24, 0x42, hi, lo]).decode('iso2022_jp')
        except UnicodeDecodeError:
            pass
    return '[%04X]' % code


def kanjif(d):
    """[(JIS code, glyph image)]: glyph slots 0-127 are the gaiji 0x7620 + slot (the unused ones are
    solid), slots 128 on follow the JIS table at 0x3800. The bytes after the last table glyph are
    leftover Z80 code, not graphics."""
    gaiji = []
    for k in range(128):
        b = d[0x4000 + 32 * k:0x4020 + 32 * k]
        if b != b'\xff' * 32:
            gaiji.append((0x7620 + k, glyph(b)))
    table = []
    for i in range((0x4000 - 0x3800) // 2):
        code = struct.unpack_from('<H', d, 0x3800 + 2 * i)[0]
        if not code:
            break
        o = 0x4000 + 32 * (128 + i)
        table.append((code, glyph(d[o:o + 32])))
    return gaiji + table


def uskcg(d):
    n = struct.unpack_from('<H', d)[0]
    return [(struct.unpack_from('<H', d, 2 + 34 * i)[0], glyph(d[4 + 34 * i:36 + 34 * i])) for i in range(n)]


def glyph_sheet(items, cols=32):
    rows = (len(items) + cols - 1) // cols
    sheet = Image.new('RGB', (cols * 18, rows * 18), (40, 40, 40))
    for i, (_, g) in enumerate(items):
        sheet.paste(Image.new('RGB', (16, 16), (255, 255, 255)), (i % cols * 18 + 1, i // cols * 18 + 1),
                    g.convert('L'))
    return sheet


def icon_image(b):
    if b[:4] == b'\x89PNG':
        return Image.open(io.BytesIO(b)).convert('RGBA')
    w, h2, _, bpp = struct.unpack_from('<iiHH', b, 4)
    ico = struct.pack('<HHHBBBBHHII', 0, 1, 1, w & 0xff, (h2 // 2) & 0xff, 0, 0, 1, bpp, len(b), 22) + b
    return Image.open(io.BytesIO(ico)).convert('RGBA')


def dib_image(b):
    hsz, _, _, _, bpp = struct.unpack_from('<IiiHH', b)
    colours = struct.unpack_from('<I', b, 32)[0] or (1 << bpp if bpp <= 8 else 0)
    head = b'BM' + struct.pack('<IHHI', 14 + len(b), 0, 0, 14 + hsz + 4 * colours)
    return Image.open(io.BytesIO(head + b)).convert('RGB')


def render(game, out, native=False):
    def save(im, *path):
        p = os.path.join(out, *path)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        if not native and im.mode == 'P':
            im = im.resize((im.width, im.height * 2), Image.NEAREST)
        im.save(p)
        return p

    files = game_files(game)
    pack, pic = files['PACKDATA.DAT'], files['PICDATA.DAT']
    log = []
    for kb, im in pack_pictures(pack):
        save(im, 'packdata', 'pack_%03d.png' % kb)
        log.append('packdata/pack_%03d.png\t%dx%d\tPACKDATA @0x%X' % (kb, im.width, im.height, kb * 1024))
    starts = script_starts(pic)
    nfaces = (starts[0] if starts else len(pic)) // FACE
    for i in range(nfaces):
        save(interleaved(pic, 6, 40, i * FACE), 'faces', 'face_%03d.png' % i)
    log.append('faces/face_000..%03d.png\t48x40\tPICDATA @0 + 720 n' % (nfaces - 1))
    for off in starts:
        frames, sprites = run_script(pic, pack, off)
        for j, (tag, im) in enumerate(frames):
            save(im, 'anim', 'anim_%03d_%02d.png' % (off // 512, j))
        for n, im in sprites:
            save(im, 'sprites', 'sprite_%03d_%03d.png' % (off // 512, n))
        log.append('anim/anim_%03d_*.png\tscript\tPICDATA @0x%X' % (off // 512, off))
    kf = kanjif(files['KANJIF.DAT'])
    glyph_sheet(kf).save(os.path.join(out, 'kanjif.png'))
    with open(os.path.join(out, 'kanjif.txt'), 'w', encoding='utf-8') as f:
        for i, (code, _) in enumerate(kf):
            f.write('%d\t%04X\t%s\n' % (i, code, jis_char(code)))
    ug = uskcg(files['USKCG.SYS'])
    glyph_sheet(ug).save(os.path.join(out, 'uskcg.png'))
    log.append('kanjif.png\t%d glyphs\tKANJIF.DAT; uskcg.png\t%d glyphs\tUSKCG.SYS' % (len(kf), len(ug)))
    for exe in ('San1.exe', 'San1_Launcher.exe'):
        path = os.path.join(game, exe)
        if not os.path.exists(path):
            continue
        for t, n, _, b in rsrc.PE(open(path, 'rb').read(), mapped=False).resources():
            tag = exe.split('.')[0].lower()
            if t == 3:
                p = os.path.join(out, 'exe', '%s_icon_%s.png' % (tag, n))
                os.makedirs(os.path.dirname(p), exist_ok=True)
                icon_image(b).save(p)
                log.append('exe/%s_icon_%s.png' % (tag, n))
            elif t == 2:
                p = os.path.join(out, 'exe', '%s_bitmap_%s.png' % (tag, n))
                os.makedirs(os.path.dirname(p), exist_ok=True)
                dib_image(b).save(p)
                log.append('exe/%s_bitmap_%s.png' % (tag, n))
    with open(os.path.join(out, 'index.tsv'), 'w', encoding='utf-8') as f:
        f.write('\n'.join(log) + '\n')
    return log


if __name__ == '__main__':
    args = [a for a in sys.argv[1:] if not a.startswith('--')]
    if len(args) != 2:
        sys.exit(__doc__)
    for line in render(args[0], args[1], '--native' in sys.argv):
        print(line)
