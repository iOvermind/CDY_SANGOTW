"""The eleven toolbar bitmaps of San6WPK.exe, relettered in Traditional Chinese from the Steam exe's own.

Each toolbar is an RT_TOOLBAR (32x32 buttons) with a same-id RT_BITMAP: 4-bit, the 16 VGA colours, the
buttons side by side. MFC maps black, 808080, c0c0c0 and white to the system button colours, so the bitmap
stays 4-bit with its palette, and only pixel bytes change (header and palette byte for byte).

Per button: the lettering sits in a band of rows below a plain plate row (one colour between the frames).
Its pixels (the lettering colours of the button's style, where the band differs from that plate row) are
erased to the plate row; other colours in the band (the frames' blue dots) stay. The Chinese is drawn as
tools/san6_icons.py draws the 登錄 buttons, 儷宋 (LiSong Pro) through tools/sprite_images.py, centred on the
old lettering. The battle buttons' settings (16 px, 16 apart) draw two glyphs 28-30 px wide, more than the
frames leave (26-30 px with the shadow or ring), so every toolbar takes the command buttons' settings
(14 px, 14 apart, grown 2/8 px), the same face a size smaller. The style follows the plate:
- light plate (c0c0c0): black face with a 808080 drop shadow right and below, as the Japanese; the soft
  edge goes no darker than 808080 (blended to black it clogs the 13 px glyphs);
- dark plate (808080): white face with a black ring all round, as the Japanese; the soft edge takes the
  nearest of black, 808080, c0c0c0 and white.
The soft edge is the coverage from the style's grey level blended into what lies under it. The Japanese
ink's white glints at stroke ends are not redrawn.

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

  .venv/bin/python -I tools/san6_toolbars.py <San6WPK.exe> <out dir> [preview dir]
writes <out>/<id>.bmp (a BITMAPFILEHEADER, then the resource's bytes) and, given a preview dir, tb<id>.png
there: the Steam original above, the new one below, 6x."""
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
# plate -> (face, decoration offsets, decoration colour, lettering colours to erase, soft edge colours)
N8 = tuple((i, j) for i in (-1, 0, 1) for j in (-1, 0, 1) if i or j)
STYLES = {LIGHT: (BLACK, ((1, 0), (0, 1), (1, 1)), DARK, (BLACK, DARK, WHITE), (DARK, LIGHT)),
          DARK: (WHITE, N8, BLACK, (BLACK, LIGHT, WHITE), (BLACK, DARK, LIGHT, WHITE))}
GLYPHS = sprite_images.glyph_style(sprite_images.STYLE['command'])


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


def erase(cell):
    """Erase the lettering in place; (plate colour, its pixels, the rows and columns it may take)."""
    r, top, end = band(cell)
    plate = max(set(cell[r]), key=cell[r].count)
    colours = STYLES[plate][3]
    ink = {(x, y) for y in range(r + 1, end) for x in range(32) if cell[y][x] != cell[r][x] and cell[y][x] in colours}
    assert ink and end - top > 14, (top, end)
    for x, y in ink:
        cell[y][x] = cell[r][x]
    inside = [x for x in range(32) if cell[r][x] == plate]
    return plate, ink, (top, end), (min(inside), max(inside) + 1)


def placed(text, st, ink, plate, rows, cols):
    """(face, coverage) of text centred on the old ink, moved inside the cell if it overhangs; None if
    face and decoration cannot fit in the band and the interior columns."""
    deco = STYLES[plate][1]
    face = sprite_images.text_mask(text, st)
    (cx, cy), (ox, oy) = sprite_images.bbox_centre2(face), sprite_images.bbox_centre2(ink)
    dx, dy = (ox - cx) // 2, (oy - cy) // 2
    whole = face | {(x + i, y + j) for x, y in face for i, j in deco}
    xs, ys = [x + dx for x, _ in whole], [y + dy for _, y in whole]
    if max(xs) - min(xs) >= cols[1] - cols[0] or max(ys) - min(ys) >= rows[1] - rows[0]:
        return None
    dx += max(0, cols[0] - min(xs)) - max(0, max(xs) - cols[1] + 1)
    dy += max(0, rows[0] - min(ys)) - max(0, max(ys) - rows[1] + 1)
    return ({(x + dx, y + dy) for x, y in face},
            {(x + dx, y + dy): v for (x, y), v in sprite_images.coverage(text, st).items()})


def draw(cell, pal, plate, st, face, cov, rows, cols):
    colour, deco, deco_colour, _, soft = STYLES[plate]
    for x, y in {(x + i, y + j) for x, y in face for i, j in deco} - face:
        cell[y][x] = deco_colour
    for x, y in face:
        cell[y][x] = colour
    for (x, y), v in sorted(cov.items(), key=lambda p: (p[0][1], p[0][0])):
        if (x, y) in face or v < st['grey'] or not (cols[0] <= x < cols[1] and rows[0] <= y < rows[1]):
            continue
        under, f = pal[cell[y][x]], pal[colour]
        c = tuple(u + (g - u) * min(v, st['aa']) // st['aa'] for u, g in zip(under, f))
        cell[y][x] = min(soft, key=lambda i: sum((a - b) ** 2 for a, b in zip(pal[i], c)))


def relabel(b, labels):
    """Toolbar bitmap b (DIB bytes) with labels' Chinese."""
    pal, rows = read(b)
    n = len(rows[0]) // 32
    assert n == len(labels), (n, len(labels))
    cells = [[row[32 * k:32 * k + 32] for row in rows] for k in range(n)]
    erased = [erase(c) for c in cells]
    for c, (_, tc), (plate, ink, band_, cols) in zip(cells, labels, erased):
        spot = placed(tc, GLYPHS, ink, plate, band_, cols)
        assert spot, f'{tc} does not fit'
        draw(c, pal, plate, GLYPHS, *spot, band_, cols)
    return write(b, [sum((c[y] for c in cells), []) for y in range(len(rows))])


def png(b, scale):
    from PIL import Image
    pal, rows = read(b)
    im = Image.new('RGB', (len(rows[0]), len(rows)))
    im.putdata([pal[v] for r in rows for v in r])
    return im.resize((im.width * scale, im.height * scale), Image.NEAREST)


def main(exe, out, preview=None):
    res = {(t, n): b for t, n, _, b in rsrc.PE(open(exe, 'rb').read(), False).resources() if t in (RT_BITMAP, RT_TOOLBAR)}
    os.makedirs(out, exist_ok=True)
    for n, labels in LABELS.items():
        tb = res[(RT_TOOLBAR, n)]
        count = struct.unpack_from('<H', tb, 6)[0]
        assert sum(1 for i in struct.unpack_from(f'<{count}H', tb, 8) if i) == len(labels), n
        b = res[(RT_BITMAP, n)]
        new = relabel(b, labels)
        assert len(new) == len(b) and new[:104] == b[:104]
        hdr, colours = 40, 16
        with open(os.path.join(out, f'{n}.bmp'), 'wb') as f:
            f.write(b'BM' + struct.pack('<IHHI', 14 + len(new), 0, 0, 14 + hdr + 4 * colours) + new)
        if preview:
            from PIL import Image
            os.makedirs(preview, exist_ok=True)
            a, c = png(b, 6), png(new, 6)
            sheet = Image.new('RGB', (a.width, a.height * 2 + 12), 'white')
            sheet.paste(a, (0, 0))
            sheet.paste(c, (0, a.height + 12))
            sheet.save(os.path.join(preview, f'tb{n}.png'))
    print(f'{len(LABELS)} toolbar bitmaps -> {out}', file=sys.stderr)


if __name__ == '__main__':
    main(*sys.argv[1:])
