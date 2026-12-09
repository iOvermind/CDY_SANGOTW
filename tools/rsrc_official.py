"""The official Taiwan text for every key of tools/data/rsrc_tc.tsv, read from the official exe's resources.

The official exe (work/old_patch/San6_2000.exe, Big5, 1999) has the same MENU, DIALOG and STRINGTABLE
resources as San6WPK.exe, with two differences in structure that this aligns:
  dialogs   controls are matched by control id (dialog 299 lists its controls in another order);
  menu 275  the debug menu has one extra item ("Debug Mode 2" twice), so items after it shift by one.
Anything still unaligned (a control id missing on one side, a different item count) is reported and gets
no official text.
The reviewed result is tools/data/rsrc_review.tsv (id, jp, official, ours_before, decision, tc, note;
decision: official = as is, edited = official with a fix the note gives, ours = official missing or wrong).
The official exe also lays many dialogs out anew for its longer text. --layout writes those rects to
tools/data/dialog_official_layout.tsv, the base dialog_fit.py fits our text on (see layout() for what it skips).
Usage: python3 -I tools/rsrc_official.py <san6_dump.bin> <official exe> <out.tsv>
           writes id, jp, official, ours (the current rsrc_tc.tsv) for every rsrc_tc.tsv row
       python3 -I tools/rsrc_official.py --apply
           writes rsrc_review.tsv's tc column into rsrc_tc.tsv
       python3 -I tools/rsrc_official.py --layout <san6_dump.bin> <official exe>
           writes tools/data/dialog_official_layout.tsv and lists the dialogs it skips"""
import os, struct, sys
sys.path.insert(0, os.path.dirname(__file__))
import rsrc
from build_rsrc import GEOMETRY_HEADER, OFFICIAL_LAYOUT as LAYOUT, TSV, geometry_row, load_tsv
from dialog_fit import PLACED_BY_CODE, kind

REVIEW = os.path.join(os.path.dirname(TSV), 'rsrc_review.tsv')

# Controls that keep the exe's rect though the official one differs. 203: we keep the 讀音 field the
# official hid, and the official moved 姓/名/字 into its place.
KEEP = {203: set(range(1, 9)) | {51}}
VISIBLE = 0x10000000

MENU_SHIFT = {275: (155, 1)}  # from item 155 on, official item n + 1 is our item n


def control_ids(b):
    """[control id] of a DIALOG / DIALOGEX template, -1 for IDC_STATIC in either width."""
    ex = struct.unpack_from('<HH', b, 0) == (1, 0xffff)
    r = rsrc.Reader(b)
    style = struct.unpack_from('<I', b, 12 if ex else 0)[0]
    r.skip(16 if ex else 8)
    count = r.u16()
    r.skip(8)
    r.sz_or_ord(), r.sz_or_ord(), r.sz()
    if style & 0x40:
        r.skip(6 if ex else 2)
        r.sz()
    ids = []
    for _ in range(count):
        r.p = (r.p + 3) & ~3
        cid = struct.unpack_from('<I' if ex else '<H', b, r.p + (20 if ex else 16))[0]
        ids.append(-1 if cid in (0xffff, 0xffffffff) else cid)
        r.skip(24 if ex else 18)
        r.sz_or_ord(), r.sz_or_ord()
        r.skip(r.u16())
    return ids


def official(image, exe):
    """{key: official text} for the keys that align, and [problems]."""
    ours = {(t, n): (b, tokens) for t, n, _, b, tokens in
            ((t, n, l, b, rsrc.PARSERS[t](n, b)) for t, n, l, b in image.resources() if t in rsrc.PARSERS)}
    theirs = {(t, n): (b, tokens) for t, n, _, b, tokens in
              ((t, n, l, b, rsrc.PARSERS[t](n, b)) for t, n, l, b in exe.resources() if t in rsrc.PARSERS)}
    out, problems = {}, []
    for (rtype, name), (b, tokens) in ours.items():
        if (rtype, name) not in theirs:
            problems.append(f'{rsrc.KINDS[rtype]} {name}: not in the official exe')
            continue
        ob, otokens = theirs[rtype, name]
        mine = [t.key for t in rsrc.texts(tokens)]
        text = {t.key: t.text for t in rsrc.texts(otokens)}
        prefix = f'{rsrc.KINDS[rtype]}-{name}-'
        if rtype == rsrc.RT_DIALOG:
            a, o = control_ids(b), control_ids(ob)
            where = {}
            for i, cid in enumerate(o):
                where.setdefault(cid, []).append(i)
            seen = {}
            for i, cid in enumerate(a):
                k = seen[cid] = seen.get(cid, -1) + 1
                if k < len(where.get(cid, [])):
                    out[prefix + str(i)] = text.get(prefix + str(where[cid][k]), '')
                else:
                    problems.append(f'{prefix}{i}: control id {cid} not in the official dialog')
            out[prefix + 'title'] = text[prefix + 'title']
        elif rtype == rsrc.RT_MENU and name in MENU_SHIFT:
            start, by = MENU_SHIFT[name]
            for key in mine:
                n = int(key.rsplit('-', 1)[1])
                out[key] = text[prefix + str(n + by if n >= start else n)]
            if len(text) != len(mine) + by:
                problems.append(f'menu {name}: {len(text)} official items, {len(mine)} ours')
        elif mine != list(text):
            problems.append(f'{rsrc.KINDS[rtype]} {name}: item keys differ')
        else:
            out.update(text)
    return out, problems


def matched(b, ob):
    """{our control index: official control} by control id, or None if the controls differ."""
    a, o = rsrc.dialog_layout(b).controls, rsrc.dialog_layout(ob).controls
    where, out = {}, {}
    for i, cid in enumerate(control_ids(ob)):
        where.setdefault(cid, []).append(i)
    for i, cid in enumerate(control_ids(b)):
        if not where.get(cid):
            return None
        out[i] = o[where[cid].pop(0)]
    return out if len(a) == len(o) and all(out[i].cls == c.cls for i, c in enumerate(a)) else None


def layout(image, exe):
    """({dialog: {index or None: (id, rect, why)}}, {dialog: why skipped}): the official rects that differ
    from ours. The official exe hides the ﾍﾙﾌﾟ button and fills its gap with the buttons beside it; we
    show it, so a control the official hides keeps our rect, and so do the push buttons in its row or
    column. A label whose official rect is narrower keeps ours unless we use the official text."""
    ours = {n: b for t, n, _, b in image.resources() if t == rsrc.RT_DIALOG}
    theirs = {n: b for t, n, _, b in exe.resources() if t == rsrc.RT_DIALOG}
    table, out, skipped = load_tsv(), {}, {}
    for name, b in ours.items():
        mine, ob = rsrc.dialog_layout(b), theirs.get(name)
        m = matched(b, ob) if ob else None
        if m is None:
            skipped[name] = 'its controls differ from the official dialog\'s'
            continue
        orect = rsrc.dialog_layout(ob).rect
        moved = [c for c in mine.controls if m[c.index].rect != c.rect]
        if not moved and orect == mine.rect:
            continue
        if not any(kind(c) and c.text for c in moved):
            skipped[name] = 'nothing with text moved (only pictures, lists, video or the bare frame)'
            continue
        if name in PLACED_BY_CODE:
            skipped[name] = 'the game moves its controls itself'
            continue
        keep = set(KEEP.get(name, ()))
        for c in mine.controls:
            if (c.style ^ m[c.index].style) & VISIBLE:
                keep.add(c.index)
                if kind(c) == 'push':
                    keep.update(d.index for d in mine.controls if kind(d) == 'push' and (
                        abs(d.rect[1] - c.rect[1]) <= 2 and d.rect[3] == c.rect[3] or
                        d.rect[0] == c.rect[0] and d.rect[2] == c.rect[2]))
            text = table.get(f'dialog-{name}-{c.index}', (None, c.text))[1]
            if kind(c) and text != m[c.index].text and m[c.index].rect[2] < c.rect[2]:
                keep.add(c.index)
        rows = {i: (c.id, m[i].rect, 'official') for i, c in enumerate(mine.controls)
                if i not in keep and m[i].rect != c.rect}
        if orect != mine.rect:
            rows[None] = (None, orect, 'official')
        if rows:
            out[name] = rows
    return out, skipped


def write_layout(dump, exe):
    image = rsrc.open_image(dump)
    rows, skipped = layout(image, rsrc.open_image(exe))
    order = lambda kv: -1 if kv[0] is None else kv[0]  # the dialog's own rect first
    lines = [GEOMETRY_HEADER] + [geometry_row(name, i, cid, r, why) for name in sorted(rows)
                                 for i, (cid, r, why) in sorted(rows[name].items(), key=order)]
    with open(LAYOUT, 'w', encoding='utf-8') as f:
        f.write('\n'.join(lines) + '\n')
    print(f'{len(lines) - 1} rects in {len(rows)} dialogs -> {LAYOUT}', file=sys.stderr)
    for name, why in sorted(skipped.items(), key=lambda kv: str(kv[0])):
        print(f'skipped dialog {name}: {why}', file=sys.stderr)


def main(dump, exe, path):
    found, problems = official(rsrc.open_image(dump), rsrc.open_image(exe))
    table = load_tsv()
    with open(path, 'w', encoding='utf-8') as f:
        f.write('id\tjp\tofficial\tours\n')
        for key, (jp, tc) in table.items():
            cells = [key, jp, found.get(key, ''), tc]
            f.write('\t'.join(c.replace('\n', '\\n') for c in cells) + '\n')
    for p in problems:
        print(p, file=sys.stderr)
    print(f'{len(table)} rows, {sum(1 for k in table if found.get(k))} with official text', file=sys.stderr)


def apply():
    rows = [l.split('\t') for l in open(REVIEW, encoding='utf-8').read().splitlines()[1:] if l]
    with open(TSV, 'w', encoding='utf-8') as f:
        f.write('id\tjp\ttc\n' + ''.join(f'{r[0]}\t{r[1]}\t{r[5]}\n' for r in rows))
    print(f'{len(rows)} rows -> {TSV}', file=sys.stderr)


if __name__ == '__main__':
    if sys.argv[1:] == ['--apply']:
        apply()
    elif sys.argv[1:2] == ['--layout']:
        write_layout(*sys.argv[2:])
    else:
        main(*sys.argv[1:])
