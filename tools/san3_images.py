"""San3 (三國志Ⅲ, Steam) pictures with Japanese text, redrawn in Traditional Chinese.

  python3 -I tools/san3_images.py <San3 game dir> <san3_dump.bin> <out dir> [preview dir]

- HEXINF.BMP (108x400, the battle information panel): headings 対, 総兵士数, 軍資金, 兵糧 on teal bars and
  the row labels 守, 攻 (総兵士数 is 總士兵數 as the official 三國志Ⅵ), all one-colour white 12 px bitmap text. Every label is erased to its background
  and drawn again from the 12 px bitmap strike of Apple LiGothic (one font for the whole panel), centred
  where the original was. Written to <out>/san3cht/HEXINF.BMP; the DLL serves it in place of the game's.
- San3.exe RT_BITMAP 1661-1664 (君主, 軍師, 太守, 放浪君主): brush labels, a gold face with a black shadow
  one pixel down and right on an olive panel. 放浪君主 becomes 流浪君主 (待辦 11), and the four are drawn
  in one brush font (行楷) so the group keeps one face. Written as <out>/bmp/NNNN.bmp plus
  <out>/bmp/bitmaps.rc for the DLL's resources.
Only text pixels change; palettes, sizes and the frames stay. Run with the repo's .venv (Pillow)."""
import glob, os, struct, sys
from PIL import Image, ImageDraw, ImageFont
sys.path.insert(0, os.path.dirname(__file__))
import rsrc

FONT_DIRS = ('/System/Library/Fonts', '/System/Library/Fonts/Supplemental', '/Library/Fonts',
             os.path.expanduser('~/Library/Fonts'), '/System/Library/AssetsV2/com_apple_MobileAsset_Font*/*/AssetData')
GOTHIC = ('AppleLiGothic-Medium.ttf', 'Apple LiGothic', 'Medium', 12)   # bitmap strike at 12 px
BRUSH = ('Xingkai.ttc', 'Xingkai TC', 'Bold', 16)
WHITE = 255
# HEXINF labels: (jp, tc, box x0, y0, x1, y1) where the original text lies; drawn centred in the box.
HEXINF = [('対', '對', 6, 129, 102, 146), ('総兵士数', '總士兵數', 6, 212, 102, 231), ('軍資金', '軍資金', 6, 273, 102, 292),
          ('兵糧', '軍糧', 6, 334, 102, 353)]
LABELS = {1661: '君主', 1662: '軍師', 1663: '太守', 1664: '流浪君主'}
FACE, SHADOW = 178, 1


def font(spec):
    file, family, style, px = spec
    for d in FONT_DIRS:
        for path in sorted(glob.glob(os.path.join(d, file))):
            for index in range(32 if path.endswith('.ttc') else 1):
                try:
                    f = ImageFont.truetype(path, px, index=index)
                except OSError:
                    break
                if f.getname() == (family, style):
                    return f
    sys.exit(f'font {family} {style} ({file}) not found; download it in Font Book')


def ink(text, f, threshold=None):
    """Set of (x, y) ink pixels from (0, 0), and the size. threshold None: the font's bitmap strike."""
    l, t, r, b = f.getbbox(text)
    im = Image.new('L', (r - l + 2, b - t + 2), 0)
    d = ImageDraw.Draw(im)
    if threshold is None:
        d.fontmode = '1'
    d.text((-l, -t), text, font=f, fill=255)
    px = im.load()
    if threshold is None:
        assert all(px[x, y] in (0, 255) for y in range(im.height) for x in range(im.width)), 'no bitmap strike'
    pts = {(x, y) for y in range(im.height) for x in range(im.width) if px[x, y] >= (threshold or 128)}
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    x0, y0 = min(xs), min(ys)
    return {(x - x0, y - y0) for x, y in pts}, (max(xs) - x0 + 1, max(ys) - y0 + 1)


def hexinf_rows(src):
    """The 守 and 攻 labels' boxes: white runs on the black rows, in the order they appear."""
    im = Image.open(src)
    px = im.load()
    heads = [(y0, y1) for _, _, _, y0, _, y1 in HEXINF]
    out, y = [], 0
    while y < 400:
        if not any(a <= y < b for a, b in heads) and any(px[x, y] == WHITE for x in range(6, 102)):
            y0 = y
            while y < 400 and any(px[x, y] == WHITE for x in range(6, 102)):
                y += 1
            xs = [x for yy in range(y0, y) for x in range(6, 102) if px[x, yy] == WHITE]
            out.append((min(xs), y0, max(xs) + 1, y))
        y += 1
    return out


def redraw_hexinf(src, out):
    """HEXINF.BMP with every label in LiGothic 12 px."""
    im = Image.open(src).copy()
    px = im.load()
    f = font(GOTHIC)
    rows = hexinf_rows(src)
    assert len(rows) == 8, rows
    jobs = [(tc, x0, y0, x1, y1, False) for _, tc, x0, y0, x1, y1 in HEXINF]
    jobs += [('守攻'[k % 2], x0, y0, x1, y1, True) for k, (x0, y0, x1, y1) in enumerate(rows)]
    for tc, x0, y0, x1, y1, left in jobs:
        text_px = [(x, y) for y in range(y0, y1) for x in range(x0, x1) if px[x, y] in (WHITE, 252)]
        counts = {}
        for y in range(y0, y1):
            for x in range(x0, x1):
                if px[x, y] not in (WHITE, 252):
                    counts[px[x, y]] = counts.get(px[x, y], 0) + 1
        bg = max(counts, key=counts.get)
        tx0, tx1 = min(x for x, _ in text_px), max(x for x, _ in text_px) + 1
        ty0, ty1 = min(y for _, y in text_px), max(y for _, y in text_px) + 1
        for x, y in text_px:
            px[x, y] = bg
        pts, (w, h) = ink(tc, f)
        ox = tx0 if left else round((tx0 + tx1 - w) / 2)
        oy = round((ty0 + ty1 - h) / 2)
        for x, y in pts:
            px[ox + x, oy + y] = WHITE
    raw = open(src, 'rb').read()
    off, = struct.unpack_from('<I', raw, 10)
    stride = (im.width + 3) & ~3
    body = b''.join(bytes(px[x, y] for x in range(im.width)).ljust(stride, b'\0') for y in range(im.height - 1, -1, -1))
    open(out, 'wb').write(raw[:off] + body + raw[off + len(body):])  # header and palette byte for byte
    return len(jobs)


def dib_pixels(b):
    hdr, w, h, _, bpp = struct.unpack_from('<IiiHH', b, 0)
    assert bpp == 8, bpp
    colors = struct.unpack_from('<I', b, 32)[0] or 256
    off, stride = hdr + 4 * colors, (w + 3) & ~3
    rows = [list(b[off + (h - 1 - y) * stride:off + (h - 1 - y) * stride + w]) for y in range(h)]
    return off, stride, w, h, rows, [tuple(b[hdr + 4 * i:hdr + 4 * i + 3][::-1]) for i in range(colors)]


def label(b, text, f):
    """The DIB b with its brush text replaced: face and shadow erased to the panel, text drawn again."""
    off, stride, w, h, rows, pal = dib_pixels(b)
    panel = max(set(v for r in rows[1:h - 2] for v in r[1:w - 2]),
                key=lambda c: sum(r.count(c) for r in rows[1:h - 2]))
    for y in range(1, h - 2):
        for x in range(1, w - 2):
            if rows[y][x] in (FACE, SHADOW):
                rows[y][x] = panel
    pts, (tw, th) = ink(text, f, threshold=150)
    per = tw / len(text)
    ox, oy = round((w - 3 - tw) / 2) + 1, round((h - 3 - th) / 2) + 1
    for x, y in pts:
        sx, sy = ox + x + 1, oy + y + 1
        if 1 <= sx < w - 2 and 1 <= sy < h - 2 and (ox + x, oy + y) not in pts:
            rows[sy][sx] = SHADOW
    for x, y in pts:
        if 1 <= ox + x < w - 2 and 1 <= oy + y < h - 2:
            rows[oy + y][ox + x] = FACE
    out = bytearray(b)
    for y in range(h):
        out[off + (h - 1 - y) * stride:off + (h - 1 - y) * stride + w] = bytes(rows[y])
    return bytes(out), per


def png(rows, pal, scale=4):
    h, w = len(rows), len(rows[0])
    im = Image.new('RGB', (w, h))
    im.putdata([pal[v] for r in rows for v in r])
    return im.resize((w * scale, h * scale), Image.NEAREST)


def main(game, dump, out, preview=None):
    os.makedirs(os.path.join(out, 'san3cht'), exist_ok=True)
    os.makedirs(os.path.join(out, 'bmp'), exist_ok=True)
    src = os.path.join(game, 'HEXINF.BMP')
    dst = os.path.join(out, 'san3cht', 'HEXINF.BMP')
    n = redraw_hexinf(src, dst)
    assert os.path.getsize(src) == os.path.getsize(dst)
    pe = rsrc.PE(open(dump, 'rb').read(), True)
    bitmaps = {n_: b for t, n_, _, b in pe.resources() if t == 2 and n_ in LABELS}
    f = font(BRUSH)
    rc, sheets = [], []
    for k, text in LABELS.items():
        new, _ = label(bitmaps[k], text, f)
        hdr = struct.unpack_from('<I', new, 0)[0]
        colors = struct.unpack_from('<I', new, 32)[0] or 256
        bfh = b'BM' + struct.pack('<IHHI', 14 + len(new), 0, 0, 14 + hdr + 4 * colors)
        open(os.path.join(out, 'bmp', f'{k}.bmp'), 'wb').write(bfh + new)
        rc.append(f'{k} BITMAP "{k}.bmp"')
        sheets.append((dib_pixels(bitmaps[k]), dib_pixels(new)))
    with open(os.path.join(out, 'bmp', 'bitmaps.rc'), 'w') as fh:
        fh.write('\n'.join(rc) + '\n')
    if preview:
        os.makedirs(preview, exist_ok=True)
        a, b = Image.open(src).convert('RGB'), Image.open(dst).convert('RGB')
        both = Image.new('RGB', (a.width * 2 + 8, a.height), 'white')
        both.paste(a, (0, 0))
        both.paste(b, (a.width + 8, 0))
        both.resize((both.width * 2, both.height * 2), Image.NEAREST).save(os.path.join(preview, 'san3_hexinf.png'))
        tiles = [(png(o[4], o[5]), png(n_[4], n_[5])) for o, n_ in sheets]
        W = max(t[0].width for t in tiles) * 2 + 24
        H = sum(t[0].height + 8 for t in tiles)
        sheet = Image.new('RGB', (W, H), 'white')
        y = 0
        for o, n_ in tiles:
            sheet.paste(o, (0, y))
            sheet.paste(n_, (W // 2 + 4, y))
            y += o.height + 8
        sheet.save(os.path.join(preview, 'san3_labels.png'))
    print(f'HEXINF.BMP: {n} labels; {len(LABELS)} brush labels -> {out}', file=sys.stderr)


if __name__ == '__main__':
    main(*sys.argv[1:])
