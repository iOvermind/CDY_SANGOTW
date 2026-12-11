"""GRAPH.S4 of 三國志Ⅳ with PK (Steam San4WPK) with the command labels in Traditional Chinese.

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
    44: '傳聞', 47: '軍糧', 52: '發石', 54: '寶物', 55: '滑鼠', 56: '籠絡', 57: '本國', 58: '屬領',
    59: '資訊',
}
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


def label(text, f, scale):
    px = [0] * (32 * 16)
    for k, ch in enumerate(text):
        ink = glyph_fit.small(ch, f, scale, BOX)[0]
        for x, y in ink:
            Y = TOP + y
            px[Y * 32 + 16 * k + 1 + x] = 3 if BAND[0] <= Y <= BAND[1] else 2
    return planar(px, 32, 16, 2)


def build(game, out):
    data = open(os.path.join(game, 'GRAPH.S4'), 'rb').read()
    (part,) = ls11.unpack(data)
    d = bytearray(part)
    f = font()
    scale = glyph_fit.fit(''.join(LABEL_TC.values()), f, BOX, square=True)
    for k, tc in LABEL_TC.items():
        o = LABELS + 128 * k
        d[o:o + 128] = label(tc, f, scale)
    packed = ls11.pack([bytes(d)], data[0x10:0x110])
    assert list(ls11.unpack(packed)) == [bytes(d)]
    os.makedirs(os.path.join(out, 'san4cht'), exist_ok=True)
    open(os.path.join(out, 'san4cht', 'GRAPH.S4'), 'wb').write(packed)
    return part, bytes(d)


def preview(old, new, path, zoom=3):
    """Every label, original left and new right, in the stand-in colours of img_san4.LABEL."""
    cols, cw, ch = 6, (32 * zoom) * 2 + 12, 16 * zoom + 6
    sheet = Image.new('RGB', (cols * cw, (60 + cols - 1) // cols * ch), (60, 0, 60))
    for k in range(60):
        o = LABELS + 128 * k
        for half, src in enumerate((old, new)):
            im = img_san4.indexed(*img_san4.planar(src[o:o + 128], 32, 16, 2, 0), img_san4.LABEL)
            sheet.paste(im.resize((32 * zoom, 16 * zoom), Image.NEAREST),
                        ((k % cols) * cw + half * (32 * zoom + 2), (k // cols) * ch))
    sheet.save(path)


if __name__ == '__main__':
    game, out = sys.argv[1:3]
    old, new = build(game, out)
    preview(old, new, os.path.join(out, 'graph_preview.png'))
    print(f'{len(LABEL_TC)} of 60 labels redrawn -> {out}/san4cht/GRAPH.S4', file=sys.stderr)
