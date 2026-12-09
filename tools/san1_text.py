"""San1 (PC-98 三國志, 1987) messages: the Shift-JIS strings of SANMAIN.EXE's data, translated in place.

  python tools/san1_text.py extract DISK_A TSV     list the strings (offset, Japanese) into a new TSV
  python tools/san1_text.py apply DISK_A TSV OUT   write the translations into a copy of disk A

The 16-bit program refers to its strings by near pointers, so each translation stays where the original
is and may not be longer (bytes, without the NUL); the rest is filled with NULs. Control bytes (ESC
sequences, printf formats, newlines) must come through unchanged and in order, and the ASCII the
string starts with stays (some segments begin with a table's bytes). Characters Shift-JIS
lacks get codes from san1_codes (tools/data/san1_codes.tsv), drawn by the font the emulator is given.
TSV columns: offset (hex), jp, tc; text escapes \\n, \\e (ESC), \\1 (01) and \\a (07); an empty tc leaves the original."""
import csv, os, re, sys
sys.path.insert(0, os.path.dirname(__file__))
from pc98_disk import Disk

MAIN = 'SANMAIN.EXE'
REGION = (0x57D0, 0xDC60)  # the data the strings live in (docs/notes/san1-survey.md)
CODES = os.path.join(os.path.dirname(__file__), 'data', 'san1_codes.tsv')
# Shift-JIS rows the emulator draws blank and the game does not overwrite (survey: 752 codes)
FREE = [(0x86, range(0x9F, 0xFD)), (0x87, range(0x9F, 0xFD)), (0x88, range(0x40, 0x9F)),
        (0xEA, range(0x9F, 0xFD)), (0xEB, range(0x40, 0x9F)), (0xEC, range(0x9F, 0xFD)),
        (0xEF, [*range(0x40, 0x7F), *range(0x80, 0xFD)])]


def escape(s):
    return s.replace('\\', '\\\\').replace('\n', '\\n').replace('\x1b', '\\e').replace('\x01', '\\1').replace('\x07', '\\a')


def unescape(s):
    return re.sub(r'\\(.)', lambda m: {'n': '\n', 'e': '\x1b', '1': '\x01', 'a': '\x07', '\\': '\\'}[m.group(1)], s)


def strings(body):
    """[(offset, text)] of the NUL-terminated Shift-JIS strings in REGION that hold full-width text."""
    out = []
    for m in re.finditer(rb'[^\x00]+', body[REGION[0]:REGION[1]]):
        try:
            t = m.group().decode('cp932')
        except UnicodeDecodeError:
            continue
        if any('\u3000' <= c <= '\u9fff' or '\uff01' <= c <= '\uff5e' for c in t) and \
                not any('\uff61' <= c <= '\uff9f' or '\ue000' <= c <= '\uf8ff' or (c < ' ' and c not in '\n\x1b\x01\x07')
                        for c in t):
            out.append((REGION[0] + m.start(), t))
    return out


def load_codes():
    """{character: Shift-JIS bytes} for characters Shift-JIS lacks."""
    if not os.path.exists(CODES):
        return {}
    with open(CODES, encoding='utf-8') as f:
        return {r['char']: bytes.fromhex(r['sjis']) for r in csv.DictReader(f, delimiter='\t', quoting=csv.QUOTE_NONE)}


def save_codes(codes):
    with open(CODES, 'w', encoding='utf-8', newline='') as f:
        f.write('sjis\tchar\n')
        for c, b in sorted(codes.items(), key=lambda kv: kv[1]):
            f.write(f'{b.hex().upper()}\t{c}\n')


def native(c):
    """c's Shift-JIS bytes if cp932 has this very character."""
    try:
        b = c.encode('cp932')
    except UnicodeEncodeError:
        return None
    return b if b.decode('cp932') == c else None


def encode(text, codes):
    """Shift-JIS bytes of text; a character without one gets the next free code (added to codes)."""
    used = set(codes.values())
    slots = (bytes([h, l]) for h, ls in FREE for l in ls)
    out = b''
    for c in text:
        b = native(c) or codes.get(c)
        if b is None:
            b = next(s for s in slots if s not in used)
            codes[c] = b
            used.add(b)
        out += b
    return out


CONTROL = re.compile(r'\x1b[=][\x20-\x7f]{2}|\x1b[)][\x20-\x7f]|\x1b.\x01?|%-?\d*l?[sdux]|\n|[\x01-\x1f]')


def controls(s):
    return CONTROL.findall(s)


def extract(disk, tsv):
    rows = strings(Disk(open(disk, 'rb').read()).read(MAIN))
    with open(tsv, 'w', encoding='utf-8', newline='') as f:
        f.write('offset\tjp\ttc\n')
        for at, t in rows:
            f.write(f'{at:#06x}\t{escape(t)}\t\n')
    print(f'{len(rows)} strings -> {tsv}')


def apply(disk, tsv, out):
    d = Disk(open(disk, 'rb').read())
    body = bytearray(d.read(MAIN))
    have = dict(strings(bytes(body)))
    codes = load_codes()
    n = 0
    with open(tsv, encoding='utf-8') as f:
        for r in csv.DictReader(f, delimiter='\t', quoting=csv.QUOTE_NONE):
            if not r['tc']:
                continue
            at, jp, tc = int(r['offset'], 16), unescape(r['jp']), unescape(r['tc'])
            assert have.get(at) == jp, f'{r["offset"]}: the disk does not hold this Japanese'
            assert controls(tc) == controls(jp), f'{r["offset"]}: control codes differ {controls(jp)} {controls(tc)}'
            lead = re.match(r'[\x20-\x7e]*', jp).group()  # bytes before the text may be a table's, not words
            assert tc.startswith(lead), f'{r["offset"]}: must start with {lead!r}'
            old = jp.encode('cp932')
            new = encode(tc, codes)
            assert len(new) <= len(old), f'{r["offset"]}: {len(new)} bytes > {len(old)}: {tc}'
            body[at:at + len(old)] = new + b'\0' * (len(old) - len(new))
            n += 1
    d.write(MAIN, bytes(body))
    save_codes(codes)
    with open(out, 'wb') as f:
        f.write(d.d)
    print(f'{n} strings, {len(codes)} own codes -> {out}')


if __name__ == '__main__':
    {'extract': extract, 'apply': apply}[sys.argv[1]](*sys.argv[2:])
