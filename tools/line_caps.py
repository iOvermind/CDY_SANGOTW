"""Line caps per message part: the widest Japanese line and the most lines of any message in that part
(the same on-screen box), measured with build_message.width(). A message's own length is not its cap.
Writes tools/data/line_caps.tsv.
Usage: python3 -I tools/line_caps.py <steam MESSAGE.S6>"""
import collections, os, sys
sys.path.insert(0, os.path.dirname(__file__))
import build_message, codetable, msg

jp = msg.messages(sys.argv[1], codetable.gaiji())
ctx = build_message.Context(jp, {})
width, lines = collections.Counter(), collections.Counter()
for key, (_, _, text) in jp.items():
    ls = text.split('\n')
    width[key[:3]] = max(width[key[:3]], max(build_message.width(l, ctx) for l in ls))
    lines[key[:3]] = max(lines[key[:3]], len(ls))
with open(build_message.CAPS, 'w', encoding='utf-8') as o:
    o.write('part\tmax_chars\tmax_lines\n')
    for p in sorted(width):
        o.write(f'{p}\t{width[p]}\t{lines[p]}\n')
print({p: (width[p], lines[p]) for p in ('p01', 'p08', 'p11', 'p26')})
