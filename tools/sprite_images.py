"""Japanese lettering in the game's sprite containers, redrawn in Traditional Chinese.

A sprite container (TOSHI.S6, ikbkgnd.s6, IKMODE.S6) is a u32 count, then count 16-byte entries
(offset from the end of the table, size, width, height), then raw 8-bit pixels, uncompressed. The game
draws them with the main-map palette (mainspr.S6, a BMP). Each row of tools/data/sprite_tc.tsv names a
file, one or more entries (the label in its states: up, pressed, greyed), the old and new text and a
style. Entry sizes stay as they are: only pixel bytes change, so the table and every offset stay byte
for byte.

How a label is redrawn:
- the old lettering is found by colour (STYLE pred) inside the label area; the other states of a
  button are the first entry's lettering moved by the offset that fits them best (pressed = +1 down);
- it is erased: on a transparent sprite to the transparent index; on a textured plate by exemplar
  inpainting, each hole pixel copied from the plate pixel whose surroundings match best;
- the new text comes from a bitmap strike (the hand-tuned dots, no antialiasing) of Apple LiGothic at
  16 or 24 px, or Apple LiSung at 24 px for the Ming lettering. The originals use a bold 14-16 dot
  font with strokes about 2 px wide, so the small labels are built in that weight: each glyph's ink is
  cut out of the strike, narrowed to the original's glyph size by dropping its most redundant columns
  and rows (lines that repeat a neighbour first, lines that would close a 1-px gap or delete a 1-px
  stroke last), and emboldened one pixel right and down except next to a gap of 1 or 2 px, so the counters
  of dense glyphs (擊 擒 謠 參) stay open. The 24 px strike, whose strokes are already 2 px,
  narrowed to 17-18 px gives the larger single glyphs without emboldening. The ink is centred on the old
  lettering, or on its first glyph where the style says so;
- face, outline, shadow and highlight take, pixel by pixel, the colour of the nearest original pixel of
  the same part, so gradients, speckle and the greyed state carry over and no new colour appears.
Everything is integer and ordered, so the output is the same on every run.

  python3 -I tools/sprite_images.py <steam dir> <out dir> [<old tc dir>]
writes the changed .S6 files and previews. With the old official Traditional Chinese release's .S6
files, it also checks that no redrawn entry is byte for byte the old release's: those glyphs are a
reference for weight and placement only. Without that directory the check is skipped.
Run with the repo's .venv (Pillow)."""
import csv, glob, os, struct, sys
from PIL import Image, ImageDraw, ImageFont

DATA = os.path.join(os.path.dirname(__file__), 'data', 'sprite_tc.tsv')
PALETTE = 'mainspr.S6'
FONT_DIRS = ('/System/Library/Fonts', '/System/Library/Fonts/Supplemental', '/Library/Fonts',
             os.path.expanduser('~/Library/Fonts'), '/System/Library/AssetsV2/com_apple_MobileAsset_Font*/*/AssetData')
GOTHIC = ('AppleLiGothic-Medium.ttf', 'Apple LiGothic', 'Medium')  # bitmap strikes at 12, 16, 24 px

MIN_PIECE = 5
N8 = ((-1, -1), (0, -1), (1, -1), (-1, 0), (1, 0), (-1, 1), (0, 1), (1, 1))
# px: strike size; bold: 1 widens strokes by 1px to the right; track: extra advance; font: other than GOTHIC;
# cell (instead of bold and track): the bold small-label build, (w, h, embolden, advance): each glyph's ink
# narrowed to at most w x h (None: as struck), emboldened along embolden ('x', 'xy' or ''), glyphs advance
# pixels apart from ink start to ink start;
# pred: which pixels of the original are lettering face; area: x0 y0 x1 y1 where it is looked for;
# anchor 'first': the new ink is centred on the old lettering's first glyph (its leftmost run of columns),
# not on the whole lettering;
# face 'rows': face colour by row (a clean vertical gradient) instead of from the nearest original pixel;
# window, reach: inpainting patch radius and search radius;
# bg: 'clear' (transparent sprite) or 'plate' (inpainted); parts: drawn around the face, in this order,
# each (name, offsets from face pixels, test on original pixels to sample its colours from);
# erase: dilation of the old lettering that is erased on a plate; keep 'common': pixels identical across
# the row's sibling entries (wings around a numeral) stay. On a plate, siblings are entries painted on the
# same plate (戦争 and 戦闘): where their lettering is not, they give the plate under ours.
STYLE = {
    # city names on the strategy map: yellow 16-dot glyphs, 1 px strokes as in the original
    'city': dict(px=16, bold=0, pred='opaque', bg='clear', parts=()),
    # command panel buttons, 32x32 framed stone: light face with a dark drop shadow. The originals are
    # 13 px wide glyphs, 2 px stems and 1-2 px bars, 27 px for two
    'command': dict(px=16, cell=(12, None, 'x', 14), pred='light', area=(2, 6, 29, 26), bg='plate', erase=1,
                    parts=(('shadow', ((1, 1),), 'dark'),)),
    # battle buttons, 32x32 striped plate between two colour bars: 14 px glyphs, 2 px strokes, 29 px for two
    'battle': dict(px=16, cell=(13, None, 'xy', 15), pred='light', area=(1, 4, 31, 28), bg='plate', erase=1,
                   parts=(('shadow', ((1, 1),), 'dark'),)),
    # 24x24 beige key with one dark 17 px glyph
    'key': dict(px=24, cell=(17, 17, '', 0), pred='darkface', area=(3, 3, 21, 22), bg='plate', erase=0, parts=()),
    # 64x32 mode banners (軍議 国政 戦争 戦闘): white 24-dot face, dark outline, drop shadow
    'banner': dict(px=24, bold=0, pred='light', area=(2, 0, 63, 31), bg='plate', erase=2, reach=40,
                   parts=(('ring', N8, 'dark'), ('shadow', ((2, 2), (1, 2), (2, 1)), 'dark'))),
    # duel command captions: white face, black outline; 15 px glyphs with 2 px strokes, 1 px apart
    'duel': dict(px=16, cell=(None, None, 'xy', 16), pred='opaque-light', bg='clear',
                 parts=(('ring', N8, 'dark'),)),
    # duel round numerals between two wings: gold face (each entry its own colours: 参 is yellow, 壱 弐
    # orange), dark outline; one 18 px glyph as the original's
    'round': dict(px=24, cell=(18, 18, '', 0), pred='opaque-light', bg='clear', keep='common', face='rows',
                  parts=(('ring', N8, 'dark'),)),
    # 勝ち抜き戦 wins board: red Ming face lit from the left, shadow right and below, on stone. The count
    # word follows the number in the box, so it stands where the original's first glyph (人) stands
    'wall': dict(px=24, bold=1, face='rows', font=('AppleLiSung-Light.ttf', 'Apple LiSung', 'Light'), pred='red',
                 area=(270, 112, 356, 146), bg='plate', erase=2, window=3, reach=18, anchor='first',
                 parts=(('hilite', ((-1, 0),), 'light'), ('shadow', ((1, 0), (2, 0), (0, 1), (1, 1)), 'dark'))),
}


# ---- container -------------------------------------------------------------------------------------

def read_container(data):
    n, = struct.unpack_from('<I', data)
    base = 4 + 16 * n
    entries = []
    for i in range(n):
        off, size, w, h = struct.unpack_from('<4I', data, 4 + 16 * i)
        assert size == w * h and base + off + size <= len(data), (i, off, size, w, h)
        entries.append((base + off, w, h))
    return entries


def palette(steam):
    im = Image.open(os.path.join(steam, PALETTE))
    assert im.mode == 'P'
    p = im.getpalette()[:768]
    return [tuple(p[3 * i:3 * i + 3]) for i in range(256)]


class Sprite:
    def __init__(self, data, entry, pal):
        self.at, self.w, self.h = entry
        self.px = list(data[self.at:self.at + self.w * self.h])
        self.pal = pal

    def __getitem__(self, xy):
        return self.px[xy[1] * self.w + xy[0]]

    def __setitem__(self, xy, v):
        self.px[xy[1] * self.w + xy[0]] = v

    def inside(self, xy):
        return 0 <= xy[0] < self.w and 0 <= xy[1] < self.h

    def rgb(self, xy):
        return self.pal[self[xy]]

    def lum(self, xy):
        r, g, b = self.rgb(xy)
        return (3 * r + 6 * g + b) // 10

    def copy(self):
        s = object.__new__(Sprite)
        s.__dict__.update(self.__dict__)
        s.px = list(self.px)
        return s

    def image(self, clear=None):
        im = Image.new('RGB', (self.w, self.h))
        im.putdata([(48, 48, 48) if k == clear else self.pal[k] for k in self.px])
        return im


# ---- glyphs ------------------------------------------------------------------------------------------

def font(spec, px):
    file, family, style = spec
    for d in FONT_DIRS:
        for path in sorted(glob.glob(os.path.join(d, file))):
            f = ImageFont.truetype(path, px)
            if f.getname() == (family, style):
                return f
    sys.exit(f'font {family} {style} ({file}) not found; on macOS download it in Font Book')


def strike(text, st, advance):
    """Set of (x, y) ink pixels of text, from the font's bitmap strike (no antialiasing)."""
    px = st['px']
    f = font(st.get('font', GOTHIC), px)
    im = Image.new('L', (advance * len(text) + px + 8, px * 2), 0)
    d = ImageDraw.Draw(im)
    d.fontmode = '1'
    for k, c in enumerate(text):
        d.text((k * advance, 0), c, font=f, fill=255)
    a = im.load()
    # the strikes are binary: anything else means the outline was rasterised instead
    assert all(a[x, y] in (0, 255) for y in range(im.height) for x in range(im.width)), f'no bitmap strike at {px}px'
    return {(x, y) for y in range(im.height) for x in range(im.width) if a[x, y]}


def line_cost(g, c):
    """What dropping column c of the grid g (rows of booleans) loses: a 1-px gap that closes (3), a 1-px
    stroke that vanishes (2), a 2-px run that thins to 1 (1); a column that repeats a neighbour costs 0."""
    cost = 0
    for row in g:
        v, left, right = row[c], c > 0 and row[c - 1], c + 1 < len(row) and row[c + 1]
        if v != left and v != right:
            cost += 2 if v else 3
        elif v:
            a = c
            while a > 0 and row[a - 1]:
                a -= 1
            b = c
            while b + 1 < len(row) and row[b + 1]:
                b += 1
            cost += b - a == 1
    return cost


def narrow(g, w):
    """g with its cheapest columns dropped until it is at most w wide (ties: nearest the middle, then left)."""
    while w is not None and len(g[0]) > w:
        n = len(g[0])
        c = min(range(n), key=lambda c: (line_cost(g, c), abs(2 * c - (n - 1)), c))
        g = [row[:c] + row[c + 1:] for row in g]
    return g


def embolden(pts, axes):
    """Widen strokes by one pixel right ('x') and then down ('y'), except where the gap to the next stroke
    is 1 or 2 px: there the stroke stays as struck, so dense parts keep their 1-px gaps and do not clog."""
    for ax in axes:
        dx, dy = (1, 0) if ax == 'x' else (0, 1)
        pts = pts | {(x + dx, y + dy) for x, y in pts
                     if all((x + k * dx, y + k * dy) not in pts for k in (1, 2, 3))}
    return pts


def text_mask(text, st):
    """Set of (x, y) ink pixels of text in the style's weight."""
    if 'cell' not in st:
        pts = strike(text, st, st['px'] + st.get('track', 0))
        if st['bold']:
            pts |= {(x + 1, y) for x, y in pts}
        return pts
    w, h, axes, advance = st['cell']
    out = set()
    for k, c in enumerate(text):
        ink = strike(c, st, 0)
        assert ink, f'{c}: not in the font'
        xs, ys = [x for x, _ in ink], [y for _, y in ink]
        g = [[(x, y) in ink for x in range(min(xs), max(xs) + 1)] for y in range(min(ys), max(ys) + 1)]
        g = narrow(g, w)
        g = [list(r) for r in zip(*narrow([list(r) for r in zip(*g)], h))]
        # glyphs share the strike's baseline: rows keep their place, columns start at the ink
        top = min(ys)
        out |= {(k * advance + x, top + y) for y, row in enumerate(g) for x, v in enumerate(row) if v}
    return embolden(out, axes)


def first_glyph(face):
    """The face pixels of the leftmost run of columns that hold face pixels."""
    cols = {x for x, _ in face}
    x = min(cols)
    while x + 1 in cols:
        x += 1
    return {p for p in face if p[0] <= x}


def bbox_centre2(pts):
    xs, ys = [x for x, _ in pts], [y for _, y in pts]
    return min(xs) + max(xs), min(ys) + max(ys)  # twice the centre, to stay in integers


def outside(face):
    """Pixels around face reachable from beyond its box without crossing it (4-connected): not counters."""
    xs, ys = [x for x, _ in face], [y for _, y in face]
    x0, y0, x1, y1 = min(xs) - 2, min(ys) - 2, max(xs) + 2, max(ys) + 2
    seen, stack = set(), [(x0, y0)]
    while stack:
        p = stack.pop()
        if p in seen or p in face or not (x0 <= p[0] <= x1 and y0 <= p[1] <= y1):
            continue
        seen.add(p)
        stack += [(p[0] + 1, p[1]), (p[0] - 1, p[1]), (p[0], p[1] + 1), (p[0], p[1] - 1)]
    return seen


def parts_of(face, parts):
    """Face plus the parts drawn around it; a part named 'outer' leaves the counters open."""
    out, used = {'face': set(face)}, set(face)
    for name, offs, _ in parts:
        s = {(x + dx, y + dy) for x, y in face for dx, dy in offs} - used
        if name == 'outer':
            s &= outside(face)
        out[name] = s
        used |= s
    return out


# ---- original lettering ------------------------------------------------------------------------------

def clear_index(sp):
    border = [sp[x, y] for x in range(sp.w) for y in (0, sp.h - 1)] + [sp[x, y] for y in range(sp.h) for x in (0, sp.w - 1)]
    k = max(set(border), key=lambda v: (border.count(v), -v))
    assert sp.pal[k] == (255, 0, 255), f'transparent index {k} is not magenta'
    return k


def is_face(sp, xy, pred, clear):
    k = sp[xy]
    if pred == 'opaque':
        return k != clear
    if pred == 'opaque-light':
        return k != clear and sp.lum(xy) >= 110
    if pred == 'light':
        return sp.lum(xy) > 150
    if pred == 'darkface':
        return sp.lum(xy) < 110
    if pred == 'red':
        r, g, b = sp.rgb(xy)
        return r > g + 50 and r > 90
    raise ValueError(pred)


def part_test(sp, xy, test):
    return {'dark': sp.lum(xy) < 80, 'light': sp.lum(xy) > 150}[test]


def area_of(st, sp):
    return st.get('area', (0, 0, sp.w, sp.h))


def find_face(sp, st, clear, keep):
    """Lettering face pixels; on a plate, light specks of the texture (pieces under MIN_PIECE pixels) are not."""
    x0, y0, x1, y1 = area_of(st, sp)
    pts = {(x, y) for y in range(y0, y1) for x in range(x0, x1)
           if (x, y) not in keep and is_face(sp, (x, y), st['pred'], clear)}
    if st['bg'] != 'plate':
        return pts
    out, seen = set(), set()
    for p in sorted(pts, key=lambda p: (p[1], p[0])):
        if p in seen:
            continue
        piece, stack = set(), [p]
        while stack:
            q = stack.pop()
            if q in seen or q not in pts:
                continue
            seen.add(q)
            piece.add(q)
            stack += [(q[0] + dx, q[1] + dy) for dx, dy in N8]
        if len(piece) >= MIN_PIECE:
            out |= piece
    return out


def best_offset(sp, face, st):
    """Offset of the reference face that fits this state: face pixels lighter (or darker) than the rest."""
    x0, y0, x1, y1 = area_of(st, sp)
    sign = -1 if st['pred'] == 'darkface' else 1
    best = None
    for off in ((0, 0), (0, 1), (1, 1), (1, 0), (-1, 0), (0, -1)):
        f = {(x + off[0], y + off[1]) for x, y in face}
        f = {p for p in f if sp.inside(p)}
        rest = [(x, y) for y in range(y0, y1) for x in range(x0, x1) if (x, y) not in f]
        score = sign * (sum(sp.lum(p) for p in f) * len(rest) - sum(sp.lum(p) for p in rest) * len(f))
        if best is None or score > best[0]:
            best = (score, off)
    return best[1]


# ---- erase -------------------------------------------------------------------------------------------

def dilate(pts, r, sp):
    for _ in range(r):
        pts = pts | {(x + dx, y + dy) for x, y in pts for dx, dy in N8}
    return {p for p in pts if sp.inside(p)}


def inpaint(sp, hole, window=2, reach=12):
    """Exemplar fill: hole pixels, those with the most known neighbours first, each copied from the known
    pixel whose (2*window+1)^2 surroundings best match the target's known surroundings (RGB SSD)."""
    known = [[(x, y) not in hole for x in range(sp.w)] for y in range(sp.h)]
    rgb = [[sp.pal[sp[x, y]] for x in range(sp.w)] for y in range(sp.h)]
    source = [[known[y][x] for x in range(sp.w)] for y in range(sp.h)]  # only original pixels are copied
    todo = set(hole)
    win = [(dx, dy) for dy in range(-window, window + 1) for dx in range(-window, window + 1) if dx or dy]

    def nknown(p):
        return sum(1 for dx, dy in N8 if sp.inside((p[0] + dx, p[1] + dy)) and known[p[1] + dy][p[0] + dx])

    while todo:
        front = max(nknown(p) for p in todo)
        layer = sorted((p for p in todo if nknown(p) == front), key=lambda p: (p[1], p[0]))
        for tx, ty in layer:
            ref = [(dx, dy, rgb[ty + dy][tx + dx]) for dx, dy in win
                   if 0 <= tx + dx < sp.w and 0 <= ty + dy < sp.h and known[ty + dy][tx + dx]]
            best = None
            for sy in range(max(0, ty - reach), min(sp.h, ty + reach + 1)):
                for sx in range(max(0, tx - reach), min(sp.w, tx + reach + 1)):
                    if not source[sy][sx]:
                        continue
                    err = n = 0
                    for dx, dy, c in ref:
                        x, y = sx + dx, sy + dy
                        if 0 <= x < sp.w and 0 <= y < sp.h and known[y][x]:
                            d = rgb[y][x]
                            err += (d[0] - c[0]) ** 2 + (d[1] - c[1]) ** 2 + (d[2] - c[2]) ** 2
                            n += 1
                    if n * 2 < len(ref):
                        continue
                    key = (err * 64 // n + 4096 // n, abs(sx - tx) + abs(sy - ty))
                    if best is None or key < best[0]:
                        best = (key, sx, sy)
            assert best, f'nothing to copy near {tx},{ty}'
            _, sx, sy = best
            sp[tx, ty] = sp[sx, sy]
            rgb[ty][tx] = rgb[sy][sx]
            known[ty][tx] = True
            todo.discard((tx, ty))


# ---- draw --------------------------------------------------------------------------------------------

def nearest_colour(cands, p):
    """Index of the candidate pixel nearest to p (cands: list of (x, y, index), scan order breaks ties)."""
    return min(cands, key=lambda c: (c[0] - p[0]) ** 2 + (c[1] - p[1]) ** 2)[2]


def hole_of(sp, st, face0):
    """Pixels erased on a plate: the old lettering with its outline and shadow, dilated."""
    hole = set()
    for pts in parts_of(face0, st['parts']).values():
        hole |= pts
    return dilate(hole, st['erase'], sp)


def row_colour(cands, y):
    """The commonest index (lowest on a tie) of the candidate row nearest to y: a clean vertical gradient."""
    row = min({c[1] for c in cands}, key=lambda r: (abs(r - y), r))
    ks = [c[2] for c in cands if c[1] == row]
    return min(set(ks), key=lambda k: (-ks.count(k), k))


def redraw(orig, st, text, face0, clear, keep, place, donors=()):
    """orig with the lettering face0 replaced by text, ink centred at place (twice the centre).
    donors: (sprite, hole) of entries drawn on the very same plate; where their lettering is not, their
    pixels are the plate itself."""
    out = orig.copy()
    old = parts_of(face0, st['parts'])
    samples = {'face': [(x, y, orig[x, y]) for x, y in sorted(face0, key=lambda p: (p[1], p[0]))]}
    for name, _, test in st['parts']:
        samples[name] = [(x, y, orig[x, y]) for x, y in sorted(old[name], key=lambda p: (p[1], p[0]))
                         if orig.inside((x, y)) and (x, y) not in keep and part_test(orig, (x, y), test)]
        assert samples[name], f'no {name} pixels to take colours from'

    if st['bg'] == 'clear':
        x0, y0, x1, y1 = area_of(st, orig)
        for y in range(y0, y1):
            for x in range(x0, x1):
                if (x, y) not in keep:
                    out[x, y] = clear
    else:
        hole = hole_of(orig, st, face0)
        for sib, sib_hole in donors:
            for p in sorted(hole - sib_hole):
                out[p] = sib[p]
            hole &= sib_hole
        inpaint(out, hole, st.get('window', 2), st.get('reach', 12))

    new = text_mask(text, st)
    cx, cy = bbox_centre2(new)
    dx, dy = (place[0] - cx) // 2, (place[1] - cy) // 2
    new = {(x + dx, y + dy) for x, y in new}
    parts = parts_of(new, st['parts'])
    for name in [n for n, _, _ in reversed(st['parts'])] + ['face']:
        for p in sorted(parts[name], key=lambda p: (p[1], p[0])):
            if out.inside(p) and p not in keep:
                if name == 'face' and st.get('face') == 'rows':
                    out[p] = row_colour(samples['face'], p[1])
                else:
                    out[p] = nearest_colour(samples[name], p)
            elif not out.inside(p) and name == 'face':
                sys.exit(f'{text}: glyph pixel {p} outside the {orig.w}x{orig.h} sprite')
    return out


# ---- table -------------------------------------------------------------------------------------------

def rows():
    with open(DATA, encoding='utf-8') as f:
        return [r for r in csv.DictReader(f, delimiter='\t') if r['file'] and not r['file'].startswith('#')]


def not_old_tc(name, body, entries, ids, old_tc):
    """No redrawn entry may be byte for byte the old official release's; skipped without its files."""
    path = old_tc and os.path.join(old_tc, name)
    if not path or not os.path.isfile(path):
        print(f'{name}: no old release copy, byte check against it skipped', file=sys.stderr)
        return
    old = open(path, 'rb').read()
    old_entries = read_container(old)
    for i in ids:
        at, w, h = entries[i]
        o_at, o_w, o_h = old_entries[i]
        assert body[at:at + w * h] != old[o_at:o_at + o_w * o_h], f'{name} #{i} is the old release\'s pixels'


def build(steam, out, old_tc=None):
    pal = palette(steam)
    os.makedirs(out, exist_ok=True)
    by_file = {}
    for r in rows():
        by_file.setdefault(r['file'], []).append(r)
    for name, rs in by_file.items():
        data = open(os.path.join(steam, name), 'rb').read()
        entries = read_container(data)
        body = bytearray(data)
        shots, redrawn = [], []
        for r in rs:
            st = STYLE[r['style']]
            ids = [int(v) for v in r['entries'].split()]
            sprites = [Sprite(data, entries[i], pal) for i in ids]
            ref = sprites[0]
            clear = clear_index(ref) if st['bg'] == 'clear' else None
            keep = set()
            if st.get('keep') == 'common':
                sib = [Sprite(data, entries[int(i)], pal) for i in r['siblings'].split()]
                keep = {(x, y) for y in range(ref.h) for x in range(ref.w)
                        if ref[x, y] != clear and all(s[x, y] == ref[x, y] for s in sib)}
            face = find_face(ref, st, clear, keep)
            assert face, f'{name} {ids[0]}: no lettering found'
            donors = []
            if st['bg'] == 'plate' and r['siblings']:
                hole = hole_of(ref, st, face)
                for i in r['siblings'].split():
                    sib = Sprite(data, entries[int(i)], pal)
                    sib_hole = dilate(hole_of(sib, st, find_face(sib, st, clear, keep)), 1, sib)  # and its fringe
                    both = [(x, y) for y in range(ref.h) for x in range(ref.w) if (x, y) not in hole | sib_hole]
                    same = sum(ref[p] == sib[p] for p in both)
                    assert same * 10 >= len(both) * 9, f'{name} {ids[0]} and {i} are not on the same plate ({same}/{len(both)})'
                    donors.append((sib, sib_hole))
            place = bbox_centre2(first_glyph(face) if st.get('anchor') == 'first' else face)
            for i, sp in zip(ids, sprites):
                off = (0, 0) if sp is ref else best_offset(sp, face, st)
                f = {(x + off[0], y + off[1]) for x, y in face if sp.inside((x + off[0], y + off[1]))}
                new = redraw(sp, st, r['tc'], f, clear, keep, (place[0] + 2 * off[0], place[1] + 2 * off[1]),
                             donors if sp is ref else ())
                body[sp.at:sp.at + sp.w * sp.h] = bytes(new.px)
                redrawn.append(i)
                shots.append((f'{i} {r["jp"]}>{r["tc"]}', sp.image(clear), new.image(clear)))
                print(f'{name} #{i}: {r["jp"]} -> {r["tc"]} (offset {off})', file=sys.stderr)
        assert len(body) == len(data) and body[:entries[0][0]] == data[:entries[0][0]]
        not_old_tc(name, body, entries, redrawn, old_tc)
        with open(os.path.join(out, name), 'wb') as f:
            f.write(body)
        preview(shots, os.path.join(out, f'preview_{name}.png'))


def preview(shots, path, zoom=3):
    """Before (left) and after (right) of every changed entry, at zoom x."""
    gap = 4
    cw = max(b.width for _, b, _ in shots) * zoom
    rows = []
    for label, before, after in shots:
        h = before.height * zoom
        row = Image.new('RGB', (cw * 2 + gap * 3, h + gap), (255, 255, 255))
        row.paste(before.resize((before.width * zoom, h), Image.NEAREST), (gap, 0))
        row.paste(after.resize((after.width * zoom, h), Image.NEAREST), (cw + gap * 2, 0))
        rows.append(row)
    cols = max(1, min(4, 2400 // rows[0].width))
    per = (len(rows) + cols - 1) // cols
    colw, colh = rows[0].width, [sum(r.height for r in rows[c * per:(c + 1) * per]) for c in range(cols)]
    sheet = Image.new('RGB', (colw * cols, max(colh)), (255, 255, 255))
    for c in range(cols):
        y = 0
        for r in rows[c * per:(c + 1) * per]:
            sheet.paste(r, (c * colw, y))
            y += r.height
    sheet.save(path)


if __name__ == '__main__':
    if len(sys.argv) not in (3, 4):
        sys.exit(__doc__)
    build(*sys.argv[1:])
