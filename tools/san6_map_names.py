"""The city names drawn into the four season maps (mainspr, mainsmr, mainaut, mainwin.S6: 1008x720
8-bit BMPs), redrawn where the map's selected-city names (TOSHI.S6 entries 0-50) changed: sprite_images keeps
their original glyphs and changes only those of tools/data/san6_city_glyphs.tsv; the other names stay as the
map has them. The game shows the map's white name and lays the yellow sprite on it when a
city is selected, so the white name must have the yellow one's glyphs at the very same pixels.

tools/data/san6_map_names.tsv holds where each name sits: the TOSHI.S6 entry and the map position of its
32x16 box, found once by matching the original yellow glyphs against the spring map's white lettering
(every face pixel white, as few white pixels as possible in the gaps between).

For each name and map: the old lettering is its white face (white pixels within 1 px of the original
glyphs) and its black edge (dark pixels within 2 px of them); it is erased by sprite_images' exemplar
inpainting from the terrain around it. The new glyphs (the redrawn sprite's ink) go on in the map's
white, in a soft shadow as the original names have: the terrain under the new name, inpainted, is darkened
to SHADE percent of its colour 1 px from the glyphs and 2 px from them, each pixel the nearest map palette
colour (measured on the original names: mean luminance 53 and 114 against 143 for the untouched terrain).
Usage: .venv/bin/python -I tools/san6_map_names.py <Steam San6WPK> <redrawn TOSHI.S6> <out dir> [preview.png]"""
import os, sys
sys.path.insert(0, os.path.dirname(__file__))
import sprite_images as si
from PIL import Image

MAPS = ('mainspr.S6', 'mainsmr.S6', 'mainaut.S6', 'mainwin.S6')
TABLE = os.path.join(os.path.dirname(__file__), 'data', 'san6_map_names.tsv')
N8 = [(i, j) for i in (-1, 0, 1) for j in (-1, 0, 1) if i or j]
PAD = 4
SHADE = (47, 91)


def places():
    rows = open(TABLE, encoding='utf-8').read().splitlines()
    assert rows[0] == 'entry\tx\ty\tjp'
    return [(int(e), int(x), int(y), jp) for e, x, y, jp in (r.split('\t') for r in rows[1:])]


def ink(sp):
    clear = si.clear_index(sp)
    return {(x, y) for y in range(sp.h) for x in range(sp.w) if sp[(x, y)] != clear}


def grow(pts, r):
    out = set(pts)
    for _ in range(r):
        out |= {(x + i, y + j) for x, y in out for i, j in N8}
    return out


def nearest(pal, rgb):
    return min(range(256), key=lambda k: (sum((a - b) ** 2 for a, b in zip(pal[k], rgb)), k))


def redraw_map(im, places_, old, new):
    pal = [tuple(im.getpalette()[3 * i:3 * i + 3]) for i in range(256)]
    white = nearest(pal, (255, 255, 255))
    shots = []
    for e, x0, y0, jp in places_:
        box = (x0 - PAD, y0 - PAD, x0 + 32 + PAD, y0 + 16 + PAD)
        crop = im.crop(box)
        w, h = crop.size
        sp = si.Sprite(crop.tobytes(), (0, w, h), pal)
        before = sp.image()
        o = {(x + PAD, y + PAD) for x, y in old[e]}
        lum = lambda p: sp.lum(p)
        face = {p for p in grow(o, 1) if sp.inside(p) and lum(p) >= 200}
        edge = {p for p in grow(o, 2) if sp.inside(p) and lum(p) < 80}
        assert len(face) >= len(o) * 0.85, f'{jp}: the old name is not at {x0},{y0}'
        si.inpaint(sp, face | edge)
        n = {(x + PAD, y + PAD) for x, y in new[e]}
        near = grow(n, 1)
        for ring, keep in ((near - n, SHADE[0]), (grow(n, 2) - near, SHADE[1])):
            for p in sorted(ring, key=lambda p: (p[1], p[0])):
                if sp.inside(p):
                    sp[p] = nearest(pal, tuple(c * keep // 100 for c in pal[sp[p]]))
        for p in n:
            sp[p] = white
        out = Image.frombytes('P', (w, h), bytes(sp.px))
        out.putpalette(im.getpalette())
        im.paste(out, box[:2])
        shots.append((f'{e} {jp}', before, sp.image()))
    return shots


def main(steam, toshi, out, preview=None):
    pal = si.palette(steam)
    od, nd = open(os.path.join(steam, 'TOSHI.S6'), 'rb').read(), open(toshi, 'rb').read()
    oe, ne = si.read_container(od), si.read_container(nd)
    ps = places()
    old = {e: ink(si.Sprite(od, oe[e], pal)) for e, *_ in ps}
    new = {e: ink(si.Sprite(nd, ne[e], pal)) for e, *_ in ps}
    ps = [p for p in ps if old[p[0]] != new[p[0]]]  # a name whose glyphs did not change keeps the map's own
    os.makedirs(out, exist_ok=True)
    for name in MAPS:
        src = os.path.join(steam, name)
        im = Image.open(src)
        assert im.mode == 'P' and im.size == (1008, 720), name
        shots = redraw_map(im, ps, old, new)
        im.save(os.path.join(out, name), format='BMP')
        if preview and name == MAPS[0]:
            si.preview(shots, preview, zoom=3)
    print(len(MAPS), 'maps,', len(ps), 'names each')


if __name__ == '__main__':
    main(*sys.argv[1:])
