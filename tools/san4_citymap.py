"""The city names drawn on the maps of 三國志Ⅳ with PK (Steam San4WPK), in Traditional Chinese.

Both pictures letter a name as a face of 1 px strokes ringed (8 around) by a dark colour, on the terrain:
- MAINCG.S4 (one LS11 part), the main map's 16x16 tiles, 128 bytes each, plane after plane, 2 bytes a row
  (img_san4.plane_tile()); tiles 477-507 are one character each: face colours 2 and 10, ring 0 and 8.
  呉 -> 吳, 寿 -> 壽, 会 -> 會.
- MMAP.S4, the 256-colour map (1536x1280, one byte a pixel, uncompressed): each city's name under it, on a
  16 px pitch; face colour 31 (some 45, 47, 180, 189), ring 50 and 16 (some 245).
  代県 -> 代縣, 晋陽 -> 晉陽, 寿春 -> 壽春, 呉 -> 吳, 会稽 -> 會稽, 下弁 -> 下辨 (as tools/data/san4_names.tsv),
  every glyph of these names drawn again.
Each new glyph takes the box (place and size) of the old one, but 壽 is a row taller (13, for its strokes)
and keeps the old bottom (on the map it then lines up with 春 beside it). The
face and ring colours follow no rule of place or direction (they look painted), so a new pixel keeps the
old colour where it falls on the old face or ring, and elsewhere takes the picture's colours in the old
glyphs' proportions from a fixed hash of the place. Where the old glyph was and the new one is not, the
terrain is filled in from its neighbours.

Every new glyph is 儷黑 Pro (FONT; one face for the whole set), fitted by tools/glyph_fit.py.

  python3 -I tools/san4_citymap.py <San4WPK dir> <out dir>   writes <out>/san4cht/MAINCG.S4, MMAP.S4
Run with the repo's .venv (Pillow)."""
import glob, os, sys, zlib
from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import glyph_fit, img_san4, ls11, san4_graph

# MAINCG tile -> (char, box x y w h in the tile)
TILES = {493: ('吳', (3, 2, 9, 11)), 494: ('壽', (1, 1, 12, 13)), 496: ('會', (1, 2, 14, 12))}
TILE_FACE, TILE_RING = (2, 10), (0, 8)
# MMAP: each changed name is drawn again whole, so no name mixes two faces: (name, x and top of its first
# glyph's box, the boxes' height); its glyphs are 14 px wide on a 16 px pitch, the box the union of the old ones'
LABELS = [('代縣', 609, 225, 13), ('晉陽', 625, 418, 12), ('壽春', 913, 769, 13), ('吳', 1169, 994, 12),
          ('會稽', 1073, 1090, 12), ('下辨', 161, 770, 12)]
MAP = [(c, (x + 16 * i, y, 14, h)) for name, x, y, h in LABELS for i, c in enumerate(name)]
MAP_W = 1536
MAP_FACE, MAP_RING = (31, 45, 47, 180, 189), (50, 16, 245)

# every name in one face, fitted (tools/glyph_fit.py): 儷黑 Pro like San6's (user's choice 2026-12-11)
FONT = os.environ.get('SAN4_CITY_FONT', 'LiHeiPro.ttf')
# pixel fonts, drawn as they are (not fitted): file name -> dots a side of the em square. Each is rendered
# with a dot 20 px wide and sampled at the dots' centres; its em square is centred on the old glyph's box
# (the ink is not: a long stroke on one side, like 會's 人, would push the body off centre).
PIXEL = {'DottedSongtiSquareRegular.otf': 13,   # 點點像素體 方形 (GPL-2.0, from 文泉驛點陣宋體 12 px)
         'ChangBanDianSong-12.ttf': 12,         # 長坂點宋 12 (SIL OFL 1.1, from KHドット道玄坂12)
         'Cubic_11.ttf': 12,                    # 俐方體 11 號 (SIL OFL 1.1, from M+ gothic 12r)
         'BoutiqueBitmap9x9_1.93.ttf': 10,      # 精品點陣體 9x9 (SIL OFL 1.1)
         'BoutiqueBitmap9x9_Bold_1.93.ttf': 10,
         'ChillBitmap_16px.ttf': 16,            # 寒蟬點陣體 16 px (SIL OFL 1.1)
         'fusion-poke-pixel-normal-zh_tw.ttf': 13,   # 融合口袋像素字體 (SIL OFL 1.1, from 縫合像素字體)
         'fusion-poke-pixel-narrow-zh_tw.ttf': 13}
DOT = 20
N8 = [(dx, dy) for dy in (-1, 0, 1) for dx in (-1, 0, 1) if dx or dy]


def tong(folder, chars):
    """Tong Pixel Sans (通格像素黑體, SIL OFL 1.1) glyph sources: glyphs/TC/<page>xx.txt, a block per character,
    13x13 dots at x 1-13 of a 14x14 cell; an alias line (U+XXXX c = U+YYYY.SC) points to another group."""
    out = {}
    for ch in chars:
        cp, group = ord(ch), 'TC'
        while True:
            lines = open(os.path.join(folder, group, '%Xxx.txt' % (cp >> 8)), encoding='utf-8').read().split('\n')
            i = next(k for k, l in enumerate(lines) if l.startswith('U+%04X ' % cp))
            if ' = U+' not in lines[i]:
                break
            group = lines[i].split(' = U+')[1].split('.')[1]
        rows = lines[i + 2:i + 15]
        out[ch] = {(x + 1, y) for y, r in enumerate(rows) for x, c in enumerate(r) if c == '#'}
    return out


def pixel(ch, font, em):
    """The dots of ch: {(column, row)} of the em square."""
    if isinstance(font, dict):
        return font[ch]
    im = Image.new('L', ((em + 2) * DOT, (em + 2) * DOT), 0)
    ImageDraw.Draw(im).text((0, 0), ch, fill=255, font=font)
    return {(i, j) for j in range(em + 2) for i in range(em + 2) if im.getpixel((i * DOT + DOT // 2, j * DOT + DOT // 2)) > 128}


def glyph(ch, box, font):
    """The face's points, in the picture."""
    bx, by, w, h = box
    font, em, top, rows = font
    if em:
        dots = pixel(ch, font, em)
        ox, oy = bx + (w - em) // 2, by + (h - rows) // 2 - top
        return {(ox + x, oy + y) for x, y in dots}
    ink = glyph_fit.small(ch, font, glyph_fit.fit(ch, font, (w, h), square=True), (w, h))[0]
    return {(bx + x, by + y) for x, y in ink}


def pick(colours, shares, x, y):
    """A colour by a fixed hash of the place, in the given proportions."""
    r = zlib.crc32(b'%d,%d' % (x, y)) / 2 ** 32
    for c, s in zip(colours, shares):
        if r < s:
            return c
        r -= s
    return colours[-1]


def redraw(get, put, area, face, FACE, RING, shares):
    """Replace the face and ring inside area (x0, y0, x1, y1 exclusive) by face and its ring."""
    x0, y0, x1, y1 = area
    inside = lambda p: x0 <= p[0] < x1 and y0 <= p[1] < y1
    ring = {(x + dx, y + dy) for x, y in face for dx, dy in N8} - face
    ring = {p for p in ring if inside(p)}
    gone = {(x, y) for y in range(y0, y1) for x in range(x0, x1) if get(x, y) in FACE + RING} - face - ring
    while gone:                                   # terrain from the terrain around it
        done = {}
        for x, y in gone:
            near = [get(x + dx, y + dy) for dx, dy in N8 if inside((x + dx, y + dy))
                    and (x + dx, y + dy) not in gone and get(x + dx, y + dy) not in FACE + RING]
            if near:
                done[x, y] = max(sorted(set(near)), key=near.count)
        if not done:                              # walled in by the new glyph
            done = {p: RING[0] for p in gone}
        for (x, y), v in done.items():
            put(x, y, v)
        gone -= set(done)
    for x, y in ring:
        put(x, y, get(x, y) if get(x, y) in RING else pick(RING, shares[1], x, y))
    for x, y in face:
        put(x, y, get(x, y) if get(x, y) in FACE else pick(FACE, shares[0], x, y))


def shares(values, FACE, RING):
    """The proportions of each face and of each ring colour among values."""
    out = []
    for cs in (FACE, RING):
        n = [values.count(c) for c in cs]
        out.append([k / sum(n) for k in n])
    return out


def tile_bytes(px):
    out = bytearray(128)
    for pl in range(4):
        for y in range(16):
            v = sum(1 << (15 - x) for x in range(16) if px[y * 16 + x] >> pl & 1)
            out[pl * 32 + 2 * y], out[pl * 32 + 2 * y + 1] = v >> 8, v & 0xff
    return bytes(out)


def maincg(game, font):
    data = open(os.path.join(game, 'MAINCG.S4'), 'rb').read()
    (part,) = ls11.unpack(data)
    d = bytearray(part)
    sh = shares(list(b''.join(img_san4.plane_tile(d[i * 128:(i + 1) * 128]) for i in range(477, 508))),
                TILE_FACE, TILE_RING)
    for i, (ch, box) in TILES.items():
        px = bytearray(img_san4.plane_tile(d[i * 128:(i + 1) * 128]))

        def put(x, y, v):
            px[y * 16 + x] = v
        redraw(lambda x, y: px[y * 16 + x], put, (0, 0, 16, 16), glyph(ch, box, font), TILE_FACE, TILE_RING, sh)
        d[i * 128:(i + 1) * 128] = tile_bytes(px)
    packed = ls11.pack([bytes(d)], data[0x10:0x110])
    assert list(ls11.unpack(packed)) == [bytes(d)]
    return packed


def mmap(game, font):
    d = bytearray(open(os.path.join(game, 'MMAP.S4'), 'rb').read())
    get = lambda x, y: d[y * MAP_W + x]

    def put(x, y, v):
        d[y * MAP_W + x] = v
    areas = [(bx - 1, by - 1, bx + w + 1, by + h + 1) for _, (bx, by, w, h) in MAP]
    sh = shares([get(x, y) for x0, y0, x1, y1 in areas for y in range(y0, y1) for x in range(x0, x1)],
                MAP_FACE, MAP_RING)
    for (ch, box), (x0, y0, x1, y1) in zip(MAP, areas):
        face = glyph(ch, box, font)                # a pixel font's glyph can be larger than the old box
        area = (min([x0] + [x - 1 for x, _ in face]), min([y0] + [y - 1 for _, y in face]),
                max([x1] + [x + 2 for x, _ in face]), max([y1] + [y + 2 for _, y in face]))
        redraw(get, put, area, face, MAP_FACE, MAP_RING, sh)
    return bytes(d)


def build(game, out):
    name, _, index = FONT.partition('#')
    path = name if os.path.exists(name) else next(
        (h for d in san4_graph.FONT_DIRS for h in glob.glob(os.path.join(d, name))), None)
    if not path:
        sys.exit(f'{name} not found')
    em = 14 if os.path.isdir(path) else PIXEL.get(os.path.basename(path))   # a folder: Tong Pixel Sans glyphs
    if em:
        chars = [c for c, _ in TILES.values()] + [c for c, _ in MAP]
        face = tong(path, chars) if os.path.isdir(path) else ImageFont.truetype(path, em * DOT, index=int(index or 0))
        ys = [y for c in chars for _, y in pixel(c, face, em)]
        f = (face, em, min(ys), max(ys) - min(ys) + 1)     # the set's first row and its height in dots
    else:
        f = (ImageFont.truetype(path, 15 * glyph_fit.K, index=int(index or 0)), 0, 0, 0)
    os.makedirs(os.path.join(out, 'san4cht'), exist_ok=True)
    open(os.path.join(out, 'san4cht', 'MAINCG.S4'), 'wb').write(maincg(game, f))
    open(os.path.join(out, 'san4cht', 'MMAP.S4'), 'wb').write(mmap(game, f))


if __name__ == '__main__':
    game, out = sys.argv[1:3]
    build(game, out)
    print(f'city names -> {out}/san4cht/MAINCG.S4, MMAP.S4', file=sys.stderr)
