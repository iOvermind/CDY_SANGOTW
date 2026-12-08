"""Line-width cap per message part: the widest Japanese line in that part (same on-screen box),
counted in characters. A message's own length is not its cap. Writes tools/data/line_caps.tsv.
Usage: python3 -I tools/line_caps.py <jp.jsonl>"""
import collections, json, sys
width, lines = collections.Counter(), collections.Counter()
for x in map(json.loads, open(sys.argv[1], encoding='utf-8')):
    p = x['id'][:3]
    ls = x['text'].split('\n')
    width[p] = max(width[p], max(len(l) for l in ls))
    lines[p] = max(lines[p], len(ls))
with open('tools/data/line_caps.tsv', 'w', encoding='utf-8') as o:
    o.write('part\tmax_chars\tmax_lines\n')
    for p in sorted(width):
        o.write(f'{p}\t{width[p]}\t{lines[p]}\n')
print({p: (width[p], lines[p]) for p in ('p01', 'p08', 'p11', 'p26')})
