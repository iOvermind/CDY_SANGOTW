"""Widen dialog controls whose 繁中 text does not fit, and write the new rects to tools/data/dialog_geometry.tsv,
which build_rsrc.py applies. Measures each translated push button, checkbox, radio button and static label with the
font the DLL's dialogs use (新細明體/細明體, rsrc.FONTS) at 96 and 144 DPI and keeps the larger need.
A control that is too narrow grows into free space: to the right, else to the left, else both. It never
overlaps another control (except one it already overlapped in the exe), stays inside its group box and
the dialog. Buttons stacked in a column (same x and width) or a row (same y and size) grow together when
they all can. Controls that cannot grow are listed, not moved.
Usage: python3 -I tools/dialog_fit.py <san6_dump.bin>             (writes the tsv, prints the report)
       python3 tools/dialog_fit.py <san6_dump.bin> --render <dir> <dialog>...   (before/after PNGs; Pillow)"""
import math, os, sys
sys.path.insert(0, os.path.dirname(__file__))
import rsrc
from build_rsrc import GEOMETRY, GEOMETRY_HEADER, load_geometry, load_tsv
from extract_rsrc import translatable

DPIS = (96, 144)  # 144: the 150% scaling the game is tested at

# Advance widths of ' '..'~' in 1/1024 em: PMingLiU's proportional Latin as in PMingLiU-ExtB (mingliub.ttc,
# hmtx), which shares it; MingLiU's Latin is half width. CJK and every other non-ASCII glyph is one em.
# Checked against a 150% screenshot of 徵兵: 「執行武將(B)...」 drew about 106 px, this predicts 107.
ASCII = {
    'PMingLiU': (266, 321, 392, 481, 481, 801, 749, 173, 321, 321, 481, 543, 241, 321, 241, 267, 481, 481, 481,
                 481, 481, 481, 481, 481, 481, 481, 267, 267, 543, 543, 543, 427, 886, 694, 642, 642, 694, 588,
                 535, 694, 694, 321, 374, 694, 588, 855, 694, 694, 535, 694, 642, 535, 588, 694, 694, 908, 694,
                 694, 588, 321, 267, 321, 452, 481, 321, 427, 481, 427, 481, 427, 321, 481, 481, 267, 267, 481,
                 267, 749, 481, 481, 481, 481, 321, 374, 267, 481, 481, 694, 481, 481, 427, 462, 193, 462, 520),
    'MingLiU': (512,) * 95,
}
FACE = {'PMingLiU': 'PMingLiU', 'MingLiU': 'MingLiU', 'MS Shell Dlg': 'PMingLiU'}  # zh-TW: MS Shell Dlg = 新細明體
MARGIN = {'push': 10, 'check': 16, 'static': 0}  # px at 96 DPI: frame, focus rect and 2 px air; box and gap
GAP = 2  # dialog units kept between a grown control and its neighbors, or the exe's gap if smaller

BS_TYPE, BS_PUSHLIKE, BS_MULTILINE, BS_BITMAP_ICON = 0xf, 0x1000, 0x2000, 0xc0
SS_TYPE, SS_NOPREFIX, SS_CENTERIMAGE = 0x1f, 0x80, 0x200


class Font:
    def __init__(self, face, points, dpi):
        self.face, self.ppem = FACE[rsrc.FONTS[face]], round(points * dpi / 72)
        letters = 'ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz'
        self.bx = (self.px(letters) // 26 + 1) // 2  # GdiGetCharDimensions
        self.by = self.ppem  # tmHeight: ascent 820 + descent 204 = one em

    def advance(self, ch):
        units = ASCII[self.face][ord(ch) - 32] if ' ' <= ch <= '~' else 1024
        return round(units * self.ppem / 1024)

    def px(self, s):
        return sum(map(self.advance, s))

    def to_px(self, dlu):
        return dlu * self.bx // 4  # MapDialogRect truncates (MulDiv rounds; within a pixel)

    def to_dlu(self, px):
        return math.ceil(px * 4 / self.bx)


def kind(c):
    """'push', 'check' or 'static' for a control whose text Windows draws in one box; None otherwise."""
    if c.cls == 'button':
        t = c.style & BS_TYPE
        if c.style & BS_BITMAP_ICON or t in (7, 11):  # group box, owner draw
            return None
        return 'push' if t in (0, 1) or c.style & BS_PUSHLIKE else 'check' if t in (2, 3, 4, 5, 6, 9) else None
    if c.cls == 'static' and c.style & SS_TYPE in (0, 1, 2, 0xb, 0xc):
        return 'static'
    return None


def shown(text, style, cls):
    """The text as drawn: one '&' marks the next character for underlining, '&&' draws '&'."""
    if cls == 'static' and style & SS_NOPREFIX:
        return text
    return text.replace('&&', '\0').replace('&', '').replace('\0', '&')


def need(c, text, fonts):
    """The width in dialog units c needs for text, or None if it fits already or cannot be measured."""
    k = kind(c)
    if not k or not text.strip():
        return None
    lines = shown(text, c.style, c.cls).split('\n')
    wrap = k == 'static' and not c.style & SS_CENTERIMAGE and c.style & SS_TYPE in (0, 1, 2)
    want = 0
    for f in fonts:
        widths = [f.px(s) + MARGIN[k] * f.ppem // 12 for s in lines]
        if wrap:  # a wrapping static fits if its wrapped lines fit its height (CJK breaks anywhere)
            room = max(1, f.to_px(c.rect[3]) // f.by)
            if sum(max(1, math.ceil(w / max(1, f.to_px(c.rect[2])))) for w in widths) <= room:
                continue
        want = max(want, max(f.to_dlu(w) for w in widths))
    return want if want > c.rect[2] else None


def overlaps(a, b):
    return a[0] < b[0] + b[2] and b[0] < a[0] + a[2] and a[1] < b[1] + b[3] and b[1] < a[1] + a[3]


def gap(a, b):
    """The horizontal space between a and b."""
    return max(b[0] - a[0] - a[2], a[0] - b[0] - b[2])


def widen(r, by):
    return r[0] - by, r[1], r[2] + 2 * by, r[3]


def inside(a, b):
    return b[0] <= a[0] and b[1] <= a[1] and a[0] + a[2] <= b[0] + b[2] and a[1] + a[3] <= b[1] + b[3]


def is_group(c):
    return c.cls == 'button' and c.style & BS_TYPE == 7


class Fitter:
    """The rects of one dialog as controls grow; rect[i] is current, orig[i] the exe's."""

    def __init__(self, layout):
        self.controls, self.dialog = layout.controls, layout.rect
        self.orig = [c.rect for c in self.controls]
        self.rect = list(self.orig)

    def bounds(self, i):
        """(left, right) the control may span: its smallest group box's inside, else the dialog."""
        o = self.orig[i]
        groups = [g.rect for g in self.controls if g.index != i and is_group(g) and inside(o, g.rect)]
        if groups:
            g = min(groups, key=lambda r: r[2] * r[3])
            lo, hi = g[0] + 2, g[0] + g[2] - 2
        else:
            lo, hi = 2, self.dialog[2] - 2
        return min(lo, o[0]), max(hi, o[0] + o[2])

    def free(self, i, r):
        """r may hold control i: in bounds, and GAP clear of every control but containers and controls i
        overlapped in the exe."""
        lo, hi = self.bounds(i)
        if r[0] < lo or r[0] + r[2] > hi:
            return False
        for j, other in enumerate(self.rect):
            if j == i or overlaps(self.orig[i], self.orig[j]):
                continue
            if is_group(self.controls[j]) and inside(self.orig[i], self.orig[j]):
                continue
            if overlaps(widen(r, min(GAP, max(0, gap(self.orig[i], self.orig[j])))), other):
                return False
        return True

    def grow(self, members, width):
        """Widen members to width with one shift for all: right first, then left, then split. True if placed."""
        grow, old = width - self.rect[members[0]][2], {i: self.rect[i] for i in members}
        for s in [0, grow] + sorted(range(1, grow), key=lambda s: abs(2 * s - grow)):
            for i, (x, y, _, cy) in old.items():
                self.rect[i] = (x - s, y, width, cy)
            if all(self.free(i, self.rect[i]) for i in members):
                return True
        for i, r in old.items():
            self.rect[i] = r
        return False


def stack(controls, i):
    """The push buttons aligned with control i, in a column (same x and width) or else a row (same y and
    size), i included; [i] if none."""
    c = controls[i]
    pushes = [d for d in controls if kind(d) == 'push']
    column = [d.index for d in pushes if d.rect[0] == c.rect[0] and d.rect[2] == c.rect[2]]
    row = [d.index for d in pushes if d.rect[1] == c.rect[1] and d.rect[2:] == c.rect[2:]]
    return column if len(column) > 1 else row if len(row) > 1 else [i]


def fit(layout, texts, fonts):
    """({index: (rect, reason)}, [(index, reason)] unfixable, controls measured, controls too narrow)."""
    f = Fitter(layout)
    wants = {}
    measured = 0
    for c in layout.controls:
        if kind(c) and translatable(c.text):
            measured += 1
            w = need(c, texts[c.index], fonts)
            if w:
                wants[c.index] = w
    moved, unfixable, done = {}, [], set()
    for i in sorted(wants):
        if i in done:
            continue
        group = stack(layout.controls, i)
        width = max(wants.get(j, f.rect[j][2]) for j in group)
        if len(group) > 1 and f.grow(group, width):
            for j in group:
                moved[j] = (f'{wants[j]} wide needed' if j in wants else 'no need') + \
                           f'; one of {len(group)} aligned buttons growing to {width}'
            done.update(group)
            continue
        if f.grow([i], wants[i]):
            moved[i] = f'{wants[i]} wide needed'
        else:
            unfixable.append((i, f'needs {wants[i]} wide, has {f.orig[i][2]}; no free space'))
        done.add(i)
    out = {}
    for i, why in moved.items():
        r, o = f.rect[i], f.orig[i]
        side = 'right' if r[0] == o[0] else 'left' if r[0] + r[2] == o[0] + o[2] else 'both sides'
        out[i] = (r, f'{why}; was {o[2]}, grows {side}')
    return out, unfixable, measured, len(wants)


def dialogs(image):
    """[(name, layout, texts)] with each control's 繁中 text (the exe's where it has no translation)."""
    table = load_tsv()
    out = []
    for rtype, name, _, b in rsrc.open_image(image).resources():
        if rtype != rsrc.RT_DIALOG:
            continue
        layout = rsrc.dialog_layout(b)
        texts = [table[f'dialog-{name}-{c.index}'][1] if translatable(c.text) else c.text for c in layout.controls]
        out.append((name, layout, texts))
    return out


def main(image):
    rows, unfixable, measured, cramped = [GEOMETRY_HEADER], [], 0, 0
    for name, layout, texts in dialogs(image):
        fonts = [Font(layout.face, layout.points, dpi) for dpi in DPIS]
        moved, bad, n, narrow = fit(layout, texts, fonts)
        measured += n
        cramped += narrow
        for i, (r, why) in sorted(moved.items()):
            rows.append('\t'.join(map(str, (name, i, layout.controls[i].id, *r, why))))
        unfixable += [(name, i, texts[i], why) for i, why in bad]
    with open(GEOMETRY, 'w', encoding='utf-8') as f:
        f.write('\n'.join(rows) + '\n')
    print(f'{measured} controls measured, {cramped} too narrow, {len(rows) - 1} rects written to {GEOMETRY}')
    for name, i, text, why in unfixable:
        print(f'unfixable dialog {name} control {i} {text!r}: {why}')


if __name__ == '__main__':
    if '--render' in sys.argv:
        import dialog_render
        a = sys.argv.index('--render')
        dialog_render.main(sys.argv[1], sys.argv[a + 1], sys.argv[a + 2:])
    else:
        main(*sys.argv[1:])
