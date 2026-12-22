"""The eleven toolbar bitmaps of San6WPK.exe: the Steam exe's own with the Japanese lettering erased. The
Chinese labels are drawn on them at run time by the DLL (san6cht.c, letter()) in the game's text face
(細明體, MingLiU, from its bitmap strikes), so the files hold no lettering of ours and differ from the
originals only where the Japanese was.

Each toolbar is an RT_TOOLBAR (32x32 buttons) with a same-id RT_BITMAP: 4-bit, the 16 VGA colours, the
buttons side by side. MFC maps black, 808080, c0c0c0 and white to the system button colours, so the bitmap
stays 4-bit with its palette and only pixel bytes change (header and palette byte for byte).

Per button: the lettering sits in a band of rows below a plain plate row (one colour between the frames).
Its pixels (the lettering colours of the button's style, where the band differs from that plate row) are
erased to the plate row; other colours in the band (the frames' blue dots) stay. Each button gives the DLL
a label row (toolbar_labels.h): the box the lettering may take (the plain plate between the frames), twice
the old ink's centre, and the style, which follows the plate:
- light plate (c0c0c0): black face with a 808080 drop shadow right and below, as the Japanese;
- dark plate (808080, the main toolbar 148): white face with a black ring all round, as the Japanese.
The DLL draws every label of a bitmap at one size: the largest of 16-12 px at which each fits its box with
its shadow or ring (letter()).

The wording is the translation's own for each button's command: its tooltip or menu text in
tools/data/rsrc_tc.tsv (string-<id>, the menus), or for the battle tactics, which have neither, the exe's
tactic names in tools/data/exe_tc.tsv. Bitmap: buttons left to right, Japanese -> Chinese (source):
  125  出陣 上陣, 増援 增援, 徴兵 徵兵, 略奪 掠奪, 罠 陷阱      string-32010 32940 32021, menu-123-56, string-32025
  146  将兵 將士, 武将 武將                                                       string-32027 32028
  147  捜索 搜索, 登用 錄用, アイテム 寶物                                        string-32029 32030 32032
  148  セーブ 儲存, ロード 載入, 年表 年表 (群雄年表), 傑士 英傑 (英傑回憶錄),     string-32098 32099 32847 32858
       本拠 主營, 属領 領地, 地図 地圖 (中國地圖), ヘルプ 說明, 休養 休息,         32884 32941 32082 32996 32019
       退却 撤退, 進行 執行, 部隊 部隊, 地形 地形, 一覧 一覽 (部隊一覽), ヘルプ 說明  32052 32051 32861 32862 32997 33001
  151  軍師 軍師, 太守 太守, 将軍 將軍, 諜報 諜報, 解雇 解雇                      string-32040 32041 32043 32045 32047
  170  作敵 籠絡, 駆虎 策反, 扇動 煽動, 流言 流言, 埋伏 埋伏                      string-32053 32054 32055 32056 32068
  175  同盟 同盟, 共同 共同, 進物 送禮, 勧告 勸降, 捕虜 俘虜, 破棄 毀約            string-32069, menu-123-63 64, string-32064 32078 32070
  215  取引 交易, 会見 會見, 官爵 官爵, 謁見 謁見, 移転 遷移                      string-32083 32084 32085 32086 32097
  291  火計 火計, 挑発 挑撥                                                       menu-274-50, exe 360DD0
  293  寝返 叛變, 扇動 煽動, 偽伝 偽令, 罠捜 撤除, 補佐 輔佐                      exe 360E18 360E20 360E28 360E30 360E38
  375  通常 普通, 突撃 突擊, 一騎 單挑, 足止 困敵                                  exe 360EC8 360DB0 360DB8 360DC0

  .venv/bin/python -I tools/san6_toolbars.py <San6WPK.exe> <out dir> <labels.h> [preview dir]
writes <out>/<id>.bmp (a BITMAPFILEHEADER, then the resource's bytes), the DLL's label table, and, given a
preview dir, tb<id>.png there: the Steam original, the erased file, and the DLL's lettering as mimicked here
(preview_font(): MingLiU only if SANGOTW_FONTS has it, else approximate), 6x."""
import os, struct, sys
sys.path.insert(0, os.path.dirname(__file__))
import rsrc, sprite_images

RT_BITMAP, RT_TOOLBAR = 2, 241
LABELS = {
    125: (('出陣', '上陣'), ('増援', '增援'), ('徴兵', '徵兵'), ('略奪', '掠奪'), ('罠', '陷阱')),
    146: (('将兵', '將士'), ('武将', '武將')),
    147: (('捜索', '搜索'), ('登用', '錄用'), ('アイテム', '寶物')),
    148: (('セーブ', '儲存'), ('ロード', '載入'), ('年表', '年表'), ('傑士', '英傑'), ('本拠', '主營'),
          ('属領', '領地'), ('地図', '地圖'), ('ヘルプ', '說明'), ('休養', '休息'), ('退却', '撤退'),
          ('進行', '執行'), ('部隊', '部隊'), ('地形', '地形'), ('一覧', '一覽'), ('ヘルプ', '說明')),
    151: (('軍師', '軍師'), ('太守', '太守'), ('将軍', '將軍'), ('諜報', '諜報'), ('解雇', '解雇')),
    170: (('作敵', '籠絡'), ('駆虎', '策反'), ('扇動', '煽動'), ('流言', '流言'), ('埋伏', '埋伏')),
    175: (('同盟', '同盟'), ('共同', '共同'), ('進物', '送禮'), ('勧告', '勸降'), ('捕虜', '俘虜'), ('破棄', '毀約')),
    215: (('取引', '交易'), ('会見', '會見'), ('官爵', '官爵'), ('謁見', '謁見'), ('移転', '遷移')),
    291: (('火計', '火計'), ('挑発', '挑撥')),
    293: (('寝返', '叛變'), ('扇動', '煽動'), ('偽伝', '偽令'), ('罠捜', '撤除'), ('補佐', '輔佐')),
    375: (('通常', '普通'), ('突撃', '突擊'), ('一騎', '單挑'), ('足止', '困敵')),
}
BLACK, DARK, LIGHT, WHITE = 0, 8, 7, 15  # VGA palette indices: 000000 808080 c0c0c0 ffffff
# plate -> (white face, lettering colours to erase)
STYLES = {LIGHT: (0, (BLACK, DARK, WHITE)), DARK: (1, (BLACK, LIGHT, WHITE))}
N8 = tuple((i, j) for i in (-1, 0, 1) for j in (-1, 0, 1) if i or j)
# what the DLL draws, by white face: (face colour, decoration offsets, decoration colour)
INK = {0: ((0, 0, 0), ((1, 0), (0, 1), (1, 1)), (128, 128, 128)), 1: ((255, 255, 255), N8, (0, 0, 0))}
SIZES = range(16, 11, -1)  # sizes (px) the DLL tries, largest first


def read(b):
    """(palette RGB list, rows of 4-bit indices) of a 4-bit DIB."""
    hdr, w, h, _, bpp = struct.unpack_from('<IiiHH', b)
    assert bpp == 4 and h > 0, (bpp, h)
    pal = [tuple(b[hdr + 4 * i:hdr + 4 * i + 3][::-1]) for i in range(16)]
    off, stride = hdr + 64, (w * 4 + 31) // 32 * 4
    rows = [[(b[off + (h - 1 - y) * stride + x // 2] >> (0 if x % 2 else 4)) & 15 for x in range(w)] for y in range(h)]
    return pal, rows


def write(b, rows):
    hdr, w, h = struct.unpack_from('<Iii', b)
    off, stride = hdr + 64, (w * 4 + 31) // 32 * 4
    out = bytearray(b)
    for y in range(h):
        row = rows[y] + [0] * (stride * 2 - w)
        out[off + (h - 1 - y) * stride:off + (h - y) * stride] = bytes(row[i] << 4 | row[i + 1] for i in range(0, 2 * stride, 2))
    return bytes(out)


def band(cell):
    """(r, top, end): row r is the plain plate row (one colour between the frames) just above the lettering;
    the lettering and the plain rows around it, all equal to row r, are rows top .. end-1."""
    def lettering_end(y):  # the first row after y equal to it again
        return next((v for v in range(y + 1, len(cell)) if cell[v] == cell[y]), len(cell))
    r = max(y for y in range(2, 12) if len(set(cell[y][2:30])) == 1 and cell[y + 1] != cell[y]
            and 8 <= lettering_end(y) - y <= 19)
    top = r
    while cell[top - 1] == cell[r]:
        top -= 1
    end = lettering_end(r)
    while end < len(cell) and cell[end] == cell[r]:
        end += 1
    return r, top, end


def erase(cell, x0):
    """Erase the lettering of the button whose left column is x0 (cell: its 32 columns) in place; its label
    box: (x0, y0, x1, y1) the plate the lettering may take, twice the old ink's centre, white face or not."""
    r, top, end = band(cell)
    plate = max(set(cell[r]), key=cell[r].count)
    white, colours = STYLES[plate]
    ink = {(x, y) for y in range(r + 1, end) for x in range(32) if cell[y][x] != cell[r][x] and cell[y][x] in colours}
    assert ink and end - top > 14, (top, end)
    for x, y in ink:
        cell[y][x] = cell[r][x]
    inside = [x for x in range(32) if cell[r][x] == plate]
    cx, cy = sprite_images.bbox_centre2(ink)
    return (x0 + min(inside), top, x0 + max(inside) + 1, end, 2 * x0 + cx, cy, white)


def erased(b):
    """Toolbar bitmap b (DIB bytes) with every button's lettering erased; and the buttons' label boxes."""
    pal, rows = read(b)
    n = len(rows[0]) // 32
    cells = [[row[32 * k:32 * k + 32] for row in rows] for k in range(n)]
    boxes = [erase(c, 32 * k) for k, c in enumerate(cells)]
    return write(b, [sum((c[y] for c in cells), []) for y in range(len(rows))]), boxes


# ---- the DLL's lettering, mimicked for the preview ---------------------------------------------------

def preview_font():
    """The face for the preview: MingLiU if SANGOTW_FONTS names a folder with mingliu.ttc, else 儷宋 drawn
    without smoothing, which only approximates MingLiU's strikes."""
    for spec in (sprite_images.MINGLIU, sprite_images.LISONG):
        try:
            sprite_images.font(spec, 12)
            return spec
        except SystemExit:
            pass
    sys.exit('no font for the preview')


def ink_mask(text, px, face):
    """(ink pixels of text at px, unsmoothed, from the ink box's corner; the box's width and height)."""
    from PIL import Image, ImageDraw
    f = sprite_images.font(face, px)
    im = Image.new('L', (px * (len(text) + 2), px * 2), 0)
    d = ImageDraw.Draw(im)
    d.fontmode = '1'
    d.text((px // 2, px // 2), text, font=f, fill=255)
    a = im.load()
    pts = {(x, y) for y in range(im.height) for x in range(im.width) if a[x, y]}
    x0, y0 = min(x for x, _ in pts), min(y for _, y in pts)
    pts = {(x - x0, y - y0) for x, y in pts}
    return pts, max(x for x, _ in pts) + 1, max(y for _, y in pts) + 1


def letter(grids, labels, face):
    """Draw labels [(x0, y0, x1, y1, cx2, cy2, white, text)], each into its grid (rows of RGB tuples), as
    the DLL does for one resource: at the largest size in SIZES at which every label with its decoration
    fits its box; each centred on (cx2/2, cy2/2), floored, then moved inside its box. Returns the size, or
    None (nothing drawn)."""
    for px in SIZES:
        masks = [ink_mask(l[7], px, face) for l in labels]
        if all(w + 1 + l[6] <= l[2] - l[0] and h + 1 + l[6] <= l[3] - l[1] for l, (_, w, h) in zip(labels, masks)):
            break
    else:
        return None
    for rgb, (x0, y0, x1, y1, cx2, cy2, white, _), (pts, w, h) in zip(grids, labels, masks):
        colour, deco, deco_colour = INK[white]
        ox = min(max((cx2 - (w - 1)) // 2, x0 + white), x1 - 1 - w)
        oy = min(max((cy2 - (h - 1)) // 2, y0 + white), y1 - 1 - h)
        for x, y in {(x + i, y + j) for x, y in pts for i, j in deco} - pts:
            rgb[oy + y][ox + x] = deco_colour
        for x, y in pts:
            rgb[oy + y][ox + x] = colour
    return px


def header(rows, macro, path):
    """The DLL's label table: macro expands to one initialiser {type, id, box, centre, white, text} a label."""
    lines = [f'/* {os.path.basename(sys.argv[0])}: {{type, id, x0, y0, x1, y1, cx2, cy2, white face, text}} */',
             f'#define {macro} \\']
    for kind, n, (x0, y0, x1, y1, cx2, cy2, white, text) in rows:
        wide = ''.join(f'\\u{ord(c):04x}' for c in text)
        lines.append(f'    {{{kind}, {n}, {x0}, {y0}, {x1}, {y1}, {cx2}, {cy2}, {white}, L"{wide}"}}, \\')
    open(path, 'w').write('\n'.join(lines) + '\n\n')


def png(b, scale):
    from PIL import Image
    pal, rows = read(b)
    im = Image.new('RGB', (len(rows[0]), len(rows)))
    im.putdata([pal[v] for r in rows for v in r])
    return im.resize((im.width * scale, im.height * scale), Image.NEAREST)


def main(exe, out, h_path, preview=None):
    res = {(t, n): b for t, n, _, b in rsrc.PE(open(exe, 'rb').read(), False).resources() if t in (RT_BITMAP, RT_TOOLBAR)}
    os.makedirs(out, exist_ok=True)
    rows, face = [], preview and preview_font()
    for n, labels in LABELS.items():
        tb = res[(RT_TOOLBAR, n)]
        count = struct.unpack_from('<H', tb, 6)[0]
        assert sum(1 for i in struct.unpack_from(f'<{count}H', tb, 8) if i) == len(labels), n
        b = res[(RT_BITMAP, n)]
        new, boxes = erased(b)
        assert len(new) == len(b) and new[:104] == b[:104] and len(boxes) == len(labels)
        with open(os.path.join(out, f'{n}.bmp'), 'wb') as f:
            f.write(b'BM' + struct.pack('<IHHI', 14 + len(new), 0, 0, 14 + 40 + 64) + new)
        mine = [box + (tc,) for box, (_, tc) in zip(boxes, labels)]
        rows += [('RT_BITMAP', n, m) for m in mine]
        if preview:
            from PIL import Image
            os.makedirs(preview, exist_ok=True)
            pal, idx = read(new)
            rgb = [[pal[v] for v in r] for r in idx]
            px = letter([rgb] * len(mine), mine, face)
            assert px, f'{n}: no size fits'
            lettered = Image.new('RGB', (len(rgb[0]), len(rgb)))
            lettered.putdata([c for r in rgb for c in r])
            shots = [png(b, 6), png(new, 6), lettered.resize((lettered.width * 6, lettered.height * 6), Image.NEAREST)]
            sheet = Image.new('RGB', (shots[0].width, sum(s.height + 12 for s in shots)), 'white')
            for k, s in enumerate(shots):
                sheet.paste(s, (0, k * (s.height + 12)))
            sheet.save(os.path.join(preview, f'tb{n}.png'))
            print(f'{n}: {px} px in {face[1]}', file=sys.stderr)
    header(rows, 'TOOLBAR_LABELS', h_path)
    print(f'{len(LABELS)} toolbar bitmaps erased -> {out}', file=sys.stderr)


if __name__ == '__main__':
    main(*sys.argv[1:])
