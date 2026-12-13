"""The 「三國英雄列伝」 plate of 三國志Ⅳ with PK (Steam San4WPK) in Traditional Chinese: 三國英雄列傳, and the
機能 menu's 「edit」 label (part 10, 32x16 in 2 planes) as 編輯, drawn like the GRAPH.S4 labels (tools/san4_graph.py).
HEGRP.S4 (not LS11) holds the battle command labels in its first 0x2260 bytes; those that change are drawn
the same way and the file is written to san4cht/HEGRP.S4.

NEWGRP.S4 part 5 (112x24, 4 planes, uncompressed): the plate's lettering is hand-drawn, colour 0 on colour
14, in the paper rows 5-18 (the tallest glyph, 英, fills rows 5-17). All six characters are drawn again in
通格像素黑體 (Tong Pixel Sans 14, SIL OFL 1.1, tools/data/fonts/tong_pixel_sans), the face of the map city
names: 13x13 dots unscaled, rows 5-17 like the original, one per 16-px cell, the row centred across the
old lettering. NEWGRP is packed again with its own LS11 dictionary.

LOGO.S4 needs nothing: the game reads only its chunk 0 (the KOEI mark) and chunk 4 (the copyright lines);
chunks 1-3, 歴史シミュレーションゲーム among them, are never loaded (one reference to the file, reading
offset 0 for 0x510 bytes and 0x13C6 for 0xBB2).

  python3 -I tools/san4_plate.py <San4WPK dir> <out dir>   writes <out>/san4cht/NEWGRP.S4
Run with the repo's .venv (Pillow)."""
import os, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import img_san4, ls11, map_lettering, san4_graph

PLATE = (5, 112, 24)                          # NEWGRP part, width, height
PAPER_BOX = (5, 5, 107, 19)                   # the paper inside the frame (x0, y0, x1, y1 exclusive)
PAPER, INK = 14, 0
TEXT, TOP = '三國英雄列傳', 5


def plate(part):
    _, w, h = PLATE
    px = bytearray(img_san4.planar(part, w, h)[0])
    x0, y0, x1, y1 = PAPER_BOX
    old = [x for y in range(y0, y1) for x in range(x0, x1) if px[y * w + x] == INK]
    left = (min(old) + max(old) + 1 - (map_lettering.PITCH * (len(TEXT) - 1) + map_lettering.EM)) // 2
    for y in range(y0, y1):
        for x in range(x0, x1):
            px[y * w + x] = PAPER
    glyphs = map_lettering.font()
    for i, ch in enumerate(TEXT):
        for x, y in glyphs[ch]:
            px[(TOP + y) * w + left + map_lettering.PITCH * i + x] = INK
    return san4_graph.planar(px, w, h, 4)


def build(game, out):
    os.makedirs(os.path.join(out, 'san4cht'), exist_ok=True)
    data = open(os.path.join(game, 'NEWGRP.S4'), 'rb').read()
    parts = list(ls11.unpack(data))
    parts[PLATE[0]] = plate(parts[PLATE[0]])
    f = san4_graph.font()
    scale = san4_graph.fit_scale(f)
    for k, tc in san4_graph.NEWGRP_LABEL_TC.items():
        parts[k] = san4_graph.label(tc, f, scale)
    packed = ls11.pack(parts, data[0x10:0x110])
    assert list(ls11.unpack(packed)) == parts
    open(os.path.join(out, 'san4cht', 'NEWGRP.S4'), 'wb').write(packed)
    he = bytearray(open(os.path.join(game, 'HEGRP.S4'), 'rb').read())
    for k, tc in san4_graph.HEGRP_LABEL_TC.items():
        he[128 * k:128 * (k + 1)] = san4_graph.label(tc, f, scale)
    open(os.path.join(out, 'san4cht', 'HEGRP.S4'), 'wb').write(he)


if __name__ == '__main__':
    game, out = sys.argv[1:3]
    build(game, out)
    print(f'NEWGRP plate and labels, HEGRP battle labels -> {out}/san4cht/NEWGRP.S4, HEGRP.S4', file=sys.stderr)
