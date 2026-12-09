"""setup.S6, the title screen, with its subtitle パワーアップキット redrawn as 威力加強版.

setup.S6 is a plain Windows BMP: 1008x720, 8 bits per pixel, 256-colour palette, bottom-up rows.
The 三國志Ⅵ logo above already reads 國 and stays. The subtitle sits alone on black (x 329-666,
y 472-567), so it is erased to the background index and drawn again in the same build-up as the
original lettering: an olive face with a grainy yellow-green dither, a 1px dark outline, a gold rim
lit from the top left, and a brown extrusion below; under it a straight bar in the same style (the
original bar zigzags between the katakana). Every pixel is mapped to the nearest colour among those
the original subtitle uses, so the palette, header and file size stay byte for byte and only pixels
inside the subtitle box change. Text and font come from tools/data/image_tc.tsv.

  python3 -I tools/title_image.py <steam dir> <out dir>   writes <out>/setup.S6 and preview PNGs
Run with the repo's .venv (Pillow)."""
import csv, glob, os, random, struct, sys
from PIL import Image, ImageDraw, ImageFilter, ImageFont

DATA = os.path.join(os.path.dirname(__file__), 'data', 'image_tc.tsv')
NAME = 'setup.S6'
BOX = (322, 462, 674, 572)       # erased and redrawn; the original subtitle spans x 329-666, y 472-567
BLACK = 16                       # background index
EM, TOP, PITCH = 62, 466, 66     # glyph em (px), em top, advance; centred on the original's centre
BOLD = 0.75                      # extra stroke (px): the original letters are about 10px thick
CX = (329 + 667) / 2
BAR = (334, 544, 662, 553)       # bar face, x0 y0 x1 y1 inclusive
EXTRUDE = 7                      # depth of the brown extrusion under each face
SS = 4                           # supersampling for the glyph outlines
SEED = 6

# Colours sampled from the original lettering (all are in its palette).
DARK = (24, 16, 8)
RIM_HI, RIM_LEFT, RIM_OUT = (247, 239, 107), (214, 181, 57), (173, 123, 49)
EXT_DARK, EXT_TOP, EXT_BOTTOM, EXT_EDGE = (15, 23, 15), (110, 74, 32), (66, 49, 24), (41, 33, 16)
GREEN = (181, 222, 82)  # the dither colour in the face
FACE = {'glyph': ((181, 181, 165), (150, 140, 122), 0.55),   # (grey at top, grey at bottom, green share at top)
        'bar': ((140, 132, 74), (132, 115, 90), 0.0)}

FONT_DIRS = ('/System/Library/Fonts', '/System/Library/Fonts/Supplemental', '/Library/Fonts',
             os.path.expanduser('~/Library/Fonts'), '/System/Library/AssetsV2/com_apple_MobileAsset_Font*/*/AssetData')


def row():
    with open(DATA, encoding='utf-8') as f:
        rows = [r for r in csv.DictReader(f, delimiter='\t') if r['file'] == NAME]
    assert len(rows) == 1, f'{NAME}: want one row in {DATA}'
    return rows[0]


def font(r, size):
    """The face named in the data row, found by file name and then by (family, style)."""
    for d in FONT_DIRS:
        for path in glob.glob(os.path.join(d, r['font_file'])):
            for i in range(32):
                try:
                    f = ImageFont.truetype(path, size, index=i)
                except OSError:
                    break
                if f.getname() == (r['font_family'], r['font_style']):
                    return f
    sys.exit(f"font {r['font_family']} {r['font_style']} ({r['font_file']}) not found; on macOS download it in Font Book")


def bmp_layout(data):
    assert data[:2] == b'BM'
    off, = struct.unpack_from('<I', data, 10)
    _, w, h, _, bpp = struct.unpack_from('<IiiHH', data, 14)
    assert (w, h, bpp) == (1008, 720, 8), (w, h, bpp)
    return off, w, h


def glyph_mask(r, size):
    """Face mask of the subtitle text over the whole image, as an L image (0/255)."""
    f = font(r, EM * SS)
    text = r['tc']
    big = Image.new('L', (size[0] * SS, size[1] * SS), 0)
    d = ImageDraw.Draw(big)
    x0 = CX - (EM + PITCH * (len(text) - 1)) / 2
    for k, c in enumerate(text):
        # centre each glyph's ink in its em cell: brush faces sit unevenly in the em
        l, t, rr, b = f.getbbox(c)
        cx, cy = x0 + k * PITCH + EM / 2, TOP + EM / 2
        d.text((cx * SS - (l + rr) / 2, cy * SS - (t + b) / 2), c, font=f, fill=255,
               stroke_width=round(BOLD * SS), stroke_fill=255)
    return big.resize(size, Image.BOX).point(lambda v: 255 if v >= 128 else 0)


def dilate(m, r):
    for _ in range(r):
        m = m.filter(ImageFilter.MaxFilter(3))
    return m


def draw(mask, bar):
    """RGB rendering of the subtitle on black, inside BOX."""
    x0, y0, x1, y1 = BOX
    rnd = random.Random(SEED)
    face = Image.new('L', mask.size, 0)
    face.paste(mask)
    face.paste(255, (bar[0], bar[1], bar[2] + 1, bar[3] + 1))
    F, D1, D2, D3 = (m.load() for m in (face, dilate(face, 1), dilate(face, 2), dilate(face, 3)))
    G = mask.load()
    # counters (background enclosed by a glyph) get only the dark outline and a short shadow, so the
    # small openings of 威 and 強 stay open
    outside = dilate(face, 1).point(lambda v: 255 - v)
    ImageDraw.floodfill(outside, (x0, y0), 128)
    O = outside.load()
    out = Image.new('RGB', mask.size, (0, 0, 0))
    q = out.load()
    ys = [y for y in range(y0, y1) for x in range(x0, x1) if G[x, y]]
    gy0, gy1 = min(ys), max(ys)

    def lerp(a, b, t):
        return tuple(a[i] + (b[i] - a[i]) * t for i in range(3))

    for y in range(y0, y1):
        for x in range(x0, x1):
            if F[x, y]:
                kind = 'glyph' if G[x, y] else 'bar'
                top, bottom, green = FACE[kind]
                t = (y - gy0) / (gy1 - gy0) if kind == 'glyph' else (y - bar[1]) / (bar[3] - bar[1])
                t = min(max(t, 0), 1)
                c = GREEN if rnd.random() < green * (1 - t) + 0.08 * (kind == 'glyph') else lerp(top, bottom, t)
                c = tuple(v + rnd.uniform(-9, 9) for v in c)
            elif D1[x, y]:
                c = DARK
            else:
                # depth below the nearest outlined face straight above
                depth = next((d for d in range(1, EXTRUDE + 1) if y - d >= 0 and D1[x, y - d]), 0)
                if O[x, y] != 128:
                    if not 0 < depth <= 2:
                        continue
                    q[x, y] = EXT_DARK
                    continue
                lit = any(F[x + dx, y + dy] for dx in range(0, 4) for dy in range(1, 4) if x + dx < x1 and y + dy < y1)
                if D3[x, y] and lit and not depth:
                    if not D2[x, y]:
                        c = RIM_OUT
                    elif any(F[x, y + dy] for dy in (1, 2, 3) if y + dy < y1):
                        c = RIM_HI     # top edge
                    else:
                        c = RIM_LEFT   # left edge
                elif depth:
                    if depth <= 2:
                        c = EXT_DARK
                    elif depth == EXTRUDE:
                        c = EXT_EDGE
                    else:
                        c = lerp(EXT_TOP, EXT_BOTTOM, (depth - 3) / (EXTRUDE - 3))
                        c = tuple(v + rnd.uniform(-8, 8) for v in c)
                else:
                    continue
            q[x, y] = tuple(int(round(v)) for v in c)
    return out


def build(steam, out):
    r = row()
    src = os.path.join(steam, NAME)
    data = open(src, 'rb').read()
    off, w, h = bmp_layout(data)
    orig = Image.open(src)
    assert orig.mode == 'P'
    pal = orig.getpalette()[:768]
    colours = [tuple(pal[3 * i:3 * i + 3]) for i in range(256)]
    po = orig.load()
    x0, y0, x1, y1 = BOX
    used = sorted({po[x, y] for y in range(y0, y1) for x in range(x0, x1)})
    # nothing but the subtitle and black may sit in the box, or erasing it would cut into other art
    edge = [po[x, y] for x in range(x0, x1) for y in (y0, y1 - 1)] + [po[x, y] for y in range(y0, y1) for x in (x0, x1 - 1)]
    assert set(edge) == {BLACK}, 'subtitle box edge is not all background'

    mask = glyph_mask(r, (w, h))
    gb = mask.getbbox()
    assert gb and gb[0] > x0 + 4 and gb[2] < x1 - 4 and gb[1] > y0 + 4 and gb[3] < BAR[1] - 6, f'glyphs outside the box: {gb}'
    art = draw(mask, BAR)

    near = {}

    def index(c):
        if c not in near:
            near[c] = min(used, key=lambda i: sum((colours[i][k] - c[k]) ** 2 for k in range(3)))
        return near[c]

    new = orig.copy()
    pn, pa = new.load(), art.load()
    for y in range(y0, y1):
        for x in range(x0, x1):
            c = pa[x, y]
            pn[x, y] = BLACK if c == (0, 0, 0) else index(c)

    # write the pixels back into the original file bytes: header and palette untouched
    stride = (w + 3) & ~3
    body = bytearray(data)
    for y in range(y0, y1):
        o = off + (h - 1 - y) * stride
        body[o + x0:o + x1] = bytes(pn[x, y] for x in range(x0, x1))
    assert len(body) == len(data) and body[:off] == data[:off]
    os.makedirs(out, exist_ok=True)
    with open(os.path.join(out, NAME), 'wb') as f:
        f.write(body)
    check = Image.open(os.path.join(out, NAME))
    assert check.getpalette() == orig.getpalette() and check.size == orig.size

    orig.convert('RGB').save(os.path.join(out, 'setup_before.png'))
    check.convert('RGB').save(os.path.join(out, 'setup_after.png'))
    crop = (x0 - 8, y0 - 8, x1 + 8, y1 + 8)
    a, b = orig.convert('RGB').crop(crop), check.convert('RGB').crop(crop)
    sheet = Image.new('RGB', (a.width, a.height * 2 + 4), (255, 255, 255))
    sheet.paste(a, (0, 0))
    sheet.paste(b, (0, a.height + 4))
    sheet.resize((sheet.width * 3, sheet.height * 3), Image.NEAREST).save(os.path.join(out, 'setup_subtitle_3x.png'))
    print(f"{NAME}: {r['jp']} -> {r['tc']} ({r['font_family']} {r['font_style']}) -> {out}", file=sys.stderr)


if __name__ == '__main__':
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    build(*sys.argv[1:3])
