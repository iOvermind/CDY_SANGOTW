"""Spike: replace one opening-event line (p26-r001) with Chinese written in custom SJIS-space codes,
keeping the record length, and emit message.s6 plus the code table the DLL reads.
Usage: python3 -I tools/build_spike.py <steam message.s6> <out_dir>"""
import os, sys
sys.path.insert(0, os.path.dirname(__file__))
import ls11, msg

LINES = ['再不趁現在剷除那幫宦官，', '遭殃的就是我了！']
PART, REC = 26, 1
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

src, out = sys.argv[1:3]
os.makedirs(out, exist_ok=True)
data = open(src, 'rb').read()
parts = list(ls11.unpack(data))
part = parts[PART]
n = int.from_bytes(part[:2], 'little')
offs = [int.from_bytes(part[2 + 2 * i:4 + 2 * i], 'little') for i in range(n)] + [len(part)]
old = part[offs[REC]:offs[REC + 1]]
table = assign(''.join(LINES))
body = b'\n'.join(b'\x01\x22' + b''.join(table[c].to_bytes(2, 'big') for c in line) for line in LINES)
new = body + b'\x05\x05\x05'
assert len(new) <= len(old), (len(new), len(old))
new = body + b' ' * (len(old) - len(new)) + b'\x05\x05\x05'
assert len(new) == len(old)
parts[PART] = part[:offs[REC]] + new + part[offs[REC + 1]:]
open(os.path.join(out, 'message.s6'), 'wb').write(ls11.pack(parts, data[0x10:0x110]))
with open(os.path.join(out, 'san6cht.tbl'), 'w', encoding='utf-8', newline='\r\n') as o:
    for ch, code in table.items():
        o.write(f'{code:04X}={ch}\n')
assert list(ls11.unpack(open(os.path.join(out, 'message.s6'), 'rb').read()))[PART][offs[REC]:offs[REC + 1]] == new
print('record', len(old), 'bytes; table', len(table), 'codes', f'{FIRST:04X}-{max(table.values()):04X}')
