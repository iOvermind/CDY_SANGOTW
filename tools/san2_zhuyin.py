"""San2 (PC-98 三國志Ⅱ) 注音選字 in 新君主作成, its only name entry (docs/adr/0003).

  python tools/san2_zhuyin.py apply DISK_A OUT_A     patch MAIN.EXE, add ZHUYIN.DAT, write the picker's codes

The name routine (MAIN.EXE 0A47:0704) and its kana picker are replaced by src/pc98/san2_name.asm: a reading
is typed on the standard 注音 keyboard up to its tone, then its characters are listed from ZHUYIN.DAT on
disk A. The kana reading the game asks next (0A47:0062) is not asked; the field is emptied.

ZHUYIN.DAT: u16 START[KEYS + 1], then u16 CODE[START[KEYS]], little-endian. A reading's key is
((initial * 4 + medial) * 14 + final) * 5 + tone - 1, each part 0 when absent (initial 1-21 ㄅ-ㄙ, medial
1-3 ㄧㄨㄩ, final 1-13 ㄚ-ㄦ, tone 1-5); its candidates are CODE[START[key]:START[key + 1]], Shift-JIS
as hi << 8 | lo. Within a reading the characters of officer names come first, most used in them first
(San2's names and the series' NAMES), then the others in the order of tools/zhuyin.py: the translation's
characters most used first, then the other characters the game can show.

The game shows only codes below JIS 0x4F60 (pc98_text.py), so a candidate is a level-1 character Big5
shares, a character of the translation's codes (tools/data/san2_codes.tsv), or one of the picker's own
codes (tools/data/san2_zhuyin_codes.tsv): the 注音 symbols and tone marks, then the characters of NAMES and
of 常用國字 most used in the series' translations, on the slots (pc98_text.rom_slots) the translation left,
from the last one back. A code once given stays with its character: a saved game keeps the name's codes,
so the build only adds codes to the table and fails if the translation ever takes one of them.

The new code replaces whole routines (REGIONS); the MZ relocations inside them go and the new far calls'
come in (the source labels them ..@RELOC_n, nasm's map file lists them)."""
import collections, csv, glob, hashlib, json, os, re, struct, subprocess, sys, tempfile
sys.path.insert(0, os.path.dirname(__file__))
import pc98_text as T
import zhuyin

ROOT = os.path.join(os.path.dirname(__file__), '..')
ASM = os.path.join(ROOT, 'src', 'pc98', 'san2_name.asm')
CODES = os.path.join(T.DATA, 'san2_zhuyin_codes.tsv')
FILE = 'ZHUYIN.DAT'
KEYS = 22 * 4 * 14 * 5
MAX = 64                       # candidates a reading may have: the routine's buffer
SEG, HEADER = 0xA47, 0x5C00    # the name routines' segment; MAIN.EXE's MZ header size
# (start, end, sha1 of the original bytes) in segment 0A47: the kana reading prompt (0062, its helpers
# after it) and the kana picker, the kana key and the name routine (0356-0877)
REGIONS = [(0x0062, 0x025E, '0dee6348c6810c4b9659524e808a26452ec50abe'),
           (0x0356, 0x0878, '83673e5f4a5fb4708e3d9bab995af4805797fdd7')]
# the standard 注音 keyboard (as src/dll/zhuyin.h): the key of each symbol in 注音 order, then the tones'
KEYBOARD, TONE_KEYS = '1qaz2wsxedcrfv5tgbyhnujm8ik,9ol.0p;/-', ' 6347'
# what those keys type under the PC-98's kana lock (JIS kana layout), so either way works
KANA = dict(zip('1234567890-qwertyuiopasdfghjkl;zxcvbnm,./ ',
                'ﾇﾌｱｳｴｵﾔﾕﾖﾜﾎﾀﾃｲｽｶﾝﾅﾆﾗｾﾁﾄｼﾊｷｸﾏﾉﾘﾚﾂｻｿﾋｺﾐﾓﾈﾙﾒ '))
NAMES = ['names_tc.tsv', 'san4_names.tsv', 'san5_names.tsv']
MESSAGES = ['message_tc', 'san4_message_tc', 'san5_message_tc']


def key(reading):
    """'ㄓㄤ3' -> its key; None when it is not initial, medial, final in that order."""
    ini = med = fin = 0
    for c in reading[:-1]:
        k = zhuyin.ORDER.index(c)
        if k < 21 and not (ini or med or fin):
            ini = k + 1
        elif 21 <= k < 24 and not (med or fin):
            med = k - 20
        elif k >= 24 and not fin:
            fin = k - 23
        else:
            return None
    return ((ini * 4 + med) * 14 + fin) * 5 + int(reading[-1]) - 1


def texts():
    out = []
    for name in ('san2_tc.tsv', 'san2_names.tsv'):
        with open(os.path.join(T.DATA, name), encoding='utf-8') as f:
            out += [T.unescape(r['tc']) for r in csv.DictReader(f, delimiter='\t', quoting=csv.QUOTE_NONE)]
    return out


def used(paths):
    """{char: count} over the tc of tsv files and jsonl folders in tools/data."""
    n = collections.Counter()
    for p in paths:
        full = os.path.join(T.DATA, p)
        if os.path.isdir(full):
            for j in sorted(glob.glob(os.path.join(full, '*.jsonl'))):
                for line in open(j, encoding='utf-8'):
                    n.update(json.loads(line).get('tc') or '')
        else:
            with open(full, encoding='utf-8') as f:
                for r in csv.DictReader(f, delimiter='\t', quoting=csv.QUOTE_NONE):
                    n.update(r.get('tc') or '')
    return n


def officers():
    """{char: count} over officer names: San2's (tools/data/san2_names.tsv) and the series' (NAMES)."""
    n = used(['san2_names.tsv'])
    for p in NAMES:
        with open(os.path.join(T.DATA, p), encoding='utf-8') as f:
            for r in csv.DictReader(f, delimiter='\t', quoting=csv.QUOTE_NONE):
                if set((r.get('kind') or r.get('kinds')).split(',')) & {'officer', 'surname', 'given', 'courtesy'}:
                    n.update(r['tc'])
    return n


def pinned():
    """{char: code} the picker has given out."""
    with open(CODES, encoding='utf-8') as f:
        return {r['char']: bytes.fromhex(r['sjis']) for r in csv.DictReader(f, delimiter='\t', quoting=csv.QUOTE_NONE)}


def picker(text_codes):
    """({char: code} the picker adds, [candidates in their order]) for the translation's codes."""
    have = zhuyin.readings()
    free = lambda ch: T.native('san2', ch) is not None or ch in text_codes
    order = zhuyin.common()
    shown = collections.Counter(ch for t in texts() for ch in t if zhuyin.han(ch) and ch in have)
    chars = [ch for ch, _ in sorted(shown.items(), key=lambda kv: -kv[1])]
    seen = set(chars)
    for ch in order + sorted(have):
        if ch in have and free(ch) and ch not in seen:
            chars.append(ch), seen.add(ch)
    names, msgs, cns = used(NAMES), used(MESSAGES), {ch: i for i, ch in enumerate(order)}
    pool = [ch for ch in set(names) | set(order) if zhuyin.han(ch) and ch in have and not free(ch)]
    pool.sort(key=lambda ch: (-names[ch], -msgs[ch], cns.get(ch, len(cns)), ch))
    own = pinned()
    taken = set(text_codes.values())
    clash = sorted(c for c, b in own.items() if b in taken)
    assert not clash, f'the translation took the picker\'s codes of {"".join(clash)}: San2\'s codes are pinned'
    taken |= set(own.values())
    slots = [s for s in reversed(T.slots('san2')) if s not in taken]
    want = [c for c in zhuyin.SYMBOLS if not T.native('san2', c) and c not in text_codes] + pool
    own.update(zip([c for c in want if c not in own], slots))
    assert all(c in own or c in text_codes for c in zhuyin.SYMBOLS), 'no room for the 注音 symbols'
    chars += [ch for ch in pool if ch in own]
    named = officers()
    first = sorted((ch for ch in chars if ch in named), key=lambda ch: -named[ch])
    return own, first + [ch for ch in chars if ch not in named]


def code(ch, codes):
    b = T.native('san2', ch) or codes[ch]
    return b[0] << 8 | b[1]


def data(chars, codes):
    lists = collections.defaultdict(list)
    for r, ch, _ in zhuyin.lines(chars):
        k = key(r)
        assert k is not None, f'{ch} {r}: not a reading the keyboard composes'
        c = code(ch, codes)
        if c not in lists[k]:
            lists[k].append(c)
    assert max(map(len, lists.values())) <= MAX, max(lists.items(), key=lambda kv: len(kv[1]))
    start, body = [], []
    for k in range(KEYS):
        start.append(len(body))
        body += lists.get(k, [])
    start.append(len(body))
    return struct.pack(f'<{len(start)}H{len(body)}H', *start, *body)


def assemble(codes):
    """{start: bytes} of the code's sections and the offsets of its far calls' segment words."""
    with tempfile.TemporaryDirectory() as t:
        with open(os.path.join(t, 'zy_codes.inc'), 'w') as f:
            f.write('; generated by tools/san2_zhuyin.py\nSYMBOL_CODES:\n')
            for c in zhuyin.SYMBOLS:
                f.write(f'    dw 0x{code(c, codes):04X} ; {c}\n')
            for label, keys in (('SYMBOL_KEYS', KEYBOARD), ('TONE_KEYS', TONE_KEYS)):
                b = bytes([len(keys)]) + keys.encode('ascii') + ''.join(KANA[k] for k in keys).encode('cp932')
                f.write(f'{label}:\n    db {", ".join(f"0x{x:02X}" for x in b)}\n')
        out, mp = os.path.join(t, 'name.bin'), os.path.join(t, 'name.map')   # the source asks for name.map
        subprocess.run(['nasm', '-f', 'bin', '-I', t + '/', os.path.abspath(ASM), '-o', out], check=True, cwd=t)
        binary, text = open(out, 'rb').read(), open(mp).read()
    sections = {}
    for vstart, start, stop, length, name in re.findall(
            r'^\s*([0-9A-F]+)\s+([0-9A-F]+)\s+([0-9A-F]+)\s+([0-9A-F]+)\s+progbits\s+(\S+)$', text, re.M):
        s, n = int(start, 16), int(length, 16)
        assert int(vstart, 16) == s, name
        if n:
            sections[s] = binary[s:s + n]
    relocs = sorted(int(a, 16) - 2 for a in re.findall(r'^\s*[0-9A-F]+\s+([0-9A-F]+)\s+\.\.@RELOC_\d+$', text, re.M))
    return sections, relocs


def patch(exe, sections, relocs):
    exe = bytearray(exe)
    base = HEADER + SEG * 16
    for lo, hi, sha in REGIONS:
        old = bytes(exe[base + lo:base + hi])
        assert hashlib.sha1(old).hexdigest() == sha, f'0A47:{lo:04X}: not the code expected'
        exe[base + lo:base + hi] = b'\xCC' * (hi - lo)
    for s, b in sections.items():
        assert any(lo <= s and s + len(b) <= hi for lo, hi, _ in REGIONS), f'section at {s:#x} outside the regions'
        exe[base + s:base + s + len(b)] = b
    n, at = struct.unpack_from('<H', exe, 6)[0], struct.unpack_from('<H', exe, 0x18)[0]
    table = [struct.unpack_from('<HH', exe, at + 4 * i) for i in range(n)]
    inside = lambda off, seg: any(SEG * 16 + lo <= seg * 16 + off < SEG * 16 + hi for lo, hi, _ in REGIONS)
    table = [e for e in table if not inside(*e)] + [(r, SEG) for r in relocs]
    assert at + 4 * len(table) <= HEADER, f'{len(table)} relocations do not fit the header'
    exe[at:HEADER] = b''.join(struct.pack('<HH', *e) for e in table).ljust(HEADER - at, b'\0')
    struct.pack_into('<H', exe, 6, len(table))
    return bytes(exe)


def save(own):
    with open(CODES, 'w', encoding='utf-8', newline='') as f:
        f.write('sjis\tchar\n')
        for c, b in sorted(own.items(), key=lambda kv: kv[1]):
            f.write(f'{b.hex().upper()}\t{c}\n')


def apply(a, out):
    d = T.disk('san2', a)
    text_codes = T.load_codes('san2')
    own, chars = picker(text_codes)
    codes = {**text_codes, **own}
    sections, relocs = assemble(codes)
    d.write('MAIN.EXE', patch(d.read('MAIN.EXE'), sections, relocs))
    body = data(chars, codes)
    d.add(FILE, body)
    save(own)
    with open(out, 'wb') as f:
        f.write(d.d)
    print(f'注音選字: {len(chars)} candidates ({len(own) - len(zhuyin.SYMBOLS)} on own codes), {FILE} '
          f'{len(body)} bytes, code {sum(map(len, sections.values()))} bytes, {len(relocs)} far calls -> {out}')


if __name__ == '__main__':
    {'apply': apply}[sys.argv[1]](*sys.argv[2:])
