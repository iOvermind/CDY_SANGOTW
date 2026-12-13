"""GRAPH.S4 of 三國志Ⅳ with PK (Steam San4WPK) with the command labels, the names on three command icons,
the single-kanji keys 將 內 and the 餘資金 button in Traditional Chinese.

GRAPH.S4 is LS11 with one part (tools/img_san4.py). From 0x2E74 it holds 60 command labels, 32x16 in 2
planes (2 bytes per 8 pixels, plane 0 first): two 16-px glyphs of 1 px strokes on rows 1-13, colour 2
on rows 1-4 and 11-13 and colour 3 on rows 5-10, so each glyph has a lighter middle band. Only the
labels whose text changes are redrawn; the others, and every other picture, keep their bytes.

The new glyphs are fitted stroke by stroke (tools/glyph_fit.py: 1 px strokes, no stroke lost) into the
originals' 14x13 box, one per 16-px cell, in 儷宋 Pro. SAN4_GRAPH_FONT picks another face (a file in the macOS font
folders, '#n' for a .ttc index).

  python3 -I tools/san4_graph.py <San4WPK dir> <out dir>   writes <out>/san4cht/GRAPH.S4 and graph_preview.png
Run with the repo's .venv (Pillow)."""
import glob, os, sys
from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import glyph_fit, img_san4, ls11

LABELS = 0x2E74
# label index -> Chinese, for the labels that change (the sheet order of img_san4.py GRAPH_label00-59).
# Terms follow tools/data/san4_exe_tc.tsv where the exe has the same word.
LABEL_TC = {
    2: '戰爭', 3: '徵兵', 6: '細作', 7: '錄用', 8: '賞賜', 9: '賑濟', 11: '處分', 12: '搜索',
    15: '送禮', 17: '勸降', 19: '俘虜', 20: '賣米', 21: '買米', 24: '結束', 25: '存檔', 26: '讀檔',
    27: '速度', 28: '音樂', 29: '音效', 31: '拒絕', 32: '條件', 37: '策反', 39: '縱火', 43: '起兵',
    35: '流浪', 44: '傳聞', 47: '軍糧', 52: '發石', 54: '寶物', 55: '滑鼠', 56: '籠絡', 57: '本國', 58: '屬領',
    59: '資訊',
}
# The command icons (32x32, 3 planes, colours 8-15) carry their name over the picture's foot, rows 18-30
# on colour 8, in colour 14 with rows 22-27 in colour 15. The single-kanji keys (16x16, 4 planes) are a
# 1 px glyph on rows 1-13, colour 14 with rows 5-9 in 15, ringed by colour 8. The 残資金 button (56x20,
# 3 planes) has colour-14 glyphs with a colour-8 shadow 1 px right and down on its colour-10 plate.
# NEWGRP.S4 (PK) holds two labels of the same kind, 環境 and edit (part 10); tools/san4_plate.py draws it.
NEWGRP_LABEL_TC = {10: '編輯'}
# HEGRP.S4 begins with 0x2260 raw bytes holding, from label 6 (128 bytes each), the battle commands in the
# same 32x16 2-plane form; tools/san4_plate.py draws the ones that change. Terms follow san4_exe_tc.tsv.
HEGRP_LABEL_TC = {
    7: '弓箭', 8: '火箭', 9: '一般', 10: '齊攻', 11: '突擊', 12: '單挑', 13: '計謀', 15: '混亂',
    16: '天變', 17: '風變', 19: '撤退', 21: '破門', 23: '內訌', 24: '勸降', 25: '停戰', 27: '議和',
    28: '資訊', 30: '滅火', 31: '陷阱', 32: '倒戈', 34: '造謠', 35: '罵陣',
}
ICON_TC = {3: '內政', 7: '資訊', 10: '結束'}
ICON_TOP, ICON_BAND = 18, (22, 27)
KEY_TC = {63: '將', 64: '內'}
KEY_BAND = (5, 9)
BUTTON = (0x1F98, 56, 20)
BUTTON_GLYPH = ('餘', 7, 4, (6, 22))  # the new first glyph, its x and y, and the columns of the old one
BOX = (14, 13)   # the originals' glyph box
TOP = 1          # their first row
BAND = (5, 10)   # rows in colour 3; the rest of the glyph is colour 2
FONT_DIRS = ('/System/Library/AssetsV2/com_apple_MobileAsset_Font*/*/AssetData', '/System/Library/Fonts',
             '/System/Library/Fonts/Supplemental', '/Library/Fonts', os.path.expanduser('~/Library/Fonts'))
FONT = os.environ.get('SAN4_GRAPH_FONT', 'LiSongPro.ttf')  # 儷宋 Pro (user's choice 2026-12-11)


def font():
    name, _, index = FONT.partition('#')
    path = name if os.path.isfile(name) else next(
        (h for d in FONT_DIRS for h in glob.glob(os.path.join(d, name))), None)
    if not path:
        sys.exit(f'{name} not found')
    return ImageFont.truetype(path, 15 * glyph_fit.K, index=int(index or 0))


def planar(px, w, h, np):
    """Pixels (colour per pixel) to np bytes per 8 pixels, plane 0 first, MSB leftmost."""
    out = bytearray()
    for y in range(h):
        for xb in range(w // 8):
            bs = [0] * np
            for i in range(8):
                v = px[y * w + xb * 8 + i]
                for p in range(np):
                    bs[p] |= ((v >> p) & 1) << (7 - i)
            out += bytes(bs)
    return bytes(out)


def unplanar(d, w, h, np, base=0):
    return list(img_san4.planar(d, w, h, np, base)[0])


def ink(ch, f, scale):
    return glyph_fit.small(ch, f, scale, BOX)[0]


def icon(d, text, f, scale):
    """A command icon with its name redrawn: the old name (colours 14 and 15 from row ICON_TOP) cleared."""
    px = unplanar(d, 32, 32, 3, 8)
    for y in range(ICON_TOP, 32):
        for x in range(32):
            if px[y * 32 + x] in (14, 15):
                px[y * 32 + x] = 8
    for k, ch in enumerate(text):
        for x, y in ink(ch, f, scale):
            Y = ICON_TOP + y
            px[Y * 32 + 16 * k + 1 + x] = 15 if ICON_BAND[0] <= Y <= ICON_BAND[1] else 14
    return planar([v - 8 for v in px], 32, 32, 3)


def key(ch, f, scale):
    """A single-kanji key: the glyph at (1, 1), ringed by colour 8."""
    face = {(1 + x, 1 + y) for x, y in ink(ch, f, scale)}
    px = [0] * 256
    for x, y in face:
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                if 0 <= x + dx < 16 and 0 <= y + dy < 16:
                    px[(y + dy) * 16 + x + dx] = 8
    for x, y in face:
        px[y * 16 + x] = 15 if KEY_BAND[0] <= y <= KEY_BAND[1] else 14
    return planar(px, 16, 16, 4)


def button(d, f, scale):
    """残資金 with its first glyph replaced: the old one's face and shadow become plate."""
    o, w, h = BUTTON
    px = unplanar(d[o:], w, h, 3, 8)
    ch, gx, gy, (x0, x1) = BUTTON_GLYPH
    for y in range(gy, gy + BOX[1] + 2):
        for x in range(x0, x1):
            if px[y * w + x] in (8, 14):
                px[y * w + x] = 10
    g = {(gx + x, gy + y) for x, y in ink(ch, f, scale)}
    for x, y in g:
        if (x + 1, y + 1) not in g:
            px[(y + 1) * w + x + 1] = 8
    for x, y in g:
        px[y * w + x] = 14
    return planar([v - 8 for v in px], w, h, 3)


def label(text, f, scale):
    px = [0] * (32 * 16)
    for k, ch in enumerate(text):
        ink = glyph_fit.small(ch, f, scale, BOX)[0]
        for x, y in ink:
            Y = TOP + y
            px[Y * 32 + 16 * k + 1 + x] = 3 if BAND[0] <= Y <= BAND[1] else 2
    return planar(px, 32, 16, 2)


def fit_scale(f):
    """One scale for every glyph of the set, NEWGRP's label included, so they all come out the same size."""
    return glyph_fit.fit(''.join([*LABEL_TC.values(), *NEWGRP_LABEL_TC.values(), *HEGRP_LABEL_TC.values(), *ICON_TC.values(),
                                  *KEY_TC.values(), BUTTON_GLYPH[0]]), f, BOX, square=True)


def build(game, out):
    data = open(os.path.join(game, 'GRAPH.S4'), 'rb').read()
    (part,) = ls11.unpack(data)
    d = bytearray(part)
    f = font()
    scale = fit_scale(f)
    for k, tc in LABEL_TC.items():
        o = LABELS + 128 * k
        d[o:o + 128] = label(tc, f, scale)
    for k, tc in ICON_TC.items():
        d[384 * k:384 * (k + 1)] = icon(d[384 * k:384 * (k + 1)], tc, f, scale)
    for k, ch in KEY_TC.items():
        o = LABELS + 128 * k
        d[o:o + 128] = key(ch, f, scale)
    o, w, h = BUTTON
    d[o:o + w * h * 3 // 8] = button(d, f, scale)
    packed = ls11.pack([bytes(d)], data[0x10:0x110])
    assert list(ls11.unpack(packed)) == [bytes(d)]
    os.makedirs(os.path.join(out, 'san4cht'), exist_ok=True)
    open(os.path.join(out, 'san4cht', 'GRAPH.S4'), 'wb').write(packed)
    return part, bytes(d)


# The labels' two planes are the low bits of colours 12-15 (inferred: the command icons store their names
# with all planes, the same bands in colours 14 and 15); the preview shows them so, on colour 8.
def preview(old, new, path, zoom=3, game=None):
    """Every label, original left and new right."""
    cols, cw, ch = 6, (32 * zoom) * 2 + 12, 16 * zoom + 6
    sheet = Image.new('RGB', (cols * cw, (60 + cols - 1) // cols * ch), (60, 0, 60))
    for k in range(60):
        o = LABELS + 128 * k
        for half, src in enumerate((old, new)):
            g = img_san4.global_palette(game)
            im = img_san4.indexed(*img_san4.planar(src[o:o + 128], 32, 16, 2, 0), [g[8], g[13], g[14], g[15]])
            sheet.paste(im.resize((32 * zoom, 16 * zoom), Image.NEAREST),
                        ((k % cols) * cw + half * (32 * zoom + 2), (k // cols) * ch))
    sheet.save(path)


if __name__ == '__main__':
    game, out = sys.argv[1:3]
    old, new = build(game, out)
    preview(old, new, os.path.join(out, 'graph_preview.png'), game=game)
    print(f'{len(LABEL_TC)} of 60 labels redrawn -> {out}/san4cht/GRAPH.S4', file=sys.stderr)
