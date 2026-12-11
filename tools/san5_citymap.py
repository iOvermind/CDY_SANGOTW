"""The city names drawn on the strategy map of 三國志Ⅴ with PK (Steam San5WPK), in Traditional Chinese, every
one drawn again in 通格像素黑體 (Tong Pixel Sans 14, SIL OFL 1.1; tools/map_lettering.py), like San4's and
San6's (user's choice 2026-12-11).

The map is in two pictures, the same 800x592 picture, each in 50 column strips 16 px wide:
- MAP256.S5, 8 bits a pixel, strip after strip, 16 bytes a row; four season palettes (PAL256.S5) share
  the indices. Face 74, 77, 92; ring 130, 133, 123, 244; a shadow down and left of the ring, 244.
- MAINMAP.S5, 16 colours: in each strip plane 0..3 one after another, 2 bytes a row. Face 15, ring 8,
  shadow 8.
The old glyphs are at most 13 rows tall. 47 names, one per city, as tools/data/san5_names.tsv: 代県 -> 代縣,
晋陽 -> 晉陽, 下弁 -> 下辨, 寿春 -> 壽春, 呉 -> 吳, 会稽 -> 會稽, 予章 -> 豫章.

  python3 -I tools/san5_citymap.py <San5WPK dir> <out dir>   writes <out>/san5cht/MAP256.S5, MAINMAP.S5
"""
import os, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import map_lettering as ML

W, H = 800, 592
# (name, column where the old ink starts, row below its bottom row)
LABELS = [('西涼', 57, 73), ('代縣', 481, 90), ('北平', 601, 97), ('襄平', 753, 121), ('晉陽', 409, 130),
          ('南皮', 580, 170), ('安定', 209, 178), ('平原', 537, 195), ('天水', 105, 201), ('鄴', 473, 212),
          ('北海', 665, 242), ('下辨', 90, 249), ('漢中', 185, 257), ('弘農', 321, 257), ('濮陽', 585, 257),
          ('洛陽', 377, 261), ('長安', 265, 262), ('許昌', 425, 289), ('陳留', 489, 289), ('徐州', 617, 305),
          ('宛', 393, 315), ('譙', 529, 321), ('梓潼', 113, 329), ('上庸', 281, 329), ('新野', 353, 337),
          ('汝南', 457, 353), ('壽春', 553, 353), ('下邳', 682, 353), ('成都', 57, 365), ('襄陽', 393, 373),
          ('建業', 649, 404), ('江州', 105, 417), ('永安', 225, 417), ('廬江', 537, 417), ('吳', 737, 418),
          ('江陵', 393, 425), ('江夏', 457, 433), ('武陵', 346, 449), ('會稽', 713, 481), ('鄱陽', 544, 481),
          ('長沙', 401, 489), ('豫章', 513, 497), ('建寧', 25, 505), ('零陵', 345, 529), ('廬陵', 481, 553),
          ('桂陽', 385, 561), ('雲南', 9, 578)]
MAP256 = ML.Scheme((74, 77, 92), (130, 133, 123, 244), (244,))
MAINMAP = ML.Scheme((15,), (8,), (8,))


def map256(data):
    d = bytearray(data)
    at = lambda x, y: (x // 16 * H + y) * 16 + x % 16
    get = lambda x, y: d[at(x, y)] if 0 <= x < W and 0 <= y < H else None

    def put(x, y, v):
        d[at(x, y)] = v
    return d, get, put


def mainmap(data):
    d = bytearray(data)

    def get(x, y):
        if not (0 <= x < W and 0 <= y < H):
            return None
        o, bit = x // 16 * 4736 + 2 * y + x % 16 // 8, 7 - x % 8
        return sum((d[o + k * 1184] >> bit & 1) << k for k in range(4))

    def put(x, y, v):
        o, bit = x // 16 * 4736 + 2 * y + x % 16 // 8, 7 - x % 8
        for k in range(4):
            d[o + k * 1184] = d[o + k * 1184] & ~(1 << bit) | (v >> k & 1) << bit
    return d, get, put


def build(game, out):
    glyphs = ML.font()
    os.makedirs(os.path.join(out, 'san5cht'), exist_ok=True)
    boxes = None
    for name, open_, scheme in (('MAP256.S5', map256, MAP256), ('MAINMAP.S5', mainmap, MAINMAP)):
        data = open(os.path.join(game, name), 'rb').read()
        d, get, put = open_(data)
        assert len(d) == {'MAP256.S5': W * H, 'MAINMAP.S5': W * H // 2}[name]
        # the names measured on MAP256, whose face colours the terrain does not use, serve MAINMAP too
        boxes = ML.letter(get, put, LABELS, lambda lab: scheme, glyphs, shadow=1, most=13, boxes=boxes)
        open(os.path.join(out, 'san5cht', name), 'wb').write(d)


if __name__ == '__main__':
    game, out = sys.argv[1:3]
    build(game, out)
    print(f'city names -> {out}/san5cht/MAP256.S5, MAINMAP.S5', file=sys.stderr)
