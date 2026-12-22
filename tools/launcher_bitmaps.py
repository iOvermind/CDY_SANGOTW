"""Traditional Chinese button bitmaps for San6WPK_Launcher.exe.

Each button is a 24-bit BITMAP named <BUTTON><STATE>: GAME is 222x46, the others 222x26. States:
U up, F focus (mouse over), D down, X disabled. The label sits on a plate that is flat along x between
the edge shading, so the plate is rebuilt row by row from the button's own clean columns left and right
of the label and put back only where the old label was (erased()), then the Chinese label is drawn the way
the Japanese one was: Songti TC, ink colour per state, a soft light glow behind the strokes in the F and D
states. LINKMG (my GAMECITY) stays as is.

Bitmap 200, the launcher's background, carries the box-art logo: 三國志Ⅵ (already 國) over a sunburst
and two swords, with 歴史シミュレーションゲーム above Ⅵ and "with パワーアップキット" (underlined) below.
Those two lines are erased and the background under them rebuilt (see title()), then 歷史模擬遊戲 and
威力加強版 are drawn in the original's manner, without the underline; the wording and faces are in tools/data/image_tc.tsv.

  python3 -I tools/launcher_bitmaps.py build <launcher.exe> <out dir> [keep]   <name>.bmp and previews
      (keep: leave bitmap 200 to the exe, for San1 and San2, whose logos carry no Japanese)
  python3 -I tools/launcher_bitmaps.py fit <launcher.exe>               re-derive GLOW from the originals
Run with the repo's .venv (Pillow)."""
import csv, glob, io, math, os, struct, sys
from PIL import Image, ImageDraw, ImageFilter, ImageFont
sys.path.insert(0, os.path.dirname(__file__))
import rsrc

RT_BITMAP, RT_DIALOG = 2, 5
# はじめに opens Readme.txt (install notes, legal notices), so 說明 rather than 簡介, which reads as a
# synopsis of the game.
LABELS = {'GAME': '開始遊戲', 'README': '說明', 'LINK': '線上註冊', 'MANUAL': '使用手冊',
          'QUERY': '聯絡我們', 'LINKEN': '問卷調查', 'EXIT': '結束'}
JP = {'GAME': 'ゲーム開始', 'README': 'はじめに', 'LINK': 'オンラインユーザー登録', 'MANUAL': 'マニュアル',
      'QUERY': 'お問い合わせ', 'LINKEN': 'アンケート', 'EXIT': '終了'}
STATES = 'UFDX'
BACKGROUND = 200  # the main window's background, with the logo
FONT = ('/System/Library/Fonts/Supplemental/Songti.ttc', 7)  # Songti TC Regular
SS = 4      # supersampling
STROKE = 1  # extra stroke in supersampled pixels: Songti Regular is a touch lighter than the original face
SIZE = {26: (17, 2), 46: (25, 4)}  # button height -> (font px, tracking px), measured on 終了 and ゲーム開始
FLAT = {26: (10, 211), 46: (17, 204)}  # first and last column of the flat plate, inside the edge shading
NOISE, MARGIN = 6, 6  # erased(): the old label is where the plate rebuilt under it differs by more than NOISE
INK = {'U': (0x26, 0x24, 0x1d), 'F': (0x39, 0x2f, 0x11), 'D': (0x35, 0x1c, 0x07), 'X': (0x38, 0x38, 0x38)}
# state -> (glow colour, gain, blur radius); from `fit` on the Japanese originals
GLOW = {'U': ((255, 255, 235), 0.4, 4), 'F': ((255, 255, 235), 1.2, 4), 'D': ((255, 255, 235), 0.8, 4),
        'X': ((0, 0, 0), 0.0, 1)}


def dib_image(b):
    """A BITMAP resource (BITMAPINFOHEADER + pixels) as an RGB image."""
    hsz, _, _, _, bpp = struct.unpack_from('<IiiHH', b)
    colours = struct.unpack_from('<I', b, 32)[0] or (1 << bpp if bpp <= 8 else 0)
    head = b'BM' + struct.pack('<IHHI', 14 + len(b), 0, 0, 14 + hsz + 4 * colours)
    return Image.open(io.BytesIO(head + b)).convert('RGB')


def image_dib(im, original):
    """im as a bottom-up 24-bit DIB that keeps the original's BITMAPINFOHEADER byte for byte."""
    hsz, w, h, _, bpp = struct.unpack_from('<IiiHH', original)
    assert (bpp, im.size, h > 0) == (24, (w, h), True)
    stride = (w * 3 + 3) & ~3
    raw = im.tobytes('raw', 'BGR', stride, -1)
    assert hsz + len(raw) <= len(original)
    return original[:hsz] + raw + original[hsz + len(raw):]  # the originals carry 2 bytes past the rows


def plate(im):
    """The button without its label: every column between the flat edges is the linear blend of the
    two flat edge columns, row by row (frame rows included, which also drops the label's shadow)."""
    w, h = im.size
    left, right = FLAT[h]
    out = im.copy()
    p, q = im.load(), out.load()
    for y in range(h):
        a, b = p[left, y], p[right, y]
        for x in range(left + 1, right):
            t = (x - left) / (right - left)
            q[x, y] = tuple(round(a[i] + (b[i] - a[i]) * t) for i in range(3))
    return out


def ink_box(im, base):
    """Bounding box of the label's dark strokes in an original button."""
    p, q = im.load(), base.load()
    w, h = im.size
    pts = [(x, y) for y in range(h) for x in range(w) if sum(q[x, y]) - sum(p[x, y]) > 150]
    xs, ys = [x for x, _ in pts], [y for _, y in pts]
    return min(xs), min(ys), max(xs) + 1, max(ys) + 1


def label_alpha(text, size, box):
    """Coverage of the label, its ink box centred on the centre of box (w, h, cx, cy)."""
    w, h, cx, cy = box
    px, track = SIZE[h]
    font = ImageFont.truetype(FONT[0], px * SS, index=FONT[1])
    canvas = Image.new('L', (w * SS * 3, h * SS * 3), 0)
    draw, x = ImageDraw.Draw(canvas), STROKE
    for c in text:
        draw.text((x, h * SS), c, font=font, fill=255, stroke_width=STROKE, stroke_fill=255)
        x += font.getlength(c) + track * SS
    ink = canvas.crop(canvas.getbbox())
    big = Image.new('L', (w * SS, h * SS), 0)
    big.paste(ink, (round(cx * SS - ink.width / 2), round(cy * SS - ink.height / 2)))
    return big.resize((w, h), Image.BOX)


def compose(base, alpha, state, glow=None):
    colour, gain, radius = glow or GLOW[state]
    halo = alpha.filter(ImageFilter.GaussianBlur(radius)).load()
    a, out = alpha.load(), base.copy()
    q, ink = out.load(), INK[state]
    w, h = out.size
    for y in range(h):
        for x in range(w):
            c = q[x, y]
            g = min(1.0, gain * halo[x, y] / 255)
            c = [c[i] + (colour[i] - c[i]) * g for i in range(3)]
            t = a[x, y] / 255
            q[x, y] = tuple(round(c[i] + (ink[i] - c[i]) * t) for i in range(3))
    return out


def bitmaps(exe):
    return {n: b for t, n, _, b in rsrc.PE(open(exe, 'rb').read(), mapped=False).resources() if t == RT_BITMAP}


def erased(orig, base, box):
    """orig with only its old label erased: the rebuilt plate where orig differs from it by more than NOISE
    (channel sum) within MARGIN px of the label's ink box (its strokes, shadow and glow), grown by 1 px; every
    other pixel stays as it was, so the file differs from the original only around the lettering."""
    x0, y0, x1, y1 = box
    p, q = orig.load(), base.load()
    w, h = orig.size
    near = [(x, y) for y in range(max(0, y0 - MARGIN), min(h, y1 + MARGIN))
            for x in range(max(0, x0 - MARGIN), min(w, x1 + MARGIN))]
    mask = Image.new('L', orig.size, 0)
    for x, y in near:
        if sum(abs(a - b) for a, b in zip(p[x, y], q[x, y])) > NOISE:
            mask.putpixel((x, y), 255)
    out = orig.copy()
    out.paste(base, (0, 0), mask.filter(ImageFilter.MaxFilter(3)))
    return out


def relabel(orig, text):
    """orig with its label replaced by text, the new label centred where the old one was."""
    base = plate(orig)
    box = x0, y0, x1, y1 = ink_box(orig, base)
    w, h = orig.size
    return erased(orig, base, box), label_alpha(text, SIZE[h], (w, h, (x0 + x1) / 2, (y0 + y1) / 2))


def build(exe, out, background='title'):
    bms = bitmaps(exe)
    os.makedirs(out, exist_ok=True)
    done, pairs = [], []
    for name, text in LABELS.items():
        for s in STATES:
            res = name + s
            orig = dib_image(bms[res])
            if s == 'X' and bms[res] == bms[name + 'U']:  # never greyed out: X repeats U
                new = pairs[-3][2]
            else:
                base, alpha = relabel(orig, text)
                new = compose(base, alpha, s)
            dib = image_dib(new, bms[res])
            with open(os.path.join(out, res + '.bmp'), 'wb') as f:
                f.write(b'BM' + struct.pack('<IHHI', 14 + len(dib), 0, 0, 14 + 40) + dib)
            done.append(res)
            pairs.append((res, orig, new))
    if background != 'keep':
        res = BACKGROUND
        orig = dib_image(bms[res])
        new = title(orig, out)
        dib = image_dib(new, bms[res])
        with open(os.path.join(out, f'{res}.bmp'), 'wb') as f:
            f.write(b'BM' + struct.pack('<IHHI', 14 + len(dib), 0, 0, 14 + 40) + dib)
        done.append(res)
    side_by_side(pairs, os.path.join(out, 'buttons_preview.png'))
    mock(exe, bms, out)
    print(f'{len(done)} bitmaps -> {out}', file=sys.stderr)


def side_by_side(pairs, path):
    """Each state of each button: original on the left, Chinese on the right, at 2x."""
    gap, rows = 6, []
    for res, orig, new in pairs:
        row = Image.new('RGB', (orig.width * 2 + gap, orig.height), 'white')
        row.paste(orig, (0, 0))
        row.paste(new, (orig.width + gap, 0))
        rows.append(row)
    sheet = Image.new('RGB', (rows[0].width + 2 * gap, sum(r.height + gap for r in rows) + gap), 'white')
    y = gap
    for r in rows:
        sheet.paste(r, (gap, y))
        y += r.height + gap
    sheet.resize((sheet.width * 2, sheet.height * 2), Image.NEAREST).save(path)


def layout(exe):
    """{button: (x, y)} from the launcher's main dialog (131): its buttons are owner-drawn and sized to
    the bitmaps, so the template's coordinates are pixels."""
    for t, n, _, b in rsrc.PE(open(exe, 'rb').read(), mapped=False).resources():
        if (t, n) == (RT_DIALOG, 131):
            tokens = rsrc.parse_dialog(n, b)
    pos = {}
    for k, t in enumerate(tokens):
        if isinstance(t, rsrc.Text) and t.text and not t.key.endswith('title') and not t.key.startswith('font-'):
            head = tokens[k - 1]  # DIALOGEX item: helpID, exStyle, style, x, y, cx, cy, id, class ordinal
            assert len(head) == 28, t.key
            pos[t.text] = struct.unpack_from('<hh', head, 12)
    return pos


def mock(exe, bms, out):
    """The launcher's first screen, before and after: background 200 with each button's U state."""
    pos = layout(exe)
    shots = []
    for chinese in (False, True):
        bg = os.path.join(out, '200.bmp')
        screen = Image.open(bg).convert('RGB') if chinese and os.path.exists(bg) else dib_image(bms[200])
        for name, (x, y) in pos.items():
            if chinese and name in LABELS:
                im = Image.open(os.path.join(out, name + 'U.bmp')).convert('RGB')
            else:
                im = dib_image(bms[name + 'U'])
            screen.paste(im, (x, y))
        shots.append(screen)
    both = Image.new('RGB', (shots[0].width * 2 + 10, shots[0].height), 'white')
    both.paste(shots[0], (0, 0))
    both.paste(shots[1], (shots[0].width + 10, 0))
    both.save(os.path.join(out, 'launcher_mock.png'))
    shots[1].save(os.path.join(out, 'launcher_mock_tc.png'))


# ---- background 200 ----------------------------------------------------------------------------------

IMAGE_TC = os.path.join(os.path.dirname(__file__), 'data', 'image_tc.tsv')
FONT_DIRS = ('/System/Library/Fonts', '/System/Library/Fonts/Supplemental', '/Library/Fonts',
             os.path.expanduser('~/Library/Fonts'), '/System/Library/AssetsV2/com_apple_MobileAsset_Font*/*/AssetData')
SUN = (181.5, 124.0)            # centre of the sunburst, fitted to the rays (least variance along each ray)
SUB_BOX = (76, 284, 286, 357)   # "with" and パワーアップキット with its underline, outline and halo
TAG_BOX = (200, 211, 280, 224)  # 歴史シミュレーションゲーム
BLADE_ROWS = (282, 358)         # clean rows above and below SUB_BOX where the blue blade is seen
RULE = 360                      # the gold rule over the bottom panel: the sunburst ends above it
SUB_HALO, TAG_HALO = 5, 2       # erased margin around the lettering (px)
SUB_INK, SUB_RIM = (32, 21, 18), (250, 250, 250)   # face and outline of パワーアップキット, sampled
SHADE = (14, 5, 6)              # the dark halo that keeps the rays off the lettering, sampled
TAG_INK = (250, 248, 240)


def title_rows():
    with open(IMAGE_TC, encoding='utf-8') as f:
        return {r['jp']: r for r in csv.DictReader(f, delimiter='\t') if r['file'] == 'San6WPK_Launcher.exe#200'}


def title_font(r, size):
    for d in FONT_DIRS:
        for path in sorted(glob.glob(os.path.join(d, r['font_file']))):
            for i in range(32):
                try:
                    f = ImageFont.truetype(path, size, index=i)
                except OSError:
                    break
                if f.getname() == (r['font_family'], r['font_style']):
                    return f
    sys.exit(f"font {r['font_family']} {r['font_style']} ({r['font_file']}) not found; on macOS download it in Font Book")


def sat(c):
    return max(c) - min(c)


def lettering(im, box, halo):
    """Pixels to erase: bright neutral pixels (the white lettering and its outline) whose 8-connected piece
    reaches into box, grown by halo. Pieces of the logo (gold, red, blue) are saturated and stay out."""
    p = im.load()
    x0, y0, x1, y1 = box
    bright = {(x, y) for y in range(y0 - 8, y1) for x in range(x0, x1)
              if sum(p[x, y]) > 3 * 150 and sat(p[x, y]) < 60}
    seen, keep = set(), set()
    for q in sorted(bright, key=lambda q: (q[1], q[0])):
        if q in seen:
            continue
        piece, stack = set(), [q]
        while stack:
            c = stack.pop()
            if c in seen or c not in bright:
                continue
            seen.add(c)
            piece.add(c)
            stack += [(c[0] + dx, c[1] + dy) for dx in (-1, 0, 1) for dy in (-1, 0, 1)]
        if any(y >= y0 for _, y in piece):
            keep |= piece
    m = Image.new('L', im.size, 0)
    m.putdata([255 if (x, y) in keep else 0 for y in range(im.height) for x in range(im.width)])
    return m.filter(ImageFilter.MaxFilter(2 * halo + 1)).crop(box).point(lambda v: 255 if v else 0), box


def blade_columns(im):
    """Columns of the vertical blue blade: blue both above and below the subtitle."""
    p = im.load()
    return [x for x in range(im.width) if all(p[x, y][2] > p[x, y][0] + 25 for y in BLADE_ROWS)]


def rebuild(im, hole):
    """Fill hole (set of (x, y)) from the sunburst: each pixel is interpolated between the nearest clean
    points inward and outward along its ray from SUN; the vertical blue blade is interpolated along its
    column. Clean: not in the hole and neither bright nor saturated (no logo, blade or lettering). Rays are
    followed only above RULE: below it lies the plain panel, which would darken the rays near the rule."""
    p = im.load()
    w, h = im.size
    ok = Image.new('L', im.size, 0)
    # the rule and the panel count as clean here only so that the erosion keeps the rows just above the rule
    ok.putdata([255 if y >= RULE or (x, y) not in hole and sat(p[x, y]) < 40 and sum(p[x, y]) < 3 * 150 else 0
                for y in range(h) for x in range(w)])
    ok = ok.filter(ImageFilter.MinFilter(5)).load()  # 2px off the logo's antialiased rims too
    clean = [[ok[x, y] > 0 for x in range(w)] for y in range(h)]

    def sample(fx, fy):
        ix, iy = int(math.floor(fx)), int(math.floor(fy))
        if not (0 <= ix < w - 1 and 0 <= iy < RULE - 1):
            return None
        if not (clean[iy][ix] and clean[iy][ix + 1] and clean[iy + 1][ix] and clean[iy + 1][ix + 1]):
            return None
        ax, ay = fx - ix, fy - iy
        c = [p[ix, iy], p[ix + 1, iy], p[ix, iy + 1], p[ix + 1, iy + 1]]
        wt = [(1 - ax) * (1 - ay), ax * (1 - ay), (1 - ax) * ay, ax * ay]
        return tuple(sum(c[k][i] * wt[k] for k in range(4)) for i in range(3))

    top, bottom = BLADE_ROWS
    blade = blade_columns(im)
    out = {}
    for x, y in sorted(hole, key=lambda q: (q[1], q[0])):
        if x in blade:
            a, b = p[x, top], p[x, bottom]
            t = (y - top) / (bottom - top)
            out[x, y] = tuple(round(a[i] + (b[i] - a[i]) * t) for i in range(3))
            continue
        dx, dy = x - SUN[0], y - SUN[1]
        r = math.hypot(dx, dy)
        ux, uy = dx / r, dy / r
        found = []
        for sgn in (1, -1):
            for k in range(1, 400):
                c = sample(x + sgn * k * ux, y + sgn * k * uy)
                if c:
                    found.append((k, c))
                    break
        assert found, (x, y)
        if len(found) == 2:
            (ka, a), (kb, b) = found
            t = ka / (ka + kb)
            c = tuple(a[i] + (b[i] - a[i]) * t for i in range(3))
        else:
            c = found[0][1]
        out[x, y] = tuple(round(v) for v in c)
    for q, c in out.items():
        p[q] = c
    return blade


def text_alpha(text, f, size, centre, track=0):
    """Antialiased coverage (L, full image size) of text in f (loaded at 4x the target size, which is
    drawn 4x supersampled) centred on centre."""
    ss = 4
    canvas = Image.new('L', (size[0] * ss, size[1] * ss), 0)
    d = ImageDraw.Draw(canvas)
    x = 0
    for c in text:
        d.text((x, 0), c, font=f, fill=255)
        x += f.getlength(c) + track * ss
    l, t, r, b = canvas.getbbox()
    ink = canvas.crop((l, t, r, b))
    big = Image.new('L', canvas.size, 0)
    ox, oy = round(centre[0] * ss - ink.width / 2), round(centre[1] * ss - ink.height / 2)
    big.paste(ink, (ox, oy))
    return big.resize(size, Image.BOX)


def blend(im, alpha, colour, gain=1.0):
    p, a = im.load(), alpha.load()
    for y in range(im.height):
        for x in range(im.width):
            t = min(1.0, a[x, y] * gain / 255)
            if t:
                c = p[x, y]
                p[x, y] = tuple(round(c[i] + (colour[i] - c[i]) * t) for i in range(3))


def grow(alpha, r):
    return alpha.filter(ImageFilter.MaxFilter(2 * r + 1)) if r else alpha


def title(orig, out):
    """Background 200 with the two Japanese lines replaced; writes before/after previews to out."""
    rows = title_rows()
    im = orig.copy()
    hole = set()
    for box, halo in ((SUB_BOX, SUB_HALO), (TAG_BOX, TAG_HALO)):
        m, (x0, y0, _, _) = lettering(orig, box, halo)
        q = m.load()
        hole |= {(x0 + x, y0 + y) for y in range(m.height) for x in range(m.width) if q[x, y]}
    # the logo stays: its coloured strokes (and their 1px rim) are never erased, only the blade is rebuilt
    p, blade = orig.load(), set(blade_columns(orig))
    logo = Image.new('L', orig.size, 0)
    logo.putdata([255 if sat(p[x, y]) >= 50 and x not in blade else 0 for y in range(orig.height) for x in range(orig.width)])
    q = logo.filter(ImageFilter.MaxFilter(3)).load()
    hole = {h for h in hole if not q[h]}
    rebuild(im, hole)
    clean = im.copy()

    sub = rows['パワーアップキット']
    f = title_font(sub, int(sub['size']) * 4)
    a = text_alpha(sub['tc'], f, im.size, (176, 320), int(sub['track']))
    blend(im, grow(a, 3).filter(ImageFilter.GaussianBlur(1.0)), SHADE)    # the rays stop short of it
    blend(im, grow(a, 2).filter(ImageFilter.GaussianBlur(3)), SUB_RIM, 0.45)  # soft light glow
    blend(im, grow(a, 2).filter(ImageFilter.GaussianBlur(0.6)), SUB_RIM)     # white outline
    blend(im, a, SUB_INK)                                                   # dark face
    tag = rows['歴史シミュレーションゲーム']
    f = title_font(tag, int(tag['size']) * 4)
    a = text_alpha(tag['tc'], f, im.size, (238, 218.5), int(tag['track']))
    blend(im, grow(a, 1).filter(ImageFilter.GaussianBlur(0.6)), SHADE, 0.9)
    blend(im, a, TAG_INK)

    crop = (60, 195, 300, 362)
    panels = [s.crop(crop).resize(((crop[2] - crop[0]) * 3, (crop[3] - crop[1]) * 3), Image.NEAREST) for s in (orig, im)]
    sheet = Image.new('RGB', (panels[0].width * 2 + 6, panels[0].height), 'white')
    sheet.paste(panels[0], (0, 0))
    sheet.paste(panels[1], (panels[0].width + 6, 0))
    sheet.save(os.path.join(out, 'title_3x.png'))
    clean.crop(crop).resize(panels[0].size, Image.NEAREST).save(os.path.join(out, 'title_background_3x.png'))
    both = Image.new('RGB', (orig.width * 2 + 6, orig.height), 'white')
    both.paste(orig, (0, 0))
    both.paste(im, (orig.width + 6, 0))
    both.save(os.path.join(out, 'title_before_after.png'))
    return im


def fit(exe):
    """Fit GLOW per state: render the Japanese label in our face over the rebuilt plate and pick the
    glow colour, gain and radius that best reproduce the original (mean absolute error per pixel)."""
    bms = bitmaps(exe)
    for s in STATES:
        cases = []
        for name, text in JP.items():
            orig = dib_image(bms[name + s])
            base, alpha = relabel(orig, text)
            cases.append((orig, base, alpha))
        best = None
        for radius in (1, 2, 3, 4, 6):
            for gain in (0.0, 0.4, 0.8, 1.2, 1.6, 2.4):
                for colour in ((255, 255, 235), (255, 250, 180), (255, 230, 110), (255, 210, 60)):
                    err = n = 0
                    for orig, base, alpha in cases:
                        o, m = orig.load(), compose(base, alpha, s, (colour, gain, radius)).load()
                        w, h = orig.size
                        err += sum(abs(o[x, y][i] - m[x, y][i]) for y in range(h) for x in range(w) for i in range(3))
                        n += w * h * 3
                    if best is None or err / n < best[0]:
                        best = (err / n, colour, gain, radius)
        plain = 0
        for orig, base, alpha in cases:
            o, m = orig.load(), compose(base, alpha, s, ((0, 0, 0), 0.0, 1)).load()
            w, h = orig.size
            plain += sum(abs(o[x, y][i] - m[x, y][i]) for y in range(h) for x in range(w) for i in range(3)) / (w * h * 3)
        print(f'{s}: error {best[0]:.2f} (no glow {plain / len(cases):.2f}) colour {best[1]} gain {best[2]} radius {best[3]}')


if __name__ == '__main__':
    cmd, *args = sys.argv[1:]
    {'build': build, 'fit': fit}[cmd](*args)
