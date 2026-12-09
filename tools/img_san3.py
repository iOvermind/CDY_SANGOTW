"""Render every picture in the 三國志Ⅲ (Steam San3) game folder to PNG, read only.

Sources and formats:
- *.BMP: plain Windows BMPs, 8 bits per pixel, each with its own 256-colour palette (bottom-up rows).
  Rendered as is with that palette.
- San3.exe, San3_Launcher.exe RT_BITMAP: DIBs without the file header (8, 4 and 24 bits per pixel,
  each with its own colour table). The .rsrc section is not encrypted by SteamStub, so no decryption is
  needed. RT_ICON and RT_CURSOR are rendered too (icon: XOR image, AND mask as transparency).
- SAN3.HLP |bmN: WinHelp SHG/MRB pictures inside the help file's internal file system (B+ tree
  directory). Device-dependent (type 5) and device-independent (type 6) bitmaps are decoded with
  WinHelp's RunLen, LZ77 and LZ77+RunLen packing. Metafile pictures (type 8) are not rendered.
- HEXMASK.S3: 1 bit per pixel hex masks, 24x20 pixels each (3 bytes a row, MSB first, 0 = inside).
  Rendered as a sheet of all masks.
- HEXDATA.S3: not a picture but per-hex terrain codes for the battle maps. Rendered best effort as an
  index image, 20 bytes a row (the strongest autocorrelation), through STDPAL.BMP's palette.
- *.AVI: with ffmpeg on PATH, one frame a second goes to avi/ (Cinepak, needs no extra codec).

  python3 -I tools/img_san3.py <San3 game dir> <out dir>
writes <out>/bmp/*.png, <out>/exe/<exe>_<type>_<id>.png, <out>/hlp/bmN_K.png, <out>/s3/*.png,
<out>/avi/*.png and <out>/index.tsv (file, index, size, format, note). Run with the repo's .venv
(Pillow, pefile)."""
import glob, io, os, shutil, struct, subprocess, sys
from PIL import Image

RT_CURSOR, RT_BITMAP, RT_ICON = 1, 2, 3


def bmp_from_dib(dib):
    """Prepend a BITMAPFILEHEADER to a packed DIB so Pillow reads it."""
    hs, w, h, planes, bpp, comp = struct.unpack('<IiiHHI', dib[:20])
    clr = struct.unpack('<I', dib[32:36])[0]
    if bpp <= 8 and not clr:
        clr = 1 << bpp
    off = 14 + hs + 4 * clr if bpp <= 8 else 14 + hs + (12 if comp == 3 else 0)
    return Image.open(io.BytesIO(b'BM' + struct.pack('<IHHI', 14 + len(dib), 0, 0, off) + dib))


def icon_image(dib):
    """RT_ICON / RT_CURSOR DIB: height counts XOR and AND images; the AND mask becomes alpha."""
    hs, w, h2, planes, bpp = struct.unpack('<IiiHH', dib[:16])
    h = h2 // 2
    d = bytearray(dib)
    d[8:12] = struct.pack('<i', h)
    img = bmp_from_dib(bytes(d)).convert('RGBA')
    clr = struct.unpack('<I', dib[32:36])[0] or (1 << bpp if bpp <= 8 else 0)
    xor_stride = ((w * bpp + 31) // 32) * 4
    and_off = hs + 4 * clr + xor_stride * h
    and_stride = ((w + 31) // 32) * 4
    px = img.load()
    for y in range(h):
        row = dib[and_off + (h - 1 - y) * and_stride:][:and_stride]
        for x in range(w):
            if len(row) > x // 8 and row[x // 8] >> (7 - x % 8) & 1:
                px[x, y] = (0, 0, 0, 0)
    return img


def pe_images(path):
    import pefile
    pe = pefile.PE(path, fast_load=True)
    pe.parse_data_directories(directories=[pefile.DIRECTORY_ENTRY['IMAGE_DIRECTORY_ENTRY_RESOURCE']])
    for t in pe.DIRECTORY_ENTRY_RESOURCE.entries:
        if t.id not in (RT_CURSOR, RT_BITMAP, RT_ICON):
            continue
        for e in t.directory.entries:
            name = str(e.name) if e.name is not None else str(e.id)
            for lang in e.directory.entries:
                s = lang.data.struct
                data = pe.get_data(s.OffsetToData, s.Size)
                if t.id == RT_CURSOR:
                    data = data[4:]          # hotspot x, y
                kind = {RT_CURSOR: 'CURSOR', RT_BITMAP: 'BITMAP', RT_ICON: 'ICON'}[t.id]
                try:
                    img = bmp_from_dib(data) if t.id == RT_BITMAP else icon_image(data)
                    bpp = struct.unpack('<H', data[14:16])[0]
                    yield kind, name, img, '%d bpp DIB' % bpp
                except Exception as ex:      # PNG icons and the like
                    try:
                        yield kind, name, Image.open(io.BytesIO(data)), 'embedded image'
                    except Exception:
                        yield kind, name, None, 'undecoded: %s' % ex


# ---- WinHelp ----

def hlp_files(data):
    """Internal file system of a WinHelp 3.1/4 file: name -> bytes."""
    magic, dir_start = struct.unpack('<II', data[:8])
    assert magic == 0x00035F3F, 'not a WinHelp file'

    def ifile(off):
        reserved, used, flags = struct.unpack('<IIB', data[off:off + 9])
        return data[off + 9:off + 9 + used]
    d = ifile(dir_start)
    (bmagic, bflags, page_size), structure = struct.unpack('<HHH', d[:6]), d[6:22]
    _, splits, root, _, total, levels, entries = struct.unpack('<HHHhHHI', d[22:38])
    pages = d[38:]

    def page(n):
        return pages[n * page_size:(n + 1) * page_size]
    n = root
    for _ in range(levels - 1):                          # leftmost child down to the leaves
        n = struct.unpack('<H', page(n)[4:6])[0]
    out = {}
    while n != 0xFFFF:
        p = page(n)
        count, prev, nxt = struct.unpack('<HhH', p[2:8])
        pos = 8
        for _ in range(count):
            end = p.index(b'\0', pos)
            name = p[pos:end].decode('cp932', 'replace')
            out[name] = ifile(struct.unpack('<I', p[end + 1:end + 5])[0])
            pos = end + 5
        n = nxt
    return out


def cushort(b, p):
    return (b[p] >> 1, p + 1) if not b[p] & 1 else (struct.unpack('<H', b[p:p + 2])[0] >> 1, p + 2)


def culong(b, p):
    return ((struct.unpack('<H', b[p:p + 2])[0] >> 1, p + 2) if not b[p] & 1
            else (struct.unpack('<I', b[p:p + 4])[0] >> 1, p + 4))


def unlz77(src):
    out, p = bytearray(), 0
    while p < len(src):
        flags = src[p]; p += 1
        for bit in range(8):
            if p >= len(src):
                break
            if flags >> bit & 1:
                w = struct.unpack('<H', src[p:p + 2])[0]; p += 2
                ln, dist = (w >> 12) + 3, (w & 0xFFF) + 1
                for _ in range(ln):
                    out.append(out[-dist] if dist <= len(out) else 0x20)
            else:
                out.append(src[p]); p += 1
    return bytes(out)


def unrunlen(src):
    out, p = bytearray(), 0
    while p < len(src):
        n = src[p]; p += 1
        if n & 0x80:
            out += src[p:p + (n & 0x7F)]; p += n & 0x7F
        else:
            out += bytes([src[p]]) * n; p += 1
    return bytes(out)


def shg_pictures(b):
    """Pictures of one |bm file (SHG/MRB): yields (index, image or None, note)."""
    magic, count = struct.unpack('<HH', b[:4])
    if magic not in (0x506C, 0x706C):
        yield 0, None, 'undecoded: magic %04X' % magic
        return
    for i in range(count):
        base = struct.unpack('<I', b[4 + 4 * i:8 + 4 * i])[0]
        ptype, packing = b[base], b[base + 1]
        p = base + 2
        if ptype == 8:
            yield (i,) + wmf_picture(b, base, packing)
            continue
        if ptype != 5 and ptype != 6:
            yield i, None, 'undecoded: picture type %d' % ptype
            continue
        xdpi, p = culong(b, p); ydpi, p = culong(b, p)
        planes, p = cushort(b, p); bpp, p = cushort(b, p)
        w, p = culong(b, p); h, p = culong(b, p)
        used, p = culong(b, p); important, p = culong(b, p)
        csize, p = culong(b, p); hsize, p = culong(b, p)
        coff, hoff = struct.unpack('<II', b[p:p + 8]); p += 8
        ncol = used or (1 << bpp if bpp <= 8 else 0)
        if ptype == 6:
            pal = b[p:p + 4 * ncol]
        else:                                            # DDB: monochrome unless told otherwise
            ncol = 1 << bpp if bpp <= 8 else 0
            pal = b''.join(bytes((v, v, v, 0)) for v in
                           ([0, 255] if bpp == 1 else [i * 255 // max(1, ncol - 1) for i in range(ncol)]))
        raw = b[base + coff:base + coff + csize]
        raw = {0: lambda r: r, 1: unrunlen, 2: unlz77, 3: lambda r: unrunlen(unlz77(r))}[packing](raw)
        if ptype == 5:                                   # DDB rows are word aligned, top-down
            src_stride = ((w * bpp + 15) // 16) * 2
            stride = ((w * bpp + 31) // 32) * 4
            rows = [raw[y * src_stride:(y + 1) * src_stride].ljust(stride, b'\0') for y in range(h)]
            raw = b''.join(reversed(rows))
        stride = ((w * bpp + 31) // 32) * 4
        raw = raw[:stride * h].ljust(stride * h, b'\0')
        hdr = struct.pack('<IiiHHIIiiII', 40, w, h, 1, bpp, 0, len(raw), 0, 0, ncol, 0)
        try:
            yield i, bmp_from_dib(hdr + pal + raw), 'SHG type %d, %d bpp, packing %d' % (ptype, bpp, packing)
        except Exception as ex:
            yield i, None, 'undecoded: %s' % ex


def wmf_picture(b, base, packing):
    """Metafile picture (type 8). Only DIBs drawn by META_STRETCHDIB or META_DIBSTRETCHBLT records are
    rendered (the help file's one metafile is a single STRETCHDIB); vector records are not."""
    p = base + 2
    mmode, p = cushort(b, p)
    p += 4                                               # width, height (ushort each)
    dsize, p = culong(b, p); csize, p = culong(b, p); hsize, p = culong(b, p)
    coff = struct.unpack('<I', b[p:p + 4])[0]
    raw = b[base + coff:base + coff + csize]
    raw = {0: lambda r: r, 1: unrunlen, 2: unlz77, 3: lambda r: unrunlen(unlz77(r))}[packing](raw)
    q, imgs, other = 18, [], set()
    while q + 6 <= len(raw):
        size, fn = struct.unpack('<IH', raw[q:q + 6])
        if size == 0 or fn == 0:
            break
        if fn == 0x0F43:                                 # STRETCHDIB: rop, usage, 8 shorts, DIB
            imgs.append(bmp_from_dib(raw[q + 28:q + 2 * size]))
        elif fn == 0x0B41:                               # DIBSTRETCHBLT: rop, 8 shorts, DIB
            imgs.append(bmp_from_dib(raw[q + 26:q + 2 * size]))
        elif fn not in (0x0103, 0x020B, 0x020C, 0x00F7, 0x0234, 0x0035):
            other.add(fn)
        q += 2 * size
    if not imgs:
        return None, 'undecoded: metafile without DIB records'
    note = 'WMF with %d DIB record(s)' % len(imgs) + ('; vector records %s not drawn' % sorted(other) if other else '')
    return imgs[0], note


# ---- .S3 data ----

def hexmask_sheet(data):
    w, h = 24, 20
    n = len(data) // (3 * h)
    cols = 8
    sheet = Image.new('RGB', (cols * (w + 4) + 4, -(-n // cols) * (h + 4) + 4), (60, 60, 90))
    for k in range(n):
        im = Image.new('RGB', (w, h))
        px = im.load()
        for y in range(h):
            v = int.from_bytes(data[k * 60 + 3 * y:k * 60 + 3 * y + 3], 'big')
            for x in range(w):
                px[x, y] = (255, 255, 255) if not v >> (23 - x) & 1 else (0, 0, 0)
        sheet.paste(im, (4 + (k % cols) * (w + 4), 4 + (k // cols) * (h + 4)))
    return sheet, n


def hexdata_image(data, palette_bmp, width=20):
    h = len(data) // width
    im = Image.frombytes('P', (width, h), data[:width * h])
    if palette_bmp:
        im.putpalette(Image.open(palette_bmp).getpalette())
    else:
        im.putpalette([v for i in range(256) for v in (i, (i * 7) & 255, (i * 13) & 255)])
    return im


def main(game, out):
    rows = []

    def save(sub, name, img, fmt, note=''):
        os.makedirs(os.path.join(out, sub), exist_ok=True)
        rel = os.path.join(sub, name + '.png')
        if img is not None:
            img.save(os.path.join(out, rel))
        rows.append((rel if img is not None else '-', name, '%dx%d' % img.size if img else '-', fmt, note))

    for f in sorted(glob.glob(os.path.join(game, '*.[Bb][Mm][Pp]'))):
        im = Image.open(f)
        save('bmp', os.path.splitext(os.path.basename(f))[0], im, 'BMP %s' % im.mode)
    for exe in ('San3.exe', 'San3_Launcher.exe'):
        path = os.path.join(game, exe)
        if os.path.exists(path):
            for kind, name, img, note in pe_images(path):
                save('exe', '%s_%s_%s' % (exe[:-4], kind, name), img, 'PE ' + kind, note)
    hlp = os.path.join(game, 'SAN3.HLP')
    if os.path.exists(hlp):
        files = hlp_files(open(hlp, 'rb').read())
        bms = sorted((k for k in files if k.startswith('|bm')), key=lambda k: int(k[3:]))
        for k in bms:
            for i, img, note in shg_pictures(files[k]):
                save('hlp', '%s_%d' % (k[1:], i), img, 'HLP SHG', note)
    p = os.path.join(game, 'HEXMASK.S3')
    if os.path.exists(p):
        sheet, n = hexmask_sheet(open(p, 'rb').read())
        save('s3', 'HEXMASK', sheet, 'S3 1bpp masks', '%d masks of 24x20' % n)
    p = os.path.join(game, 'HEXDATA.S3')
    if os.path.exists(p):
        pal = os.path.join(game, 'STDPAL.BMP')
        im = hexdata_image(open(p, 'rb').read(), pal if os.path.exists(pal) else None)
        save('s3', 'HEXDATA', im.resize((im.width * 4, im.height), Image.NEAREST), 'S3 terrain codes',
             'best effort: 20 bytes a row guessed, STDPAL palette, x4 wide; map data, not a picture')
    if shutil.which('ffmpeg'):
        for f in sorted(glob.glob(os.path.join(game, '*.[Aa][Vv][Ii]'))):
            stem = os.path.splitext(os.path.basename(f))[0]
            os.makedirs(os.path.join(out, 'avi'), exist_ok=True)
            subprocess.run(['ffmpeg', '-v', 'error', '-y', '-i', f, '-vf', 'fps=1',
                            os.path.join(out, 'avi', stem + '_%03d.png')], check=False)
            for g in sorted(glob.glob(os.path.join(out, 'avi', stem + '_*.png'))):
                rows.append((os.path.relpath(g, out), os.path.basename(g)[:-4],
                             '%dx%d' % Image.open(g).size, 'AVI frame', '1 fps'))
    with open(os.path.join(out, 'index.tsv'), 'w', encoding='utf-8') as fh:
        fh.write('png\tname\tsize\tformat\tnote\n')
        for r in rows:
            fh.write('\t'.join(r) + '\n')
    bad = [r for r in rows if r[0] == '-']
    print('%d images, %d undecoded' % (len(rows) - len(bad), len(bad)))
    for r in bad:
        print('  undecoded:', r[1], r[4])


if __name__ == '__main__':
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    main(sys.argv[1], sys.argv[2])
