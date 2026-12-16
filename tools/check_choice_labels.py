"""Checks that every button label of the question-and-buttons popups comes from exe_tc.py's CHOICE_TABLES or
CHOICE_STRINGS, so the DLL sizes each button by its Japanese label (g_choice_labels).

The popup (dialog 202) is made by 0x5B5860 from a question and a CStringList of labels. For each call of
0x5B5860 this finds, in the calling function before the call, every label added: AddTail(LPCTSTR)
(0x6DB798) of a dword read from a pointer table ([index*4 + table]), or AddTail(const CString&) (0x6DB7DB)
of a global CString ([index*4 + global]) that the function first makes from a string (push string; mov
ecx, global). It prints each call's labels and fails if a table, string or call is not as listed.

Usage: .venv/bin/python -I tools/check_choice_labels.py <san6_dump.bin>"""
import os, struct, sys
import capstone
sys.path.insert(0, os.path.dirname(__file__))
from exe_tc import BASE, CHOICE_STRINGS, CHOICE_TABLES, load

POPUP, ADD_TEXT, ADD_STRING = 0x5B5860, 0x6DB798, 0x6DB7DB
CALLS = 11


def calls_to(image, target):
    return [BASE + i for i in range(0x1000, 0x310000)
            if image[i] == 0xE8 and BASE + i + 5 + struct.unpack_from('<i', image, i + 1)[0] == target]


def function_start(image, va):
    o = va - BASE
    while not (image[o:o + 3] == b'\x55\x8b\xec' and image[o - 1] in (0xCC, 0xC3, 0xC2, 0x00, 0x90)):
        o -= 1
    return BASE + o


def text(image, va):
    o = va - BASE
    return image[o:image.index(b'\0', o)].decode('cp932')


def main(dump):
    image = open(dump, 'rb').read()
    tc = {rva: t for rva, _, t in load()}
    tables = {BASE + t: n for t, n in CHOICE_TABLES}
    md = capstone.Cs(capstone.CS_ARCH_X86, capstone.CS_MODE_32)
    md.detail = True
    sites, used, bad = calls_to(image, POPUP), set(), []
    if len(sites) != CALLS:
        bad.append(f'{len(sites)} calls of {POPUP:X}, {CALLS} expected')
    for site in sites:
        start = function_start(image, site)
        insns = list(md.disasm(image[start - BASE:site - BASE + 5], start))
        made = {}  # global CString -> string it is made from
        found = []  # rvas of the labels of this call
        for k, i in enumerate(insns):
            if i.op_str.startswith('ecx, 0x') and insns[k - 1].op_str.startswith('0x') and i.mnemonic == 'mov':
                made[int(i.op_str[5:], 16)] = int(insns[k - 1].op_str, 16)
            if i.mnemonic == 'call' and i.op_str == hex(POPUP) and i.address != site:
                found = []  # an earlier popup of the same function
            if i.mnemonic != 'call' or i.op_str not in (hex(ADD_TEXT), hex(ADD_STRING)):
                continue
            src = [m.mem.disp for j in insns[max(0, k - 4):k] for m in j.operands
                   if m.type == capstone.x86.X86_OP_MEM and m.mem.disp > 0x700000]
            if not src:
                bad.append(f'{site:X}: label added at {i.address:X} from no table')
            elif i.op_str == hex(ADD_TEXT):
                if src[-1] not in tables:
                    bad.append(f'{site:X}: table {src[-1]:X} not in CHOICE_TABLES')
                    continue
                used.add(src[-1])
                found += [struct.unpack_from('<I', image, src[-1] - BASE + 4 * q)[0] - BASE
                          for q in range(tables[src[-1]])]
            else:
                for g in (src[-1], src[-1] + 4):
                    if made.get(g, 0) - BASE not in CHOICE_STRINGS:
                        bad.append(f'{site:X}: CString {g:X} not made from CHOICE_STRINGS')
                        continue
                    used.add(made[g])
                    found.append(made[g] - BASE)
        if not found:
            bad.append(f'{site:X}: no labels found')
        shown = ', '.join(f'{text(image, BASE + r)} -> {tc.get(r, "(as is)")}' for r in found[:4])
        print(f'{site:X}: {len(found)} labels: {shown}' + (', ...' if len(found) > 4 else ''))
    unused = set(tables) | {BASE + s for s in CHOICE_STRINGS}
    if unused - used:
        bad.append('listed but read by no call: ' + ', '.join(f'{v:X}' for v in sorted(unused - used)))
    if bad:
        sys.exit('\n'.join(bad))
    print(f'{len(sites)} calls, every label from CHOICE_TABLES or CHOICE_STRINGS')


if __name__ == '__main__':
    main(sys.argv[1])
