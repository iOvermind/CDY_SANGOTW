"""BTNGRP.S5 of 三國志Ⅴ PK (Steam San5WPK) with the button lettering in Traditional Chinese.

BTNGRP.S5 is raw 4-plane bitmaps (each 8 pixels are 4 bytes, plane 0..3, MSB first; tools/img_san5.py):
  0x0000  26 command buttons 40x24 (13 pairs: normal, pressed); from button 14 on they sit 16 bytes later
  0x42C0  96 labels 32x16, then colour bars, then 3 more labels at 0x42C0 + 27776
The lettering is colour 15 (face) with colour 8 (shadow) one pixel right and below; labels lie on colour 0,
the command buttons on a textured plate, where the new lettering is centred on the old (the green buttons
are stored rotated by 8 pixels, so their lettering is not where the red ones' is). Only the lettering's pixels change and the file keeps its size.

The new lettering is 隸變-繁 (Libian TC, a macOS font; user's choice 2026-12-10), the clerical face of the
original's own labels, fitted stroke by stroke (tools/glyph_fit.py: 1 px strokes, stretched to the square
cell like the original glyphs), then the shadow. SAN5_BUTTON_FONT / SAN5_BUTTON_FIT render other faces. On a plate
the old lettering is erased by copying, for each pixel, the plate pixel the same distance from the
lettering's edge along the row (left first), so the dither carries on.

  python3 -I tools/san5_buttons.py <San5WPK dir> <out dir>   writes <out>/san5cht/BTNGRP.S5 and preview.png
Run with the repo's .venv (Pillow)."""
import glob, os, sys
from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import glyph_fit, img_san5

FACE, SHADOW, BG = 15, 8, 0
LABELS = 0x42C0
LABEL_OFFS = [LABELS + 256 * i for i in range(96)] + [LABELS + 27776 + 256 * i for i in range(3)]
# label index -> Chinese (the sheet order of tools/img_san5.py lab000..lab098)
LABEL_TC = ('賞賜 寶物 任免 編組 酒宴 軍事 人事 內政 計略 外交 同盟 共同 '
            '送禮 脅迫 研究 援助 籠絡 驅虎 煽動 破壞 流言 埋伏 修行 交易 '
            '巡察 徵兵 募兵 訓練 掠奪 搜尋 錄用 一般 一齊 突擊 弓矢 火矢 '
            '單挑 火計 混亂 同討 收拾 仙術 鼓舞 治療 祈雨 天變 滅火 落石 '
            '占卜 伏兵 幻術 妖術 激勵 水計 奮迅 亂射 速攻 方向 陣形 一覽 '
            '撤退 委任 結束 能力 陣形 配置 全歸 切換 特殊 技能 人物 本國 '
            '屬領 結束 部下 武將 持有 都市 君主 災害 豐收 歉收 颱風 蝗災 '
            '瘟疫 洪水 次頁 特殊 倒戈 環境 存檔 讀取 前頁 後退 土石 目標 '
            '編輯 條件 戰績').split()
# the fitted glyphs fill the 16 px cell from row 0; the original lettering starts on row 1 or 2, so the
# labels go 1 px down (where a glyph reaches row 15, its shadow under that row falls off the label)
LABEL_DROP = 1
COMMAND_TC = '移動 戰爭 君主 資訊 機能 負責 休息 外交 軍事 計略 人事 特殊 內政'.split()
FONT = (os.environ.get('SAN5_BUTTON_FONT', 'Libian.ttc#1').split('#')[0], int((os.environ.get('SAN5_BUTTON_FONT', 'Libian.ttc#1') + '#0').split('#')[1]))  # SAN5_BUTTON_FONT=LiHeiPro.ttf, Libian.ttc#1 (隸變-繁), or a path to the 教育部隸書 or a Noto TC font, to compare
FONT_DIRS = ('/System/Library/AssetsV2/com_apple_MobileAsset_Font*/*/AssetData', '/Library/Fonts',
             os.path.expanduser('~/Library/Fonts'))
# rendered 8x, then box-averaged down
SCALE = 8
# (size px, ink from coverage /255, outline grown by /8 px) per face: 儷宋 thin, 儷黑 bold, 教育部隸書 wide and flat
STYLE = {'LiSongPro.ttf': (14, 104, 2), 'LiHeiPro.ttf': (14, 140, 0), 'moe': (17, 110, 2),
         'NotoSerifTC-Bold.otf': (14, 96, 1), 'NotoSansTC-Medium.otf': (14, 128, 0)}
SIZE, LEVEL, GROW = STYLE.get('moe' if 'moe' in FONT[0].lower() else os.path.basename(FONT[0]), (14, 104, 2))


def font_path():
    if os.path.isfile(FONT[0]):
        return FONT[0]
    for d in FONT_DIRS:
        hits = glob.glob(os.path.join(d, FONT[0]))
        if hits:
            return hits[0]
    sys.exit(f'{FONT[0]} not found (Font Book: 儷宋 Pro / 儷黑 Pro)')


def encode(px, n=4):
    out = bytearray()
    for o in range(0, len(px), 8):
        bs = [0] * n
        for j, v in enumerate(px[o:o + 8]):
            for k in range(n):
                bs[k] |= ((v >> k) & 1) << (7 - j)
        out += bytes(bs)
    return bytes(out)


FIT = None  # (font, scale) when glyphs are fitted stroke by stroke (tools/glyph_fit.py)


def glyphs(text, cell, font):
    """{(x, y)}: ink of text, one cell x cell square per character, centred."""
    if FIT:
        f, scale = FIT
        return {(i * cell + x, y) for i, ch in enumerate(text) for x, y in glyph_fit.small(ch, f, scale)[0]}
    w = cell * len(text)
    big = Image.new('L', (w * SCALE, cell * SCALE), 0)
    dr = ImageDraw.Draw(big)
    for i, ch in enumerate(text):
        box = dr.textbbox((0, 0), ch, font=font, stroke_width=GROW)
        x = i * cell * SCALE + (cell * SCALE - (box[2] - box[0])) // 2 - box[0]
        y = (cell * SCALE - (box[3] - box[1])) // 2 - box[1]
        dr.text((x, y), ch, fill=255, font=font, stroke_width=GROW, stroke_fill=255)
    small = big.resize((w, cell), Image.BOX)
    return {(x, y) for y in range(cell) for x in range(w) if small.getpixel((x, y)) >= LEVEL}


def letter(px, w, h, ink, box):
    """Draw ink (in box coordinates) with its shadow into px, whose old lettering is already erased."""
    x0, y0 = box
    for x, y in ink:
        for dx, dy in ((1, 0), (0, 1), (1, 1)):
            if (x + dx, y + dy) not in ink:
                X, Y = x0 + x + dx, y0 + y + dy
                if 0 <= X < w and 0 <= Y < h:
                    px[Y * w + X] = SHADOW
    for x, y in ink:
        px[(y0 + y) * w + x0 + x] = FACE


def erase(px, w, area):
    """Old lettering (face and shadow inside area) replaced by the plate along the row."""
    x0, y0, x1, y1 = area
    old = {(x, y) for y in range(y0, y1) for x in range(x0, x1) if px[y * w + x] in (FACE, SHADOW)}
    for x, y in sorted(old):
        k = 1
        while True:
            for sx in (x - 2 * k, x + 2 * k):  # even steps keep the dither's phase
                if x0 <= sx < x1 and (sx, y) not in old:
                    px[y * w + x] = px[y * w + sx]
                    break
            else:
                k += 1
                if k > w:
                    break
                continue
            break


def build(game, out):
    d = bytearray(img_san5.load(game, 'BTNGRP.S5'))
    font = ImageFont.truetype(font_path(), SIZE * SCALE, index=FONT[1])
    if os.environ.get('SAN5_BUTTON_FIT', 'square'):  # stroke-preserving fit (glyph_fit); square: stretched like the originals; empty: plain
        global FIT
        big = ImageFont.truetype(font_path(), 15 * glyph_fit.K, index=FONT[1])
        FIT = big, glyph_fit.fit(''.join(LABEL_TC + COMMAND_TC), big, square=os.environ.get('SAN5_BUTTON_FIT', 'square') == 'square')
    assert len(LABEL_TC) == len(LABEL_OFFS), len(LABEL_TC)
    for o, tc in zip(LABEL_OFFS, LABEL_TC):
        px = bytearray([BG] * 512)
        letter(px, 32, 16, glyphs(tc, 16, font), (0, LABEL_DROP))
        d[o:o + 256] = encode(px)
    # the plate has face-coloured pixels of its own (the red frame's highlight on row 2): those that every
    # button of a kind (red 0-13 or green 14-25, normal or pressed) has are plate, not lettering
    btn = [img_san5.planar_px(d[480 * i + (16 if i >= 14 else 0):][:480]) for i in range(26)]
    kind = lambda i: (i >= 14, i % 2)
    plate = {kind(j): {k for k in range(40 * 24) if all(btn[i][k] == FACE for i in range(26) if kind(i) == kind(j))} for j in (0, 1, 14, 15)}
    for i in range(26):
        o = 480 * i + (16 if i >= 14 else 0)
        px = btn[i]
        face = [(k % 40, k // 40) for k, v in enumerate(px) if v == FACE and 2 <= k // 40 < 22 and k not in plate[kind(i)]]
        x0, x1 = min(x for x, _ in face), max(x for x, _ in face) + 1
        y0, y1 = min(y for _, y in face), max(y for _, y in face) + 1
        erase(px, 40, (x0, y0, min(x1 + 1, 40), min(y1 + 1, 24)))
        ink = glyphs(COMMAND_TC[i // 2], 16, font)
        iw, ih = max(x for x, _ in ink) + 1, max(y for _, y in ink) + 1
        ix0, iy0 = min(x for x, _ in ink), min(y for _, y in ink)
        letter(px, 40, 24, ink, ((x0 + x1 - iw - ix0) // 2, (y0 + y1 - ih - iy0) // 2))
        d[o:o + 480] = encode(px)
    os.makedirs(os.path.join(out, 'san5cht'), exist_ok=True)
    open(os.path.join(out, 'san5cht', 'BTNGRP.S5'), 'wb').write(d)
    return d


def preview(game, d, path):
    ui = img_san5.pal16(img_san5.Exe(img_san5.find(game, 'San5WPK.exe')).read(0x4C1A08, 48))
    old = img_san5.load(game, 'BTNGRP.S5')
    sheet = Image.new('RGB', (12 * 72 * 2 + 20, 9 * 40 + 4 * 52 + 20), (40, 40, 40))
    for half, src in enumerate((old, d)):
        for i, o in enumerate(LABEL_OFFS):
            im = img_san5.planar(src[o:o + 256], 32, ui).resize((64, 32), Image.NEAREST)
            sheet.paste(im, (half * (12 * 72 + 20) + (i % 12) * 72, (i // 12) * 40))
        for i in range(26):
            o = 480 * i + (16 if i >= 14 else 0)
            im = img_san5.planar(src[o:o + 480], 40, ui, h=24).resize((80, 48), Image.NEAREST)
            sheet.paste(im, (half * (12 * 72 + 20) + (i % 8) * 88, 9 * 40 + 10 + (i // 8) * 52))
    sheet.save(path)


if __name__ == '__main__':
    game, out = sys.argv[1:3]
    data = build(game, out)
    preview(game, data, os.path.join(out, 'btngrp_preview.png'))
    print(f'{len(LABEL_OFFS)} labels, 26 command buttons -> {out}/san5cht/BTNGRP.S5', file=sys.stderr)
