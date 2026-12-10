"""Line caps per message part: the widest Japanese line and the most lines of any message in that part
(the same on-screen box), measured with build_message.width(). A message's own length is not its cap.
With GAME.caps_by_box (San5) the rows are per scope and window kind instead, with GAME.caps_by_scope (San4)
per scope (build_message.cap_key).
Writes tools/data/line_caps.tsv.
Usage: python3 -I tools/line_caps.py [<steam MESSAGE.S6>]   (SANGOTW_GAME=san5: MESSAGE.S5, san5_line_caps.tsv)"""
import collections, os, sys
sys.path.insert(0, os.path.dirname(__file__))
import build_message, codetable, games, msg

jp = games.msg().messages(sys.argv[1] if len(sys.argv) > 1 else build_message.GAME.src, build_message.GAME.gaiji())
ctx = build_message.Context(jp, {})
width, lines = collections.Counter(), collections.Counter()
for key, (_, _, text) in jp.items():
    ls = text.split('\n')
    k = build_message.cap_key(key, ctx)
    width[k] = max(width[k], max(build_message.width(l, ctx) for l in ls))
    lines[k] = max(lines[k], len(ls))
with open(build_message.CAPS, 'w', encoding='utf-8') as o:
    o.write('part\tmax_chars\tmax_lines\n')
    for p in sorted(width):
        o.write(f'{p}\t{width[p]}\t{lines[p]}\n')
print(len(width), 'caps')
