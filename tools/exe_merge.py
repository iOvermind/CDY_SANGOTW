"""Merge the reviewed exe-string batches into the data the build uses.

Inputs: the draft (exe_draft.py) and the reviewed batches (rva, jp, decision, tc, source, note).
Writes work/review/exe_review.tsv (every reviewed row: rva, jp, official, source, decision, tc, note)
and appends each new `tc` row to tools/data/exe_tc.tsv (existing rows stay first and unchanged, so the
字碼表 keeps its codes). Rows whose official/tc only differ from jp by nothing are skipped.

Usage: python3 -I tools/exe_merge.py <exe_draft.tsv> <out_1.tsv>..."""
import os, sys
sys.path.insert(0, os.path.dirname(__file__))
import exe_tc, jptable

REVIEW = jptable.EXE_REVIEW


def rows(path):
    lines = open(path, encoding='utf-8').read().splitlines()
    head = lines[0].split('\t')
    return [dict(zip(head, l.split('\t'))) for l in lines[1:] if l]


def main(draft, *outs):
    official = {r['rva']: r for r in rows(draft)}
    reviewed = [r for o in outs for r in rows(o)]
    existing = {f'{rva:06X}': tc.replace('\n', '\\n') for rva, _, tc in exe_tc.load()}
    have = {int(rva, 16) for rva in existing}
    new, errors = [], []
    for r in reviewed:
        d = official.get(r['rva'])
        if d is None or d['jp'] != r['jp']:
            errors.append(f"{r['rva']}: jp differs from the draft")
            continue
        if r['decision'] == 'tc' and int(r['rva'], 16) not in have and r['tc'] != r['jp']:
            new.append(f"{r['rva']}\t{r['jp']}\t{r['tc']}")
    if errors:
        sys.exit('\n'.join(errors))
    os.makedirs(os.path.dirname(REVIEW), exist_ok=True)
    with open(REVIEW, 'w', encoding='utf-8') as f:
        f.write('rva\tjp\tofficial\tsource\tdecision\ttc\tnote\n')
        for r in sorted(reviewed, key=lambda r: r['rva']):
            d, tc = official[r['rva']], existing.get(r['rva'], r['tc'])
            note = r['note'] if tc == r['tc'] else f"已有決定（exe_tc.tsv）；審閱提案 {r['tc']}"
            f.write('\t'.join([r['rva'], r['jp'], d['official'], r['source'], r['decision'], tc, note]) + '\n')
    jptable.write(exe_tc.TSV, jptable.read(exe_tc.TSV) + ''.join(line + '\n' for line in new))
    print(f'{len(reviewed)} reviewed, {len(new)} rows added to exe_tc.tsv', file=sys.stderr)


if __name__ == '__main__':
    main(*sys.argv[1:])
