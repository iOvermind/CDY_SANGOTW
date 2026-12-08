"""Spike: replace a few opening-event lines with Chinese written in custom SJIS-space codes,
rebuild each part's offset table, and emit message.s6 plus the code table the DLL reads.
Usage: python3 -I tools/build_spike.py <steam message.s6> <out_dir>"""
import os, sys
sys.path.insert(0, os.path.dirname(__file__))
import ls11, msg

EDITS = {  # (part, record): lines. p36-r013..r016 open the 189 scenario; p26-r001 is 何進 later on.
    (36, 13): ['「黃巾之亂」就此揭開序幕……', '那是光和七年（１８４年）春天的事。'],
    (36, 14): ['黃巾之亂的消息傳到漢朝都城洛陽，', '連把持朝政的宦官「十常侍」也坐立難安。'],
    (36, 15): ['什麼，賊寇造反了！', '立刻去請陛下降詔，', '命何進出兵平亂！'],
    (36, 16): ['要是讓何進立了這份功，', '往後可就麻煩了，這樣妥當嗎？'],
    (26, 1): ['再不趁現在剷除那幫宦官，', '遭殃的就是我了！'],
}
FIRST = 0x8540  # JIS X 0208 leaves 0x8540-0x889E unassigned, so these codes cannot be real Japanese

def assign(chars):
    table, code = {}, FIRST
    for ch in chars:
        if ch in table:
            continue
        if (code & 0xff) == 0x7f:
            code += 1
        table[ch] = code
        code += 1
    return table

def records(part):
    n = int.from_bytes(part[:2], 'little')
    offs = [int.from_bytes(part[2 + 2 * i:4 + 2 * i], 'little') for i in range(n)] + [len(part)]
    return [part[offs[i]:offs[i + 1]] for i in range(n)]

def join(recs):
    head = 2 + 2 * len(recs)
    offs, pos = [], head
    for r in recs:
        offs.append(pos)
        pos += len(r)
    assert pos < 0x10000
    return len(recs).to_bytes(2, 'little') + b''.join(o.to_bytes(2, 'little') for o in offs) + b''.join(recs)

src, out = sys.argv[1:3]
os.makedirs(out, exist_ok=True)
data = open(src, 'rb').read()
parts = list(ls11.unpack(data))
table = assign(''.join(''.join(lines) for lines in EDITS.values()))
for (p, r), lines in EDITS.items():
    recs = records(parts[p])
    assert join(recs) == parts[p], p
    recs[r] = b'\n'.join(b'\x01\x22' + b''.join(table[c].to_bytes(2, 'big') for c in line) for line in lines) + b'\x05\x05\x05'
    parts[p] = join(recs)
open(os.path.join(out, 'message.s6'), 'wb').write(ls11.pack(parts, data[0x10:0x110]))
with open(os.path.join(out, 'san6cht.tbl'), 'w', encoding='utf-8', newline='\r\n') as o:
    for ch, code in table.items():
        o.write(f'{code:04X}={ch}\n')
back = list(ls11.unpack(open(os.path.join(out, 'message.s6'), 'rb').read()))
assert back == parts
print(len(EDITS), 'records; table', len(table), 'codes', f'{FIRST:04X}-{max(table.values()):04X}')
