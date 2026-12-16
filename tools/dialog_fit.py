"""Lay out each dialog for its 繁中 text and write the rects to tools/data/dialog_geometry.tsv, which
build_rsrc.py applies. Starts from the official Taiwan layout where rsrc_official.py imported one
(tools/data/dialog_official_layout.tsv), else the exe's. Measures each translated push button, checkbox,
radio button and static label with the font the DLL's dialogs use (新細明體/細明體, rsrc.FONTS; the MINGLIU
dialogs in 細明體, and statics with figures, which the DLL draws in 細明體 where they fit on one line) at
96 and 144 DPI and keeps the larger need; the report lists the statics with figures that stay 新細明體.
A control that is too narrow grows into free space: to the right, else to the left, else both. It never overlaps another control (except one it already overlapped in that
base layout), stays inside its group box and the dialog. Buttons stacked in a column (same x and width) or a row (same y and size) grow together when
they all can. A control with no free space widens the dialog instead: the controls right of it in its group box
move right, and so does what is in no group box; group boxes and frames across it grow, other group boxes
keeping their contents where they are; dialogs whose controls the game moves itself (PLACED_BY_CODE) never
grow, and what still does not fit is listed. A static with figures that grows gets a dialog unit to spare.
Even margins are not decided here: the DLL measures them at run time (docs/notes/dialog-margins.md).
Usage: python3 -I tools/dialog_fit.py <san6_dump.bin>             (writes the tsv, prints the report)
       python3 tools/dialog_fit.py <san6_dump.bin> --render <dir> <dialog>...   (before/after PNGs; Pillow)"""
import dataclasses, math, os, sys
sys.path.insert(0, os.path.dirname(__file__))
import rsrc
import os
from build_rsrc import GEOMETRY, GEOMETRY_HEADER, MINGLIU, OFFICIAL_LAYOUT, geometry_row, load_geometry, load_tsv
from extract_rsrc import translatable

# Dialogs whose controls San6WPK.exe moves itself (MoveWindow on GetDlgItem, fixed pixel rects): their
# template rects do not last, so they are neither imported nor widened.
PLACED_BY_CODE = {143, 165, 270, 302, 303, 377, 421, 438, 442, 446, 449, 450, 451, 453, 467, 468,
                  472, 473, 474, 475, 476}
# The floating info panels, which the official layout pressed to the left edge (portrait at 3 DLU): every
# control moves right and the panel widens, to this left margin (user, 2026-12-16: the left looked cramped)
LEFT_MARGIN = {277: 8, 299: 8}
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
SS_FRAMES = {4, 5, 6, 7, 8, 9, 0x10, 0x11, 0x12}  # rectangles and frames, black, gray, white, etched


class Font:
    def __init__(self, face, points, dpi):
        self.face, self.ppem = FACE[rsrc.FONTS[face]], round(points * dpi / 72)
        letters = 'ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz'
        self.bx = (self.px(letters) // 26 + 1) // 2  # GdiGetCharDimensions
        self.by = self.ppem  # tmHeight: ascent 820 + descent 204 = one em

    def fixed(self):
        """This font's text in 細明體, in this font's dialog units (statics with figures, san6cht.c
        fixed_face)."""
        f = Font.__new__(Font)
        f.__dict__.update(self.__dict__, face='MingLiU')
        return f

    def advance(self, ch):
        units = ASCII[self.face][ord(ch) - 32] if ' ' <= ch <= '~' else 1024
        return round(units * self.ppem / 1024)

    def px(self, s):
        return sum(map(self.advance, s))

    def to_px(self, dlu):
        return dlu * self.bx // 4  # MapDialogRect truncates (MulDiv rounds; within a pixel)

    def to_dlu(self, px):
        return math.ceil(px * 4 / self.bx)


def figures(c, text):
    """The DLL draws c in 細明體 where its text fits on one line: a static whose text has a figure and no
    Latin letter, or a figure and is right-aligned (san6cht.c figures)."""
    right = c.style & SS_TYPE == 2
    return c.cls == 'static' and any(ch.isascii() and ch.isdigit() for ch in text) and \
        (right or not any(ch.isascii() and ch.isalpha() for ch in text))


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
    if not k or not text.strip() or k == 'push' and c.rect[3] < 8:  # a button that small is a hidden handle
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
        vis = [c.rect for c in self.controls if c.style & 0x10000000 and c.rect[2] > 0]
        self.L0 = min(r[0] for r in vis) if vis else 2
        self.R0 = self.dialog[2] - max(r[0] + r[2] for r in vis) if vis else 2

    def bounds(self, i):
        """(left, right) the control may span: its smallest group box's inside, else the dialog."""
        o = self.orig[i]
        groups = [self.rect[g.index] for g in self.controls
                  if g.index != i and is_group(g) and inside(o, g.rect)]
        if groups:
            g = min(groups, key=lambda r: r[2] * r[3])
            lo, hi = g[0] + 2, g[0] + g[2] - 2
        else:
            lo, hi = self.L0, self.dialog[2] - self.R0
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

    def spread(self, members, width):
        """Widen members to width in place and the dialog with them, by as little as frees the room: the
        controls right of them move right, and the group boxes and frames across that line grow. Inside a
        group box, members move only what shares it: another group box across the line grows with the
        dialog and keeps its contents where they are, and what is in no group box (確定 取消 說明) moves.
        A row of push buttons the line crosses spreads over the new width, its first staying and its last
        moving the whole amount, so its spacing stays even; a picture it crosses moves half, staying
        centred. The amount, or None (all rects as before)."""
        cut = max(self.rect[i][0] + self.rect[i][2] for i in members)
        old, dialog = list(self.rect), self.dialog
        groups = [g.index for g in self.controls if is_group(g)]
        area = lambda g: self.orig[g][2] * self.orig[g][3]
        homes = [g for g in groups if g not in members and all(inside(self.orig[i], self.orig[g]) for i in members)]
        home = min(homes, key=area) if homes else None

        def moves(j):
            """j moves with the line: inside the members' group box, or in no group box the line crosses."""
            if home is None or j != home and inside(self.orig[j], self.orig[home]):
                return True
            tops = [g for g in groups if g == j or inside(self.orig[j], self.orig[g])]
            return not tops or old[max(tops, key=area)][0] >= cut

        rows = {}
        for j, c in enumerate(self.controls):
            if j not in members and kind(c) == 'push' and moves(j):
                rows.setdefault((old[j][1], old[j][2], old[j][3]), []).append(j)
        rank = {}
        for row in rows.values():
            row.sort(key=lambda j: old[j][0])
            if len(row) > 1 and old[row[0]][0] < cut <= old[row[-1]][0]:
                rank.update({j: (k, len(row) - 1) for k, j in enumerate(row)})
        for by in range(1, width - min(self.rect[i][2] for i in members) + GAP + 1):
            for j, (x, y, cx, cy) in enumerate(old):
                c = self.controls[j]
                if j in members:
                    self.rect[j] = (x, y, width, cy)
                elif j in rank:
                    k, n = rank[j]
                    self.rect[j] = (x + round(by * k / n), y, cx, cy)
                elif x >= cut and moves(j):
                    self.rect[j] = (x + by, y, cx, cy)
                elif x < cut < x + cx and (is_group(c) or c.cls == 'static' and c.style & SS_TYPE in SS_FRAMES and moves(j)):
                    self.rect[j] = (x, y, cx + by, cy)
                elif x < cut < x + cx and c.cls == 'VOCtrl' and moves(j):
                    self.rect[j] = (x + by // 2, y, cx, cy)
            self.dialog = dialog[:2] + (dialog[2] + by, dialog[3])
            if all(self.free(j, self.rect[j]) for j in range(len(self.rect)) if self.rect[j] != old[j]):
                return by
        self.rect, self.dialog = old, dialog
        return None


def stack(controls, i):
    """The push buttons aligned with control i, in a column (same x and width) or else a row (same y and
    size), i included; [i] if none."""
    c = controls[i]
    pushes = [d for d in controls if kind(d) == 'push']
    column = [d.index for d in pushes if d.rect[0] == c.rect[0] and d.rect[2] == c.rect[2]]
    row = [d.index for d in pushes if d.rect[1] == c.rect[1] and d.rect[2:] == c.rect[2:]]
    return column if len(column) > 1 else row if len(row) > 1 else [i]


def fit(layout, texts, fonts, spread=True):
    """({index: (rect, reason)}, dialog rect, [(index, reason)] unfixable, controls measured, controls too
    narrow). Rects that change only because the dialog widened have reason 'moved right'."""
    f = Fitter(layout)
    wants = {}
    measured = 0
    for c in layout.controls:
        if kind(c) and translatable(c.text):
            measured += 1
            fixed = figures(c, shown(texts[c.index], c.style, c.cls))
            w = need(c, texts[c.index], [f.fixed() for f in fonts] if fixed else fonts)
            if w:  # figures get a unit to spare: the DLL keeps 細明體 only where its own measure fits
                wants[c.index] = w + fixed
    moved, unfixable, done = {}, [], set()
    for i in sorted(wants):
        if i in done:
            continue
        group = stack(layout.controls, i)
        width = max(wants.get(j, f.rect[j][2]) for j in group)
        tries = [(group, width)] + ([([i], wants[i])] if len(group) > 1 else [])
        for members, w in tries:
            how = ('grow' if f.grow(members, w) else
                   'spread' if spread and (by := f.spread(members, w)) else None)
            if how:
                for j in members:
                    moved[j] = (f'{wants[j]} wide needed' if j in wants else 'no need') + \
                               (f'; one of {len(members)} aligned buttons growing to {w}' if len(members) > 1 else '') + \
                               (f'; no free space, the dialog widens by {by}' if how == 'spread' else '')
                done.update(members)
                break
        else:
            unfixable.append((i, f'needs {wants[i]} wide, has {f.orig[i][2]}; no free space'))
        done.add(i)
    out = {}
    for i, why in moved.items():
        r, o = f.rect[i], f.orig[i]
        side = 'right' if r[0] == o[0] else 'left' if r[0] + r[2] == o[0] + o[2] else 'both sides'
        out[i] = (r, f'{why}; was {o[2]}, grows {side}')
    for i, (r, o) in enumerate(zip(f.rect, f.orig)):
        if i not in out and r != o:
            out[i] = (r, 'moved right' if r[2] == o[2] else 'grows with the dialog')
    return out, f.dialog, unfixable, measured, len(wants)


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


def official(name, layout, base):
    """layout with the rects of base {dialog: {index or None: (id, rect)}} (dialog_official_layout.tsv)."""
    rects = base.get(name, {})
    controls = [dataclasses.replace(c, rect=rects[c.index][1]) if c.index in rects else c
                for c in layout.controls]
    rect = rects.get(None, (None, layout.rect))[1]
    if name in LEFT_MARGIN:
        by = LEFT_MARGIN[name] - min(c.rect[0] for c in controls if c.rect[2] < rect[2])
        controls = [dataclasses.replace(c, rect=(c.rect[0], c.rect[1], c.rect[2] + by, c.rect[3])
                                        if c.rect[2] >= rect[2] else (c.rect[0] + by,) + c.rect[1:])
                    for c in controls]
        rect = rect[:2] + (rect[2] + by, rect[3])
    return dataclasses.replace(layout, controls=controls, rect=rect)


MANUAL = os.path.join(os.path.dirname(GEOMETRY), 'dialog_manual.tsv')


def main(image):
    rows, unfixable, measured, cramped, grown, proportional = [GEOMETRY_HEADER], [], 0, 0, [], []
    base = load_geometry(OFFICIAL_LAYOUT)
    for name, layout, texts in dialogs(image):
        fonts = [Font('ＭＳ 明朝' if name in MINGLIU else layout.face, layout.points, dpi) for dpi in DPIS]
        start = official(name, layout, base)
        moved, dialog, bad, n, narrow = fit(start, texts, fonts, name not in PLACED_BY_CODE)
        measured += n
        cramped += narrow
        if dialog != layout.rect:
            why = 'official' if dialog == start.rect else f'widened by {dialog[2] - start.rect[2]} for its text'
            rows.append(geometry_row(name, None, None, dialog, why))
            if dialog != start.rect:
                grown.append((name, start.rect[2], dialog[2]))
        for c, s in zip(layout.controls, start.controls):
            r, why = moved.get(c.index, (s.rect, 'official'))
            text = shown(texts[c.index], c.style, c.cls)
            if figures(c, text) and ('\n' in text or any(f.fixed().px(text) > f.to_px(r[2]) for f in fonts)):
                proportional.append((name, c.index, text))
            if c.index in moved and s.rect != c.rect:
                why = f'official {s.rect[2]} wide, then: {why}'
            if r != c.rect:
                rows.append(geometry_row(name, c.index, c.id, r, why))
        unfixable += [(name, i, texts[i], why) for i, why in bad]
    # rects set by hand (dialog_manual.tsv, same columns) replace the computed ones of the same control
    manual = open(MANUAL, encoding='utf-8').read().splitlines()[1:]
    keys = {tuple(r.split('\t')[:2]) for r in manual}
    rows = [r for r in rows if tuple(r.split('\t')[:2]) not in keys] + manual
    with open(GEOMETRY, 'w', encoding='utf-8') as f:
        f.write('\n'.join(rows) + '\n')
    print(f'{measured} controls measured, {cramped} too narrow on their base layout, '
          f'{len(rows) - 1} rects written to {GEOMETRY}')
    for name, was, now in grown:
        print(f'dialog {name} widened {was} -> {now}')
    for name, i, text, why in unfixable:
        print(f'unfixable dialog {name} control {i} {text!r}: {why}')
    for name, i, text in proportional:
        print(f'新細明體 figures: dialog {name} control {i} {text!r} does not fit on one line in 細明體')


if __name__ == '__main__':
    if '--render' in sys.argv:
        import dialog_render
        a = sys.argv.index('--render')
        dialog_render.main(sys.argv[1], sys.argv[a + 1], sys.argv[a + 2:])
    else:
        main(*sys.argv[1:])
