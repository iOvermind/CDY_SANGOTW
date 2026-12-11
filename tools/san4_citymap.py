"""The city names drawn on the maps of 三國志Ⅳ with PK (Steam San4WPK), in Traditional Chinese.

Both pictures letter a name as a face of 1 px strokes ringed (8 around) by a dark colour, on the terrain:
- MAINCG.S4 (one LS11 part), the main map's 16x16 tiles, 128 bytes each, plane after plane, 2 bytes a row
  (img_san4.plane_tile()); tiles 477-507 are one character each: face colours 2 and 10, ring 0 and 8.
  呉 -> 吳, 寿 -> 壽, 会 -> 會.
- MMAP.S4, the 256-colour map (1536x1280, one byte a pixel, uncompressed): each city's name under it, on a
  16 px pitch; face colour 31 (some 45, 47, 180, 189), ring 50 and 16 (some 245).
  代県 -> 代縣, 晋陽 -> 晉陽, 寿春 -> 壽春, 呉 -> 吳, 会稽 -> 會稽, 下弁 -> 下辨 (as tools/data/san4_names.tsv).
Each new glyph takes the box (place and size) of the old one, but 壽 is a row taller (13; in 12 rows of
1 px strokes it loses one) and keeps the old bottom (on the map it then lines up with 春 beside it). The
face and ring colours follow no rule of place or direction (they look painted), so a new pixel keeps the
old colour where it falls on the old face or ring, and elsewhere takes the picture's colours in the old
glyphs' proportions from a fixed hash of the place. Where the old glyph was and the new one is not, the
terrain is filled in from its neighbours.

吳 and 辨 are fitted (tools/glyph_fit.py, the font of tools/san4_graph.py); 壽, 會, 晉 and 縣 have too many
strokes for 12-13 rows of a fitted font (they run together), so they are drawn by hand like the old 1 px
strokes (HAND).

  python3 -I tools/san4_citymap.py <San4WPK dir> <out dir>   writes <out>/san4cht/MAINCG.S4, MMAP.S4
Run with the repo's .venv (Pillow)."""
import os, sys, zlib

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import glyph_fit, img_san4, ls11, san4_graph

# MAINCG tile -> (char, box x y w h in the tile)
TILES = {493: ('吳', (3, 2, 9, 11)), 494: ('壽12', (1, 1, 12, 13)), 496: ('會', (1, 2, 14, 12))}
TILE_FACE, TILE_RING = (2, 10), (0, 8)
# MMAP: (char, box x y w h on the map)
MAP = [('縣', (625, 225, 14, 13)), ('晉', (625, 418, 14, 12)), ('壽', (913, 769, 14, 13)),
       ('吳', (1169, 991, 12, 13)), ('會', (1073, 1090, 14, 12)), ('辨', (177, 770, 14, 12))]
MAP_W = 1536
MAP_FACE, MAP_RING = (31, 45, 47, 180, 189), (50, 16, 245)

HAND = {'壽': [".############.",
               "......#.......",
               "...########...",
               "..............",
               "##############",
               ".#..#####..#..",
               ".##...#...##..",
               "##############",
               "..........#...",
               ".####.#######.",
               ".#..#..#..#...",
               ".####...#.#...",
               "........###..."],
        '壽12': ["############",
                 ".....#......",
                 "..########..",
                 "............",
                 "############",
                 ".#.#####.#..",
                 ".##..#..##..",
                 "############",
                 ".........#..",
                 "####.#######",
                 "#..#..#..#..",
                 "####...#.#..",
                 ".......###.."],
        '會': ["......##......",                # 亼's 一 is the box's top: 12 rows have no room for both
               "...###..###...",
               "###........###",
               "..##########..",
               "..#.#.##.#.#..",
               "..##########..",
               "..............",
               "...########...",
               "...#......#...",
               "...########...",
               "...#......#...",
               "...########..."],
        '晉': [".############.",
               "....#.....#...",
               "...#..#..#..#.",
               "..#####.#####.",
               "..............",
               "##############",
               "..............",
               "...########...",
               "...#......#...",
               "...########...",
               "...#......#...",
               "...########..."],
        '縣': [".#####...#####",
               ".#...#.....#..",
               ".#####....#..#",
               ".#...#...####.",
               ".#####.....#..",
               ".#...#....#..#",
               ".#####..######",
               "#..........#..",
               "#######..#.#.#",
               "...#....#..#..",
               ".#.#.#.....#..",
               "#..#..#...##..",
               "..##.........."]}
N8 = [(dx, dy) for dy in (-1, 0, 1) for dx in (-1, 0, 1) if dx or dy]


def glyph(ch, box, font):
    """The face's points, in the picture."""
    bx, by, w, h = box
    if ch in HAND:
        rows = HAND[ch]
        assert len(rows) == h and all(len(r) == w for r in rows), ch
        return {(bx + x, by + y) for y, r in enumerate(rows) for x, c in enumerate(r) if c == '#'}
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
    for (ch, box), area in zip(MAP, areas):
        redraw(get, put, area, glyph(ch, box, font), MAP_FACE, MAP_RING, sh)
    return bytes(d)


def build(game, out):
    f = san4_graph.font()
    os.makedirs(os.path.join(out, 'san4cht'), exist_ok=True)
    open(os.path.join(out, 'san4cht', 'MAINCG.S4'), 'wb').write(maincg(game, f))
    open(os.path.join(out, 'san4cht', 'MMAP.S4'), 'wb').write(mmap(game, f))


if __name__ == '__main__':
    game, out = sys.argv[1:3]
    build(game, out)
    print(f'city names -> {out}/san4cht/MAINCG.S4, MMAP.S4', file=sys.stderr)
