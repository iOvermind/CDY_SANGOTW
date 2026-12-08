"""Traditional Chinese button bitmaps for San6WPK_Launcher.exe.

Each button is a 24-bit BITMAP named <BUTTON><STATE>: GAME is 222x46, the others 222x26. States:
U up, F focus (mouse over), D down, X disabled. The label sits on a plate that is flat along x between
the edge shading, so the plate is rebuilt row by row from the button's own clean columns left and right
of the label, then the Chinese label is drawn the way the Japanese one was: Songti TC, ink colour per
state, a soft light glow behind the strokes in the F and D states. LINKMG (my GAMECITY) stays as is.

  python3 -I tools/launcher_bitmaps.py build <launcher.exe> <out dir>   BMPs, previews, bitmaps.rc
  python3 -I tools/launcher_bitmaps.py fit <launcher.exe>               re-derive GLOW from the originals
Run with the repo's .venv (Pillow)."""
import io, os, struct, sys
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
FONT = ('/System/Library/Fonts/Supplemental/Songti.ttc', 7)  # Songti TC Regular
SS = 4      # supersampling
STROKE = 1  # extra stroke in supersampled pixels: Songti Regular is a touch lighter than the original face
SIZE = {26: (17, 2), 46: (25, 4)}  # button height -> (font px, tracking px), measured on 終了 and ゲーム開始
FLAT = {26: (10, 211), 46: (17, 204)}  # first and last column of the flat plate, inside the edge shading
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


def relabel(orig, text):
    """orig with its label replaced by text, the new label centred where the old one was."""
    base = plate(orig)
    x0, y0, x1, y1 = ink_box(orig, base)
    w, h = orig.size
    return base, label_alpha(text, SIZE[h], (w, h, (x0 + x1) / 2, (y0 + y1) / 2))


def build(exe, out):
    bms = bitmaps(exe)
    os.makedirs(out, exist_ok=True)
    rc, pairs = [], []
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
            rc.append(f'{res} BITMAP "{res}.bmp"')
            pairs.append((res, orig, new))
    with open(os.path.join(out, 'bitmaps.rc'), 'w') as f:
        f.write('\n'.join(rc) + '\n')
    side_by_side(pairs, os.path.join(out, 'buttons_preview.png'))
    mock(exe, bms, out)
    print(f'{len(rc)} bitmaps -> {out}', file=sys.stderr)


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
        screen = dib_image(bms[200])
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
