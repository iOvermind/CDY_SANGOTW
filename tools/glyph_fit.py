"""Small bitmap glyphs (about 15x15) from an outline font, with no stroke lost and no gap filled in.

Box-averaging a glyph down to 15 px drops thin strokes (a 0.6 px horizontal averages below any level)
and fills narrow gaps (two strokes 1 px apart become one blob). Here every cell is decided from three
pictures of the glyph drawn K times larger:
  the skeleton of the ink (Zhang-Suen thinning): a cell a stroke's centre line crosses is always ink,
    so every stroke keeps at least one pixel;
  the skeleton of the paper: a cell the centre line of a gap crosses, and no stroke's, is always paper,
    so strokes that are apart stay apart;
  the coverage: the other cells are ink when at least LEVEL of them is.
One scale is used for the whole set and both directions (fit()), so the face keeps its proportions
(隸書 stays wide and flat), 一 stays a line and every character keeps its size relative to the others.
Strokes are moved onto the grid by less than a pixel, so no part of a character changes place.

check() compares the strokes (8-connected ink pieces) and the closed counters (4-connected paper not
reaching the edge) of the large glyph and the small one: a difference is a stroke broken or lost, or a
counter filled. Pure Python and Pillow."""
from PIL import Image, ImageDraw

K = 12          # the large glyph is K times the small one
LEVEL = 1.01    # coverage above which an undecided cell is ink: never, strokes are one pixel wide like hand-drawn ones
TOUCH = K // 3  # centre-line pixels a cell needs to count as crossed
MOVE = 0.75     # the farthest (in small pixels) a stroke is moved to sit on the grid


def large(ch, font):
    """The glyph's ink, cropped to its box: (width, height, set of (x, y))."""
    box = font.getbbox(ch)
    w, h = max(1, box[2] - box[0]), max(1, box[3] - box[1])
    im = Image.new('L', (w, h), 0)
    ImageDraw.Draw(im).text((-box[0], -box[1]), ch, fill=255, font=font)
    px = im.load()
    return w, h, {(x, y) for y in range(h) for x in range(w) if px[x, y] >= 128}


def fit(chars, font, box=(15, 15)):
    """(sx, sy): one scale for every character so the widest or the tallest just fills box * K."""
    dims = [large(c, font)[:2] for c in set(chars) if c.strip()]
    s = min(box[0] * K / max(w for w, _ in dims), box[1] * K / max(h for _, h in dims))
    return s, s  # one scale both ways: the face keeps its proportions (隸書 stays wide and flat)


def thin(ink):
    """Zhang-Suen thinning of a set of pixels."""
    ink = set(ink)
    nb = ((0, -1), (1, -1), (1, 0), (1, 1), (0, 1), (-1, 1), (-1, 0), (-1, -1))  # P2..P9
    while True:
        changed = False
        for step in (0, 1):
            drop = []
            for x, y in ink:
                p = [(x + dx, y + dy) in ink for dx, dy in nb]
                b = sum(p)
                if not 2 <= b <= 6:
                    continue
                if sum(not p[i] and p[(i + 1) % 8] for i in range(8)) != 1:
                    continue
                if step == 0 and (p[0] and p[2] and p[4] or p[2] and p[4] and p[6]):
                    continue
                if step == 1 and (p[0] and p[2] and p[6] or p[0] and p[4] and p[6]):
                    continue
                drop.append((x, y))
            if drop:
                ink.difference_update(drop)
                changed = True
        if not changed:
            return ink


def prune(bone, length):
    """bone without the spurs: branches from an end to a fork shorter than length (the bumps of a thick
    stroke's outline, such as 隸書's 蠶頭燕尾, each grow one)."""
    bone = set(bone)
    nb = lambda p: [(p[0] + dx, p[1] + dy) for dx in (-1, 0, 1) for dy in (-1, 0, 1) if (dx or dy) and (p[0] + dx, p[1] + dy) in bone]
    for _ in range(3):
        cut = []
        for e in [p for p in bone if len(nb(p)) == 1]:
            path, prev, cur = [e], None, e
            while True:
                nxt = [q for q in nb(cur) if q != prev and q not in path]
                if len(nxt) != 1 or len(nb(nxt[0])) > 2:
                    fork = len(nxt) == 1
                    break
                prev, cur = cur, nxt[0]
                path.append(cur)
                if len(path) > length:
                    fork = False
                    break
            if fork and len(path) <= length:
                cut += path
        if not cut:
            break
        bone.difference_update(cut)
    return bone


def stems(bone, axis, size):
    """Centres (in large pixels) of the horizontal (axis 1) or vertical (axis 0) strokes: rows where many
    centre-line pixels run along the row."""
    d = (1, 0) if axis == 1 else (0, 1)
    count = [0] * size
    for x, y in bone:
        if (x + d[0], y + d[1]) in bone or (x - d[0], y - d[1]) in bone:
            count[(x, y)[axis]] += 1
    out, k = [], 0
    while k < size:
        if count[k] >= 1.5 * K:
            j = k
            while j + 1 < size and max(count[j + 1:j + 3] or [0]) >= 1.5 * K:
                j += 1
            run = range(k, j + 1)
            out.append(sum(i * count[i] for i in run) / sum(count[i] for i in run))
            k = j + 1
        else:
            k += 1
    return out


def snap(centres, n):
    """A row (0..n-1) for each stroke, in order: moved at most MOVE rows from where it falls (so the
    character keeps its shape), with a row of paper between strokes where that allows (touching costs
    3 rows of distance, sharing a row 5)."""
    want = [c / K - 0.5 for c in centres]
    if not want:
        return []
    inf = float('inf')
    move = lambda r, w: abs(r - w) if abs(r - w) <= MOVE else 100 + abs(r - w)
    best = [[move(r, want[0]), None] for r in range(n)]
    table = [best]
    for w in want[1:]:
        row = []
        for r in range(n):
            options = [(table[-1][q][0] + {0: 5, 1: 3}.get(r - q, 0), q) for q in range(r + 1) if table[-1][q][0] < inf]
            c, q = min(options) if options else (inf, None)
            row.append([c + move(r, w), q])
        table.append(row)
    r = min(range(n), key=lambda i: table[-1][i][0])
    rows = [r]
    for t in range(len(table) - 1, 0, -1):
        r = table[t][r][1]
        rows.append(r)
    return rows[::-1]


def warp(size, centres, rows):
    """Inverse map: for each large coordinate after warping, the one before, piecewise linear through
    each stroke centre moved to the middle of its row."""
    src = [0] + list(centres) + [size]
    dst = [0] + [(r + 0.5) * K for r in rows] + [size]
    pts = [(d, s) for d, s in zip(dst, src)]
    pts = [p for i, p in enumerate(pts) if i == 0 or p[0] > pts[i - 1][0]]
    out = []
    for t in range(size):
        i = max(j for j in range(len(pts)) if pts[j][0] <= t + 0.5) if t + 0.5 >= pts[0][0] else 0
        i = min(i, len(pts) - 2)
        (d0, s0), (d1, s1) = pts[i], pts[i + 1]
        out.append(int(s0 + (t + 0.5 - d0) * (s1 - s0) / (d1 - d0)))
    return out


def hint(big, W, H, box):
    """big with its horizontal strokes moved to row centres and its vertical ones to column centres."""
    bone = thin(big)
    ys = stems(bone, 1, H)
    xs = stems(bone, 0, W)
    fy = warp(H, ys, snap(ys, box[1]))
    fx = warp(W, xs, snap(xs, box[0]))
    return {(X, Y) for Y in range(H) for X in range(W) if (fx[X], fy[Y]) in big}


_cache = {}


def small(ch, font, scale, box=(15, 15)):
    """({(x, y)} inside box: the glyph's pixels, the large warped glyph); computed once per font and scale."""
    key = (ch, id(font), scale, box)
    if key not in _cache:
        _cache[key] = _small(ch, font, scale, box)
    return _cache[key]


def _small(ch, font, scale, box):
    w, h, ink = large(ch, font)
    sx, sy = scale
    W, H = box[0] * K, box[1] * K
    ox, oy = (W - w * sx) / 2, (H - h * sy) / 2
    big = set()  # ink in the K-times grid: each large pixel stretched by (sx, sy)
    for x, y in ink:
        for X in range(int(ox + x * sx), int(ox + (x + 1) * sx + 0.999)):
            for Y in range(int(oy + y * sy), int(oy + (y + 1) * sy + 0.999)):
                if 0 <= X < W and 0 <= Y < H:
                    big.add((X, Y))
    big = hint(big, W, H, box)
    paper = {(x, y) for y in range(-1, H + 1) for x in range(-1, W + 1)} - big
    cover, bone, gap = {}, {}, {}
    for X, Y in big:
        c = (X // K, Y // K)
        cover[c] = cover.get(c, 0) + 1
    for X, Y in prune(thin(big), K):
        c = (X // K, Y // K)
        bone[c] = bone.get(c, 0) + 1
    for X, Y in thin(paper):
        if 0 <= X < W and 0 <= Y < H:
            c = (X // K, Y // K)
            gap[c] = gap.get(c, 0) + 1
    out = set()
    for y in range(box[1]):
        for x in range(box[0]):
            c = (x, y)
            k, p = bone.get(c, 0), gap.get(c, 0)
            if k >= TOUCH and k >= p:  # a stroke's centre line, more of it than of a gap's
                out.add(c)
            elif p >= TOUCH or k >= TOUCH:
                continue
            elif cover.get(c, 0) >= LEVEL * K * K:
                out.add(c)
    return out, big


def shape(ink, w, h):
    """(strokes, counters): 8-connected ink pieces, 4-connected paper pieces not touching the edge."""
    def pieces(cells, steps):
        left, n = set(cells), []
        while left:
            todo = [left.pop()]
            seen = set(todo)
            while todo:
                x, y = todo.pop()
                for dx, dy in steps:
                    q = (x + dx, y + dy)
                    if q in left:
                        left.discard(q)
                        seen.add(q)
                        todo.append(q)
            n.append(seen)
        return n
    eight = [(dx, dy) for dx in (-1, 0, 1) for dy in (-1, 0, 1) if dx or dy]
    four = [(1, 0), (-1, 0), (0, 1), (0, -1)]
    paper = {(x, y) for y in range(h) for x in range(w)} - set(ink)
    edge = lambda p: any(x in (0, w - 1) or y in (0, h - 1) for x, y in p)
    return len(pieces(ink, eight)), sum(not edge(p) for p in pieces(paper, four))


def check(ch, font, scale, box=(15, 15)):
    """(large strokes, counters), (small strokes, counters) of ch."""
    out, big = small(ch, font, scale, box)
    pad = lambda s, d: {(x + d, y + d) for x, y in s}
    return shape(pad(big, 1), box[0] * K + 2, box[1] * K + 2), shape(pad(out, 1), box[0] + 2, box[1] + 2)
