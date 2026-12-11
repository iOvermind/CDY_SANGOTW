"""NPK pictures of 三國志Ⅳ with PK (Steam San4WPK) with their Japanese lettering in Traditional Chinese.

PACKGRP2.S4 chunk 0, the PK development panel (272x352): 開発 (tag and 開発力) -> 開發, 残資金 (four
identical buttons) -> 殘資金, 商業価値 -> 商業價值. Only those glyphs change:
- the tag and the two figures' names are a colour-10 face of 1 px strokes ringed by a light colour on a
  two-colour checker plate; the old glyph and its ring become plate again by the checker's parity;
- 殘資金 is a colour-8 face with a colour-15 light 1 px right and down, on plain colour 11.
The chunk is encoded again (encode()) into no more bytes than it had and padded with zeros, so every
other chunk stays where it was.

NPK (tools/img_san4.py npk()): a 0x30-byte header, then per row units of 4 pixels; a flag byte (LSB first)
covers 8 units: 0 is a literal (two bytes: planes 3|2 and 1|0 as nibbles), 1 is one byte c copying
(c & 31) + 1 units from ((c >> 5 & 3) + 1) units back, or as many rows up when c & 0x80.

  python3 -I tools/san4_pictures.py <San4WPK dir> <out dir>   writes <out>/san4cht/PACKGRP2.S4, pictures_preview.png
Run with the repo's .venv (Pillow)."""
import os, struct, sys
from PIL import Image

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import glyph_fit, img_san4, san4_graph

N8 = [(dx, dy) for dx in (-1, 0, 1) for dy in (-1, 0, 1) if dx or dy]
BOX = (13, 12)  # the panel's glyphs: 12 rows, 12-13 columns
# (char, old glyph's region with its ring x0 y0 x1 y1 (exclusive), face colour, ring colour, dx): the new
# glyph is centred in the region, then moved dx; the dx are the placements that encode into the chunk's room
RINGED = [('發', (34, 57, 49, 71), 10, 15, 0),
          ('發', (185, 53, 200, 67), 10, 14, 1),
          ('價', (192, 205, 207, 220), 10, 14, 0)]
# 殘資金: the old 残 (face, light and plate) and where the four buttons' copies start (their top-left x, y)
LIT = ('殘', (161, 89, 178, 103), 8, 15, 11)
LIT_AT = [(163, 90), (163, 166), (163, 242), (163, 318)]  # new glyph's top-left in each button
LIT_ROWS = [84, 160, 236, 312]  # the buttons' top rows (all four identical)


def encode(px, W, h):
    """NPK units for pixels px (W wide, a multiple of 4), each row parsed for the fewest bytes (a copy is
    1 byte for 1-32 units, a literal 2 bytes for one)."""
    w4 = W // 4
    units = [tuple(px[i:i + 4]) for i in range(0, W * h, 4)]
    items = []
    for y in range(h):
        row = y * w4
        copies = []  # per x: (longest run, code)
        for x in range(w4):
            i = row + x
            best = (0, None)
            for k in range(4):
                for rows in (False, True):
                    back = (k + 1) * (w4 if rows else 1)
                    if i - back < 0:
                        continue
                    n = 0
                    while n < 32 and x + n < w4 and units[i + n - back] == units[i + n]:
                        n += 1
                    if n > best[0]:
                        best = (n, (k << 5) | (0x80 if rows else 0))
            copies.append(best)
        cost = [0.0] * (w4 + 1)
        step = [None] * w4
        for x in range(w4 - 1, -1, -1):
            cost[x], step[x] = cost[x + 1] + 2.125, (0, 1)
            n, code = copies[x]
            for m in range(1, n + 1):
                if cost[x + m] + 1.125 < cost[x]:
                    cost[x], step[x] = cost[x + m] + 1.125, (1, m, code)
        x = 0
        while x < w4:
            if step[x][0]:
                _, m, code = step[x]
                items.append((1, bytes([code | (m - 1)])))
                x += m
            else:
                a = b = 0
                for j, v in enumerate(units[row + x]):
                    s = 3 - j
                    a |= (v >> 3 & 1) << (4 + s) | (v >> 2 & 1) << s
                    b |= (v >> 1 & 1) << (4 + s) | (v & 1) << s
                items.append((0, bytes([a, b])))
                x += 1
    out = bytearray()
    for g in range(0, len(items), 8):
        grp = items[g:g + 8]
        out.append(sum(f << j for j, (f, _) in enumerate(grp)))
        for _, data in grp:
            out += data
    return bytes(out)


def checker(px, W, x0, x1, y):
    """{parity: colour} of the two-colour plate in row y between x0 and x1."""
    return {(x + y) % 2: px[y * W + x] for x in range(x0, x1)}


def glyph(ch, f, scale):
    return glyph_fit.small(ch, f, scale, BOX)[0]


def panel(px, W, f, scale):
    for ch, (x0, y0, x1, y1), face, ring, dx in RINGED:
        plate = checker(px, W, x0, x1, y0 - 1)
        for y in range(y0, y1):
            for x in range(x0, x1):
                px[y * W + x] = plate[(x + y) % 2]
        g = glyph(ch, f, scale)
        gw, gh = max(x for x, _ in g) + 1, max(y for _, y in g) + 1
        ox, oy = (x0 + x1 - gw) // 2 + dx, (y0 + y1 - gh) // 2
        ink = {(ox + x, oy + y) for x, y in g}
        for x, y in ink:
            for dx, dy in N8:
                if (x + dx, y + dy) not in ink:
                    px[(y + dy) * W + x + dx] = ring
        for x, y in ink:
            px[y * W + x] = face
    ch, (x0, y0, x1, y1), face, light, plate = LIT
    g = glyph(ch, f, scale)
    for top, (ox, oy) in zip(LIT_ROWS, LIT_AT):
        dy0 = top - LIT_ROWS[0]
        for y in range(y0 + dy0, y1 + dy0):
            for x in range(x0, x1):
                px[y * W + x] = plate
        ink = {(ox + x, oy + y) for x, y in g}
        for x, y in ink:
            if (x + 1, y + 1) not in ink:
                px[(y + 1) * W + x + 1] = light
        for x, y in ink:
            px[y * W + x] = face


def build(game, out):
    data = bytearray(open(os.path.join(game, 'PACKGRP2.S4'), 'rb').read())
    px, W, h, end = img_san4.npk(data, 0)
    px = bytearray(px)
    f = san4_graph.font()
    scale = glyph_fit.fit('發價殘', f, BOX, square=True)
    panel(px, W, f, scale)
    body = encode(px, W, h)
    room = end - 0x30
    assert len(body) <= room, f'PACKGRP2 chunk 0: {len(body)} bytes, room for {room}'
    data[0x30:end] = body + bytes(room - len(body))
    assert img_san4.npk(data, 0)[0] == px
    os.makedirs(os.path.join(out, 'san4cht'), exist_ok=True)
    open(os.path.join(out, 'san4cht', 'PACKGRP2.S4'), 'wb').write(data)
    return len(body), room


if __name__ == '__main__':
    game, out = sys.argv[1:3]
    n, room = build(game, out)
    print(f'PACKGRP2 panel: {n} of {room} bytes -> {out}/san4cht/PACKGRP2.S4', file=sys.stderr)
