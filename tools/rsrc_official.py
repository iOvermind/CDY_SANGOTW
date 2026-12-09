"""The official Taiwan text for every key of tools/data/rsrc_tc.tsv, read from the official exe's resources.

The official exe (work/old_patch/San6_2000.exe, Big5, 1999) has the same MENU, DIALOG and STRINGTABLE
resources as San6WPK.exe, with two differences in structure that this aligns:
  dialogs   controls are matched by control id (dialog 299 lists its controls in another order);
  menu 275  the debug menu has one extra item ("Debug Mode 2" twice), so items after it shift by one.
Anything still unaligned (a control id missing on one side, a different item count) is reported and gets
no official text.
The reviewed result is tools/data/rsrc_review.tsv (id, jp, official, ours_before, decision, tc, note;
decision: official = as is, edited = official with a fix the note gives, ours = official missing or wrong).
Usage: python3 -I tools/rsrc_official.py <san6_dump.bin> <official exe> <out.tsv>
           writes id, jp, official, ours (the current rsrc_tc.tsv) for every rsrc_tc.tsv row
       python3 -I tools/rsrc_official.py --apply
           writes rsrc_review.tsv's tc column into rsrc_tc.tsv"""
import os, struct, sys
sys.path.insert(0, os.path.dirname(__file__))
import rsrc
from build_rsrc import TSV, load_tsv

REVIEW = os.path.join(os.path.dirname(TSV), 'rsrc_review.tsv')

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
    apply() if sys.argv[1:] == ['--apply'] else main(*sys.argv[1:])
