"""Rank San6 data files by how much Shift-JIS kanji text they hold (Steam side only).
Counts runs of >=4 SJIS double-byte characters. Usage: python3 -I tools/textscan.py <dir>"""
import os, re, sys
sys.path.insert(0, os.path.dirname(__file__))
import ls11

RUN = re.compile(rb'(?:[\x88-\x9f\xe0-\xea][\x40-\x7e\x80-\xfc]|[\xa6-\xdf]){4,}')

def score(b):
    runs = RUN.findall(b)
    return len(runs), sum(len(r) for r in runs)

rows = []
for name in sorted(os.listdir(sys.argv[1])):
    p = os.path.join(sys.argv[1], name)
    if not os.path.isfile(p) or not name.lower().endswith(('.s6', '.exe')):
        continue
    d = open(p, 'rb').read()
    if d[:4] == b'LS11':
        d = b''.join(ls11.unpack(d))
    n, total = score(d)
    rows.append((total, n, len(d), name))
for total, n, size, name in sorted(rows, reverse=True)[:30]:
    print(f'{name:16} size={size:8} runs={n:6} textbytes={total:8} ({100*total/size:.0f}%)')
