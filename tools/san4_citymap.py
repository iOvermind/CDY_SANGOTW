"""The city names drawn on the maps of 三國志Ⅳ with PK (Steam San4WPK), in Traditional Chinese, every one
drawn again in 通格像素黑體 (Tong Pixel Sans 14, SIL OFL 1.1; tools/map_lettering.py), so that the whole
set is one face (user's choice 2026-12-11).

- MMAP.S4, the 256-colour map (1536x1280, one byte a pixel, uncompressed): each city's name under its
  castle, 43 names (41 cities, and 安定 and 弘農, which San4 does not have as cities). Face colour 31 (some
  45, 47, 180, 189), ring 50, 183 and 16 (some 24, 245, 203); 下邳 and 江陵 mix other light colours into the
  face (49, 84, 96, 181, 188, 214). No shadow. The names as
  tools/data/san4_names.tsv: 代県 -> 代縣, 晋陽 -> 晉陽, 寿春 -> 壽春, 呉 -> 吳, 会稽 -> 會稽, 下弁 -> 下辨.
- MAINCG.S4 (one LS11 part), the main map's 16x16 tiles, 128 bytes each, plane after plane, 2 bytes a row
  (img_san4.plane_tile()); tiles 477-507 are one character each: face colours 2 and 10, ring 0 and 8.
  呉 -> 吳, 寿 -> 壽, 会 -> 會. A tile's glyph is centred across the old one and keeps its bottom row,
  inside the tile with room for the ring.

  python3 -I tools/san4_citymap.py <San4WPK dir> <out dir>   writes <out>/san4cht/MAINCG.S4, MMAP.S4
Run with the repo's .venv (Pillow)."""
import os, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import img_san4, ls11, map_lettering as ML

# MMAP: (name, column where the old ink starts, row below its bottom row)
LABELS = [('襄平', 1137, 190), ('代縣', 609, 238), ('北平', 833, 238), ('西涼', 145, 302), ('南皮', 865, 382),
          ('晉陽', 625, 430), ('平原', 770, 430), ('北海', 1025, 478), ('安定', 289, 510), ('鄴', 721, 510),
          ('天水', 65, 574), ('濮陽', 833, 590), ('徐州', 961, 590), ('陳留', 737, 654), ('下邳', 1041, 670),
          ('弘農', 481, 686), ('譙', 865, 686), ('洛陽', 625, 702), ('長安', 353, 718), ('許昌', 753, 734),
          ('下辨', 162, 782), ('宛', 497, 782), ('壽春', 913, 782), ('漢中', 305, 814), ('汝南', 737, 846),
          ('梓潼', 129, 862), ('上庸', 433, 878), ('新野', 577, 862), ('廬江', 865, 862), ('成都', 33, 910),
          ('建業', 1073, 926), ('永安', 225, 958), ('襄陽', 625, 958), ('江夏', 833, 974), ('吳', 1169, 1006),
          ('江陵', 576, 1038), ('江州', 145, 1070), ('柴桑', 833, 1086), ('會稽', 1073, 1102), ('武陵', 530, 1134),
          ('長沙', 753, 1150), ('零陵', 593, 1230), ('桂陽', 721, 1262)]
MAP_W = 1536
MAP = ML.Scheme((31, 45, 47, 180, 189), (50, 183, 16, 24, 245, 203))
MAP_B = ML.Scheme((31, 49, 84, 96, 180, 181, 188, 214), MAP.ring)   # 下邳, 江陵
# MAINCG tiles 477-507
TILES = '平代陽皮鄴陳洛農長定水涼邳州昌漢吳壽成會建新江永潼桑沙零武上宛'
TILE = ML.Scheme((2, 10), (0, 8))


def tile_bytes(px):
    out = bytearray(128)
    for pl in range(4):
        for y in range(16):
            v = sum(1 << (15 - x) for x in range(16) if px[y * 16 + x] >> pl & 1)
            out[pl * 32 + 2 * y], out[pl * 32 + 2 * y + 1] = v >> 8, v & 0xff
    return bytes(out)


def maincg(game, glyphs):
    data = open(os.path.join(game, 'MAINCG.S4'), 'rb').read()
    (part,) = ls11.unpack(data)
    d = bytearray(part)
    tiles = [bytearray(img_san4.plane_tile(d[i * 128:(i + 1) * 128])) for i in range(477, 508)]
    sh = ML.shares(list(b''.join(tiles)), TILE)
    for i, (ch, px) in enumerate(zip(TILES, tiles), 477):
        ink = [(k % 16, k // 16) for k, v in enumerate(px) if v in TILE.face]
        xs, ys = [x for x, _ in ink], [y for _, y in ink]
        sx = min(2, max(1, (min(xs) + max(xs) + 1 - ML.EM) // 2))
        sy = min(2, max(1, max(ys) + 1 - ML.EM))

        def put(x, y, v):
            px[y * 16 + x] = v
        ML.redraw(lambda x, y: px[y * 16 + x] if 0 <= x < 16 and 0 <= y < 16 else None, put, (0, 0, 16, 16),
                  {(sx + x, sy + y) for x, y in glyphs[ch]}, TILE, sh)
        d[i * 128:(i + 1) * 128] = tile_bytes(px)
    packed = ls11.pack([bytes(d)], data[0x10:0x110])
    assert list(ls11.unpack(packed)) == [bytes(d)]
    return packed


def mmap(game, glyphs):
    d = bytearray(open(os.path.join(game, 'MMAP.S4'), 'rb').read())

    def put(x, y, v):
        d[y * MAP_W + x] = v
    ML.letter(lambda x, y: d[y * MAP_W + x], put, LABELS,
              lambda lab: MAP_B if lab[0] in ('下邳', '江陵') else MAP, glyphs)
    return bytes(d)


def build(game, out):
    glyphs = ML.font()
    os.makedirs(os.path.join(out, 'san4cht'), exist_ok=True)
    open(os.path.join(out, 'san4cht', 'MAINCG.S4'), 'wb').write(maincg(game, glyphs))
    open(os.path.join(out, 'san4cht', 'MMAP.S4'), 'wb').write(mmap(game, glyphs))


if __name__ == '__main__':
    game, out = sys.argv[1:3]
    build(game, out)
    print(f'city names -> {out}/san4cht/MAINCG.S4, MMAP.S4', file=sys.stderr)
