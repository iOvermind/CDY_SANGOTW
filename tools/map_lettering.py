"""City names lettered on a map picture, drawn again in 通格像素黑體 (Tong Pixel Sans 14, SIL OFL 1.1).

San4's and San5's maps letter each city's name under its castle: a face of 1 px strokes, ringed (8 around)
by a dark colour, on San5 also a dark shadow one pixel down and left of the ring. The old glyphs are 1 px
dots about 14x12 on a 16 px pitch. Tong Pixel Sans draws a Han glyph in 13x13 dots with 1 px strokes, so
its glyphs are used as they are, with no scaling (tools/data/fonts/tong_pixel_sans; tools/tong_subset.py).

A name is placed as a whole: its glyphs 16 px apart, its ink centred across the old name's ink, its
bottom row on the old name's bottom row. The castle stands right above the name, and its bottom row can
hold the face colour: the old name's rows are those with face pixels counted up from the bottom row, at
most 14, stopping at a row without any, and a top row whose face pixels are only at the old ink's first
column and 13 columns on (the castle's two corners) is the castle's; so is, when the name already has
its glyphs' most rows, a top row of lone dots (San5's roof edges run down to the name).

The face, ring and shadow colours follow no rule of place or direction (they look painted), so a new
pixel keeps the old colour where it falls on the same part of the old lettering, and elsewhere takes the
part's colours in the old lettering's proportions from a fixed hash of the place. Where the old lettering
was and the new one is not, the terrain is filled in from the outside in, each pixel one of the terrain
pixels in the 5x5 around it (by a fixed hash), so the terrain's speckle carries on."""
import os, zlib

GLYPHS = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'data', 'fonts', 'tong_pixel_sans', 'glyphs.txt')
EM, PITCH = 13, 16
N8 = [(dx, dy) for dy in (-1, 0, 1) for dx in (-1, 0, 1) if dx or dy]


def font():
    """{character: {(x, y)}}, x and y 0-12."""
    out, ch, y = {}, None, 0
    for line in open(GLYPHS, encoding='utf-8').read().split('\n'):
        if line.startswith('U+'):
            ch, y = line.split()[1], 0
            out[ch] = set()
        elif ch and len(line) == EM and set(line) <= {'.', '#'}:
            out[ch] |= {(x, y) for x, c in enumerate(line) if c == '#'}
            y += 1
    return out


class Scheme:
    """The palette indices of a lettering's parts: face, ring and (San5) shadow."""
    def __init__(self, face, ring, shadow=()):
        self.face, self.ring, self.shadow = tuple(face), tuple(ring), tuple(shadow)
        self.all = self.face + self.ring + self.shadow


def parts(face, scheme):
    """The new lettering: [(points, colours)] drawn in this order."""
    ring = {(x + dx, y + dy) for x, y in face for dx, dy in N8} - face
    out = [(face, scheme.face), (ring, scheme.ring)]
    if scheme.shadow:
        out.append(({(x - 1, y + 1) for x, y in ring} - face - ring, scheme.shadow))
    return out[::-1]


def pick(colours, shares, x, y):
    """A colour by a fixed hash of the place, in the given proportions."""
    r = zlib.crc32(b'%d,%d' % (x, y)) / 2 ** 32
    for c, s in zip(colours, shares):
        if r < s:
            return c
        r -= s
    return colours[-1]


def shares(values, scheme):
    """{colours: proportions} of each part's colours among values."""
    out = {}
    for cs in (scheme.face, scheme.ring, scheme.shadow):
        n = [values.count(c) for c in cs]
        out[cs] = [k / max(1, sum(n)) for k in n]
    return out


def redraw(get, put, erase, face, scheme, sh):
    """Replace the lettering inside erase (x0, y0, x1, y1 exclusive) by face, ringed (and shadowed).
    get gives None off the picture."""
    x0, y0, x1, y1 = erase
    new = parts(face, scheme)
    drawn = set().union(*(p for p, _ in new))
    gone = {(x, y) for y in range(y0, y1) for x in range(x0, x1) if get(x, y) in scheme.all} - drawn
    while gone:          # terrain from the terrain around it, outside in: the speckle of the 5x5 around
        done = {}
        for x, y in gone:
            if not any((x + dx, y + dy) not in gone | drawn and get(x + dx, y + dy) not in scheme.all + (None,)
                       for dx, dy in N8):
                continue
            near = sorted(get(x + dx, y + dy) for dy in range(-2, 3) for dx in range(-2, 3)
                          if (x + dx, y + dy) not in gone | drawn and get(x + dx, y + dy) not in scheme.all + (None,))
            done[x, y] = near[zlib.crc32(b'%d,%d' % (x, y)) % len(near)]
        if not done:                              # walled in by the new lettering
            done = {p: scheme.ring[0] for p in gone}
        for (x, y), v in done.items():
            put(x, y, v)
        gone -= set(done)
    for pts, cs in new:
        for x, y in sorted(pts, key=lambda p: (p[1], p[0])):
            put(x, y, get(x, y) if get(x, y) in cs else pick(cs, sh[cs], x, y))


def old_name(get, face, x, y1, n, most=14):
    """The old lettering of a name of n glyphs whose ink starts near column x and ends on row y1 - 1:
    (first ink column, last ink column + 1, top row). Its glyphs are at most `most` rows tall."""
    cols = range(x - 3, x + PITCH * n + 2)
    rows, y = {}, y1 - 1
    while len(rows) < most:
        xs = [c for c in cols if get(c, y) in face]
        if not xs:
            break
        rows[y], y = xs, y - 1
    assert rows and min(rows) < y1 - 10, f'no lettering at {x}, {y1}'
    top = min(rows)
    xa = min(min(xs) for xs in rows.values())
    if set(rows[top]) <= {xa, xa + 13}:           # the castle's corners
        top += 1
    elif len(rows) == most and not any(c + 1 in rows[top] or c in rows[top + 1] for c in rows[top]):
        top += 1                                  # lone dots on the top row: the castle's roof edge
    xs = [c for r in range(top, y1) for c in rows[r]]
    return min(xs), max(xs) + 1, top


def new_name(text, glyphs, x0, x1, y1):
    """The face points of text, centred across x0..x1, its bottom row on y1 - 1."""
    w = PITCH * (len(text) - 1) + EM
    sx, sy = (x0 + x1 - w) // 2, y1 - EM
    return {(sx + PITCH * k + x, sy + y) for k, c in enumerate(text) for x, y in glyphs[c]}


def letter(get, put, labels, scheme_of, glyphs, shadow=0, most=14, boxes=None):
    """Draw every label (text, x, y1) again; scheme_of(label) gives its Scheme. shadow: the old
    lettering's shadow reaches that far left and down; most: the old glyphs' most rows. boxes: the old
    names' (x0, x1, top), as another picture of the same map measured them. Returns the boxes."""
    if boxes is None:
        boxes = [old_name(get, scheme_of(lab).face, lab[1], lab[2], len(lab[0]), most) for lab in labels]
    erase = []
    for lab, (x0, x1, top) in zip(labels, boxes):
        # the ring row above the old top, unless it holds face pixels (then it is the castle's)
        y0 = top - 1 if not any(get(c, top - 1) in scheme_of(lab).face for c in range(x0 - 1, x1 + 1)) else top
        erase.append((x0 - 1 - shadow, y0, x1 + 1, lab[2] + 1 + shadow))
    by = {}
    for lab, (x0, y0, x1, y1) in zip(labels, erase):
        by.setdefault(scheme_of(lab), []).extend(get(x, y) for y in range(y0, y1) for x in range(x0, x1))
    sh = {sc: shares(v, sc) for sc, v in by.items()}
    for lab, (x0, x1, _), area in zip(labels, boxes, erase):
        redraw(get, put, area, new_name(lab[0], glyphs, x0, x1, lab[2]), scheme_of(lab), sh[scheme_of(lab)])
    return boxes
