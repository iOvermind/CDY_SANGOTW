"""MAINWIN.S5 of 三國志Ⅴ PK (Steam San5WPK) with the main panel's labels in Traditional Chinese.

MAINWIN.S5 is one 4-plane bitmap of 272x304 (tools/img_san5.py), the panel the game draws its figures on.
Its labels (君主 参謀 金 兵糧 米売 米買 武将数 都市数) are lettered on the stone plate: colour 15 face, colour 8
shadow one pixel right and below, and a colour 10 rim around both. Each label is erased (face, shadow and
rim near the lettering, replaced by the plate along the row as tools/san5_buttons.py does) and lettered
again as the command buttons are (隸變-繁 fitted by tools/glyph_fit.py into square 15x15 cells: at the
original's 15x13, 賣 loses half its strokes), centred on the old lettering, one row above its top.

  python3 -I tools/san5_mainwin.py <San5WPK dir> <out dir>   writes <out>/san5cht/MAINWIN.S5 and mainwin_preview.png
Run with the repo's .venv (Pillow)."""
import os, sys
from PIL import Image, ImageFont

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import glyph_fit, img_san5, san5_buttons

W, H = 272, 304
FACE, SHADOW, RIM = 15, 8, 10
CELL = (15, 15)
PITCH = 16
# (box of the old lettering x0, y0, x1, y1, Chinese); the terms of San3/4/6: 米売 賣米, 米買 買米, 兵糧 軍糧
LABELS = [((80, 33, 111, 46), '君主'), ((193, 34, 223, 46), '賣米'),
          ((81, 54, 111, 66), '參謀'), ((193, 53, 222, 66), '買米'),
          ((88, 73, 103, 86), '金'), ((185, 73, 232, 86), '武將數'),
          ((80, 93, 111, 106), '軍糧'), ((184, 93, 232, 106), '都市數')]


def near(pts, r):
    return {(x + dx, y + dy) for x, y in pts for dx in range(-r, r + 1) for dy in range(-r, r + 1)}


def erase(px, box):
    """Face and shadow in box, and the rim within 2 px of them, replaced by the plate along the row."""
    x0, y0, x1, y1 = box
    ink = {(x, y) for y in range(y0, y1 + 1) for x in range(x0, x1 + 1) if px[y * W + x] in (FACE, SHADOW)}
    old = {(x, y) for x, y in near(ink, 2) if 0 <= x < W and 0 <= y < H and px[y * W + x] in (FACE, SHADOW, RIM)}
    for x, y in sorted(old):
        for k in range(1, W):
            hit = [sx for sx in (x - 2 * k, x + 2 * k) if 0 <= sx < W and (sx, y) not in old]  # even steps keep the dither
            if hit:
                px[y * W + x] = px[y * W + hit[0]]
                break


def letter(px, ink, x0, y0):
    ink = {(x0 + x, y0 + y) for x, y in ink}
    shadow = {(x + dx, y + dy) for x, y in ink for dx, dy in ((1, 0), (0, 1), (1, 1))} - ink
    rim = near(ink | shadow, 1) - ink - shadow
    for pts, c in ((rim, RIM), (shadow, SHADOW), (ink, FACE)):
        for x, y in pts:
            if 0 <= x < W and 0 <= y < H:
                px[y * W + x] = c


def build(game, out):
    d = img_san5.load(game, 'MAINWIN.S5')
    px = img_san5.planar_px(d)
    big = ImageFont.truetype(san5_buttons.font_path(), 15 * glyph_fit.K, index=san5_buttons.FONT[1])
    scale = glyph_fit.fit(''.join(t for _, t in LABELS), big, box=CELL, square=True)
    for box, tc in LABELS:
        erase(px, box)
    for (x0, y0, x1, y1), tc in LABELS:
        ink = {(i * PITCH + x, y) for i, ch in enumerate(tc) for x, y in glyph_fit.small(ch, big, scale, box=CELL)[0]}
        iw = max(x for x, _ in ink) + 1
        ix0, iy0 = min(x for x, _ in ink), min(y for _, y in ink)
        letter(px, ink, (x0 + x1 - iw - ix0) // 2, y0 - 1 - iy0)
    new = san5_buttons.encode(px)
    assert len(new) == len(d)
    os.makedirs(os.path.join(out, 'san5cht'), exist_ok=True)
    open(os.path.join(out, 'san5cht', 'MAINWIN.S5'), 'wb').write(new)
    return d, new


def preview(game, old, new, path):
    ui = img_san5.pal16(img_san5.Exe(img_san5.find(game, 'San5WPK.exe')).read(0x4C1A08, 48))
    sheet = Image.new('RGB', (W * 2 * 2 + 10, 120 * 2), (40, 40, 40))
    for i, src in enumerate((old, new)):
        im = img_san5.planar(src, W, ui).crop((0, 0, W, 120)).resize((W * 2, 240), Image.NEAREST)
        sheet.paste(im, (i * (W * 2 + 10), 0))
    sheet.save(path)


if __name__ == '__main__':
    game, out = sys.argv[1:3]
    old, new = build(game, out)
    preview(game, old, new, os.path.join(out, 'mainwin_preview.png'))
    print(f'{len(LABELS)} labels -> {out}/san5cht/MAINWIN.S5', file=sys.stderr)
