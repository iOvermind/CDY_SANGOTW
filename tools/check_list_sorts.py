"""Checks g_name_sorts in src/dll/san6cht.c against the decrypted San6WPK.exe image.

A sortable list calls its compare once, from its ListView callback, with (row a, row b, column id). The
compare asks the list's number function for both cells and compares numbers; when either cell has no
number (0x7FFFFFFF) it asks the cell-text function and compares with strcmp (0x6CDA80). For each row of
g_name_sorts this checks:

- the call goes to the compare, which calls the cell-text function twice and strcmp, and the cell-text
  function is thiscall with one argument (ret 4);
- every id is below the column limit the callback checks;
- every rank column is one the game compares as text, and the list's column 0 (番号) is the row's id;
- no column that the game already orders by rank is listed.

It prints how the game compared each listed column (text, or a number such as an id), and the ranks by
id: 將軍位 from the scenario file, with the two numbers each carries, and 官爵 from the exe's table.

Usage: .venv/bin/python -I tools/check_list_sorts.py <san6_dump.bin> <SNDATA01.S6>"""
import re, struct, sys
import capstone

BASE, STRCMP, ID = 0x400000, 0x6CDA80, 0x4173A0
SRC = __file__.rsplit('/tools/', 1)[0] + '/src/dll/san6cht.c'

# Each list: its name, header table (VA) and number function's switch, read from the disassembly: {compare
# rva: (name, headers, jump table or {column: handler} for a cmp chain, byte table or 0, column ranges the
# function handles before its switch)}.
LISTS = {
    0x173F0: ('武將', 0x75BDB8, 0x40DD52, 0, []),
    0x23B9C0: ('將軍位', 0x774CC8, 0x64AB3A, 0x64AB5A, [(6, 0x20)]),  # 6-32 are officers' ids
    0x27CB30: ('都市', 0x779000, 0x676775, 0, []),
    0x55A70: ('皇帝', 0x75E4F8, 0x45663C, 0, []),
    0x73E50: ('軍團', 0x75F5B0, 0x47D227, 0, [(4, 7)]),               # 4-7 are officers' ids
    0x8ACC0: ('部隊', 0x760140, 0x498BCD, 0, []),
    0x10B490: ('寶物', 0x76AFF0, 0x4E2DCE, 0, []),
    0x153770: ('勢力', 0x76D728, 0x54A1E3, 0x54A28B, []),
    0x2169D0: ('官爵', 0x773438, 0x5B6F4B, 0, []),
    0x24C790: ('港、關、戰場', 0x7757B8, {0: 0x638575, 1: 0x63857F, 2: 0x638586}, 0, []),
}
# Rank columns the game compares as numbers by rank, so they are left to it: {compare rva: {column: how}}.
GAME_RANKED = {0x173F0: {29: '0x38 - id of the 將軍位, -1 for none'},
               0x8ACC0: {34: "the 部隊長's 將軍位, as 武將's 29"},
               0x153770: {6: '0x15 - id of the 官爵, -1 for none'}}

md = capstone.Cs(capstone.CS_ARCH_X86, capstone.CS_MODE_32)
img = open(sys.argv[1], 'rb').read()


def dis(va, n):
    return list(md.disasm(img[va - BASE:va - BASE + n], va))


def dw(va):
    return struct.unpack_from('<I', img, va - BASE)[0]


def cstr(va):
    if not va:
        return '(no header)'
    o = va - BASE
    return img[o:img.index(b'\0', o)].decode('cp932')


def how(cmp_va, column):
    """'text' if the game's number function has no number for the column, else what it returns."""
    _, _, jt, bt, before = LISTS[cmp_va - BASE]
    if any(lo <= column <= hi for lo, hi in before):
        return 'number (an officer id)'
    handler = jt[column] if isinstance(jt, dict) else dw(jt + 4 * (img[bt - BASE + column] if bt else column))
    ins = dis(handler, 16)
    if ins[0].op_str.endswith(', 0x7fffffff'):
        return 'text'
    return 'number (the row id)' if ins[1].mnemonic == 'call' and ins[1].op_str == hex(ID) else 'number'


src = open(SRC, encoding='utf-8').read()
body = src[src.index('g_name_sorts[] = {'):]
body = body[:body.index('\n};')]
rows = re.findall(r'\{(0x[0-9A-F]+), (0x[0-9A-F]+), (0x[0-9A-F]+), \{([-0-9, ]+)\}(?:, \{([0-9, ]+)\})?\}', body)
bad = 0
for call, cmp_, text, names, ranks in rows:
    call, cmp_, text = int(call, 16), int(cmp_, 16), int(text, 16)
    names = [int(x) for x in names.split(',') if int(x) >= 0]
    ranks = [int(x) for x in ranks.split(',')] if ranks else []
    cmp_va, text_va, (name, headers) = cmp_ + BASE, text + BASE, LISTS[cmp_][:2]
    problems = []
    if not (img[call] == 0xE8 and call + 5 + struct.unpack_from('<i', img, call + 1)[0] == cmp_):
        problems.append('the call does not go to the compare')
    calls = [int(i.op_str, 16) for i in dis(cmp_va, 0x110) if i.mnemonic == 'call']
    if calls.count(text_va) != 2 or STRCMP not in calls:
        problems.append('the compare does not read the cell text twice and strcmp')
    if next(i for i in dis(text_va, 0x3000) if i.mnemonic == 'ret').op_str != '4':
        problems.append('the cell-text function is not ret 4')
    limit = int([i for i in dis(call + BASE - 0x20, 0x20) if i.mnemonic == 'cmp'][-1].op_str.split(', ')[1], 0)
    if not all(0 <= c < limit for c in names + ranks):
        problems.append(f'an id is not below {limit}')
    for c in ranks:
        if how(cmp_va, c) != 'text':
            problems.append(f'rank column {c} is compared by the game as {how(cmp_va, c)}')
    if ranks and how(cmp_va, 0) != 'number (the row id)':
        problems.append('column 0 is not the row id')
    for c in GAME_RANKED.get(cmp_, {}):
        if c in names + ranks:
            problems.append(f'column {c}, which the game orders by rank, is listed')
    bad += bool(problems)
    print(f'{name} ({cmp_va:#x}): ' + ('ok' if not problems else '; '.join(problems)))
    for c in names:
        print(f'  strokes {c} {cstr(dw(headers + 8 * c))}: the game compared it as {how(cmp_va, c)}')
    for c in ranks:
        print(f'  rank    {c} {cstr(dw(headers + 8 * c))}: the game compared it as {how(cmp_va, c)}')
    for c, why in GAME_RANKED.get(cmp_, {}).items():
        print(f'  game    {c} {cstr(dw(headers + 8 * c))}: {why}')

# The game's rank values: 武將's 將軍位 is 0x38 - id (push 0x38 before 0x55E99F, which returns a - b when a > b),
# 勢力's 官爵 0x15 - id (push 0x15), so id 0 is the highest.
assert img[0x40D456 - BASE:0x40D458 - BASE] == b'\x6a\x38' and dw(0x40D459) + 0x40D45D == 0x55E99F
assert img[0x549C50 - BASE:0x549C52 - BASE] == b'\x6a\x15' and dw(0x549C53) + 0x549C57 == 0x55E99F
# The scenario's 將軍位 records (0x50 bytes from 0x8274A, in id order) carry two numbers after the name, and
# both only fall as the id grows: 大將軍 200 6000 ... 裨將軍 90 1500.
sndata = open(sys.argv[2], 'rb').read()
titles = []
for i in range(0x38):
    o = 0x8274A + 0x50 * i
    titles.append((sndata[o:o + 0x12].split(b'\0')[0].decode('cp932'),) + struct.unpack_from('<HH', sndata, o + 0x12))
assert all(x[1] >= y[1] and x[2] >= y[2] for x, y in zip(titles, titles[1:])), 'a 將軍位 ranks above a lower id'
print('將軍位 by id:', ' '.join(f'{i}:{t} {m} {n}' for i, (t, m, n) in enumerate(titles)))
print('官爵 by id:', ' '.join(f'{i}:{cstr(dw(0x771A64 + 4 * i))}' for i in range(0x15)))
print(f'{len(rows)} lists, {bad} with problems')
sys.exit(bad != 0)
