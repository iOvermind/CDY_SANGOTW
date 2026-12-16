"""San1 and San2 (PC-98 三國志, 三國志Ⅱ) messages: the Shift-JIS strings of the main program's data,
translated in place.

  python tools/pc98_text.py GAME extract DISK_A TSV     list the strings (offset, Japanese) into a new TSV
  python tools/pc98_text.py GAME apply DISK_A TSV OUT   write the translations into a copy of disk A

GAME is san1 or san2. The 16-bit program refers to its strings by near pointers, so each translation
stays where the original is and may not be longer (bytes, without the NUL); the rest is filled with
NULs. Control sequences (ESC and its arguments, other control bytes, printf formats, newlines) must come
through unchanged and in order, and the ASCII the string starts with stays (some segments begin with a
table's bytes). Characters Shift-JIS lacks get codes in the rows the emulator draws blank (tools/data/
GAME_codes.tsv), drawn by the font the emulator is given (pc98_font.py).
TSV columns: offset (hex), jp, tc; text escapes \\n, \\e (ESC), \\1 (01), \\a (07), \\b (08), \\\\; an empty tc
leaves the original."""
import csv, functools, os, re, sys
sys.path.insert(0, os.path.dirname(__file__))
from pc98_disk import Disk

DATA = os.path.join(os.path.dirname(__file__), 'data')
# main program, its string data (file offsets; docs/notes/san1-survey.md, san2-survey.md), disk geometry
# (None: the boot sector's), whether real strings use half-width katakana, and the free Shift-JIS rows
GAMES = {
    'san1': dict(main='SANMAIN.EXE', region=(0x57D0, 0xDC60), geometry=None, hankaku=True,
                 free=[(0x86, range(0x9F, 0xFD)), (0x87, range(0x9F, 0xFD)), (0x88, range(0x40, 0x9F)),
                       (0xEA, range(0x9F, 0xFD)), (0xEB, range(0x40, 0x9F)), (0xEC, range(0x9F, 0xFD)),
                       (0xEF, [*range(0x40, 0x7F), *range(0x80, 0xFD)])]),
    # San2 draws only JIS level 1 from the character ROM: a code from 0x4F60 up is looked up among the 117
    # KOEI glyphs of FONT.DAT and drawn as ☆ when not there (MAIN.EXE 0x805C). So every character it shows
    # needs a code below 0x4F60: its own, or a slot (rom_slots) redrawn in the ROM as the new character
    'san2': dict(main='MAIN.EXE', region=(0x39C00, 0x433A6), geometry=(1024, 1, 1, 2, 192, 2), hankaku=True,
                 level1=True, free=None),
}


@functools.cache
def rom_slots():
    """San2's slots, Shift-JIS codes of ROM cells no San2 text shows (docs/notes/san2-survey.md): level-1
    kanji outside Big5 (国 説 虚 …), the hiragana, then the cells of rows 0x26-0x28 (Greek, Cyrillic, box
    drawing) and those JIS leaves empty in rows 0x22-0x25 and in 0x4F below 0x4F60, each part in JIS order."""
    def cells(hi, end=0x7F):
        for lo in range(0x21, end):
            b = jis_sjis(hi, lo)
            try:
                yield b, b.decode('cp932')
            except UnicodeDecodeError:
                yield b, None
    kanji = [b for hi in range(0x30, 0x50) for b, c in cells(hi) if c and not big5(c)]
    kana = [b for b, c in cells(0x24) if c]
    unused = [b for hi in range(0x22, 0x29) for b, c in cells(hi) if c is None or hi >= 0x26]
    unused += [b for b, c in cells(0x4F, 0x60) if c is None]
    return tuple(kanji + kana + unused)


def big5(c):
    try:
        c.encode('cp950')
    except UnicodeEncodeError:
        return False
    return True


def jis_sjis(hi, lo):
    s1 = (hi + 1) // 2 + (0x70 if hi <= 0x5E else 0xB0)
    s2 = lo + (0x1F if hi % 2 else 0x7E)
    if hi % 2 and s2 >= 0x7F:
        s2 += 1
    return bytes([s1, s2])


def slots(game):
    g = GAMES[game]
    if g.get('level1'):
        return list(rom_slots())
    return [bytes([h, l]) for h, ls in g['free'] for l in ls]
# ESC and how many argument characters follow it
ESC_ARGS = {'=': 2, 'C': 1, 'B': 1, 'M': 1, 'W': 1, 'R': 1, ')': 1, 'T': 0, '*': 0}
CONTROL = re.compile('\x1b(?:' + '|'.join(re.escape(k) + '.' * n for k, n in ESC_ARGS.items()) +
                     r')|%-?\d*l?[sduxWw]|[\x01-\x1f]')


def escape(s):
    return s.replace('\\', '\\\\').replace('\n', '\\n').replace('\x1b', '\\e').replace('\x01', '\\1').replace('\x07', '\\a').replace('\x08', '\\b')


def unescape(s):
    return re.sub(r'\\(.)', lambda m: {'n': '\n', 'e': '\x1b', '1': '\x01', 'a': '\x07', 'b': '\x08', '\\': '\\'}[m.group(1)], s)


def controls(s):
    return CONTROL.findall(s)


def strings(game, body):
    """[(offset, text)] of the NUL-terminated Shift-JIS strings in the region that hold full-width text. A
    segment that a table's bytes run into is taken from its first ESC after which it reads as text."""
    g = GAMES[game]
    lo, hi = g['region']
    bad = lambda c: ('\ue000' <= c <= '\uf8ff' or (c < ' ' and c not in '\n\x1b\x01\x07\x08') or
                     (not g['hankaku'] and '\uff61' <= c <= '\uff9f' and c != '\uff65'))

    def text(b):
        try:
            t = b.decode('cp932')
        except UnicodeDecodeError:
            return None
        ok = any('\u3000' <= c <= '\u9fff' or '\uff01' <= c <= '\uff5e' for c in t) and not any(map(bad, t))
        return t if ok else None

    out = []
    for m in re.finditer(rb'[^\x00]+', body[lo:hi]):
        seg = m.group()
        for k in [0] + [i for i, x in enumerate(seg) if x == 0x1B and i]:
            t = text(seg[k:])
            head = t.split('\x1b')[0] if t else ''
            if k == 0 and '\x1b' in (t or '') and any('\uff61' <= c <= '\uff9f' for c in head) and \
                    not any('\u3000' <= c <= '\u9fff' for c in head):
                continue  # half-width kana and ASCII before the first ESC: a table's bytes
            if t is not None:
                out.append((lo + m.start() + k, t))
                break
    return out


def codes_path(game):
    return os.path.join(DATA, f'{game}_codes.tsv')


def load_codes(game):
    """{character: Shift-JIS bytes} for characters Shift-JIS lacks."""
    if not os.path.exists(codes_path(game)):
        return {}
    with open(codes_path(game), encoding='utf-8') as f:
        return {r['char']: bytes.fromhex(r['sjis']) for r in csv.DictReader(f, delimiter='\t', quoting=csv.QUOTE_NONE)}


def save_codes(game, codes):
    with open(codes_path(game), 'w', encoding='utf-8', newline='') as f:
        f.write('sjis\tchar\n')
        for c, b in sorted(codes.items(), key=lambda kv: kv[1]):
            f.write(f'{b.hex().upper()}\t{c}\n')


def native(game, c):
    """c's Shift-JIS bytes if cp932 has this very character (and, for a level-1 game, as a level-1 code)."""
    try:
        b = c.encode('cp932')
    except UnicodeEncodeError:
        return None
    if b.decode('cp932') != c:
        return None
    if GAMES[game].get('level1') and len(b) == 2 and (b >= b'\x98\x9f' or b in rom_slots() or not big5(c)):
        return None  # level 2, a slot redrawn as another character, or outside Big5
    return b


def encode(game, text, codes):
    """Shift-JIS bytes of text; a character without one gets the next free code (added to codes)."""
    used = set(codes.values())
    free = iter(slots(game))
    out = b''
    for c in text:
        b = native(game, c) or codes.get(c)
        if b is None:
            b = next(s for s in free if s not in used)
            codes[c] = b
            used.add(b)
        out += b
    return out


def disk(game, path):
    return Disk(open(path, 'rb').read(), GAMES[game]['geometry'])


def extract(game, path, tsv):
    """Write the strings to tsv, keeping the translations of rows already there (same offset and Japanese)."""
    rows = strings(game, disk(game, path).read(GAMES[game]['main']))
    done = {}
    if os.path.exists(tsv):
        with open(tsv, encoding='utf-8') as f:
            done = {(r['offset'], r['jp']): r['tc'] for r in csv.DictReader(f, delimiter='\t', quoting=csv.QUOTE_NONE)}
    with open(tsv, 'w', encoding='utf-8', newline='') as f:
        f.write('offset\tjp\ttc\n')
        for at, t in rows:
            f.write(f'{at:#06x}\t{escape(t)}\t{done.get((f"{at:#06x}", escape(t)), "")}\n')
    print(f'{len(rows)} strings ({sum(1 for v in done.values() if v)} translated kept) -> {tsv}')


def apply(game, path, tsv, out):
    d = disk(game, path)
    main = GAMES[game]['main']
    body = bytearray(d.read(main))
    have = dict(strings(game, bytes(body)))
    codes = load_codes(game)
    n = 0
    with open(tsv, encoding='utf-8') as f:
        for r in csv.DictReader(f, delimiter='\t', quoting=csv.QUOTE_NONE):
            if not r['tc']:
                continue
            at, jp, tc = int(r['offset'], 16), unescape(r['jp']), unescape(r['tc'])
            assert have.get(at) == jp, f'{r["offset"]}: the disk does not hold this Japanese'
            assert controls(tc) == controls(jp), f'{r["offset"]}: control codes differ {controls(jp)} {controls(tc)}'
            lead = re.match(r'[\x20-\x7e]*', jp).group()
            assert tc.startswith(lead), f'{r["offset"]}: must start with {lead!r}'
            old = jp.encode('cp932')
            new = encode(game, tc, codes)
            assert len(new) <= len(old), f'{r["offset"]}: {len(new)} bytes > {len(old)}: {tc}'
            body[at:at + len(old)] = new + b'\0' * (len(old) - len(new))
            n += 1
    d.write(main, bytes(body))
    save_codes(game, codes)
    with open(out, 'wb') as f:
        f.write(d.d)
    print(f'{n} strings, {len(codes)} own codes -> {out}')


if __name__ == '__main__':
    game, cmd = sys.argv[1], sys.argv[2]
    {'extract': extract, 'apply': apply}[cmd](game, *sys.argv[3:])
