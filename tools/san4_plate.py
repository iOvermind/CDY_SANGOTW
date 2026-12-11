"""The 「三國英雄列伝」 plate of 三國志Ⅳ with PK (Steam San4WPK) in Traditional Chinese: 伝 -> 傳.

NEWGRP.S4 part 5 (112x24, 4 planes, uncompressed): the plate's lettering is hand-drawn, colour 0, 1 px
strokes on colour 14, 12-13 rows tall. A font fitted to 12 rows fills 傳's 專 solid, so 傳 is drawn the
same way: 伝's own 亻 is kept and 云 becomes a hand-drawn 專 as tall as 英 (rows 5-17). NEWGRP is packed
again with its own LS11 dictionary.

LOGO.S4 needs nothing: the game reads only its chunk 0 (the KOEI mark) and chunk 4 (the copyright lines);
chunks 1-3, 歴史シミュレーションゲーム among them, are never loaded (one reference to the file, reading
offset 0 for 0x510 bytes and 0x13C6 for 0xBB2).

  python3 -I tools/san4_plate.py <San4WPK dir> <out dir>   writes <out>/san4cht/NEWGRP.S4
Run with the repo's .venv (Pillow)."""
import os, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import img_san4, ls11, san4_graph

PLATE = (5, 112, 24)                          # NEWGRP part, width, height
ERASE = (93, 5, 103, 19)                      # 伝's 云 (x0, y0, x1, y1 exclusive); its 亻 is columns 88-92
PAPER, INK = 14, 0
ZHUAN = (94, 5, ["....#....",               # 專, drawn at (94, 5): 1 px gap to 亻's top
                 "#########",
                 "....#....",
                 ".#######.",
                 ".#..#..#.",
                 ".#######.",
                 ".#..#..#.",
                 ".#######.",
                 "..#...#..",
                 "#########",
                 ".#....#..",
                 "..#...#..",
                 "....###.."])


def plate(part):
    _, w, h = PLATE
    px = bytearray(img_san4.planar(part, w, h)[0])
    x0, y0, x1, y1 = ERASE
    for y in range(y0, y1):
        for x in range(x0, x1):
            px[y * w + x] = PAPER
    bx, by, rows = ZHUAN
    for y, row in enumerate(rows):
        for x, c in enumerate(row):
            if c == '#':
                px[(by + y) * w + bx + x] = INK
    return san4_graph.planar(px, w, h, 4)


def build(game, out):
    os.makedirs(os.path.join(out, 'san4cht'), exist_ok=True)
    data = open(os.path.join(game, 'NEWGRP.S4'), 'rb').read()
    parts = list(ls11.unpack(data))
    parts[PLATE[0]] = plate(parts[PLATE[0]])
    packed = ls11.pack(parts, data[0x10:0x110])
    assert list(ls11.unpack(packed)) == parts
    open(os.path.join(out, 'san4cht', 'NEWGRP.S4'), 'wb').write(packed)


if __name__ == '__main__':
    game, out = sys.argv[1:3]
    build(game, out)
    print(f'NEWGRP plate -> {out}/san4cht/NEWGRP.S4', file=sys.stderr)
