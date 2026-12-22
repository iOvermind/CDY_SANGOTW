"""San1 (PC-98 三國志) large text: the strings it draws from KANJIF.DAT (scenario list, 命令表, 君主：, the
disasters, the officers' names in the status bar) and the font itself.

  python tools/pc98_kanjif.py apply DISK_A TSV NAMES_TSV OUT

KANJIF.DAT: 0x3800 holds up to 634 JIS codes (low byte first, zero-ended); the glyph of entry i is at 0x4000
+ (128 + i) * 32, 16 rows of 2 bytes, high bit left, 1 is ink. The first 128 glyphs are KOEI's characters,
JIS 0x7620 on (pc98_names.GAIJI1). The strings are JIS too, low byte first, ended by a zero pair; a
translation keeps the place and may not be longer (pad with 　 or leave it short).

Every code the table had stays, redrawn; the codes of the translated strings and of every name in
NAMES_TSV (pc98_names.py) are added, so a translated name can be drawn large. Run after pc98_names.py
apply: codes come from tools/data/san1_codes.tsv. Glyphs are drawn by pc98_font.py's font.
TSV columns: offset (hex), jp, tc."""
import csv, os, sys
from PIL import Image
sys.path.insert(0, os.path.dirname(__file__))
import jptable
import pc98_text as T
import pc98_names as N
from pc98_font import drawer, jis_to_sjis, own_codes, sjis_to_jis

TABLE, GLYPHS, FIRST, ROOM = 0x3800, 0x4000, 128, 634


def read_codes(k):
    out = []
    for i in range(ROOM):
        c = bytes(k[TABLE + 2 * i:TABLE + 2 * i + 2])
        if c == b'\0\0':
            break
        out.append(c)
    return out


# Codes the original table keeps for Japanese forms: drawn in their Traditional forms, so whatever still
# shows one (an untranslated string, a name) reads as Traditional Chinese.
TRADITIONAL = dict(zip('図戦隷楽黄権当蒋関禅顔収覧勲霊粛済栄懐呉厳鉄横徳続繍歩沢応満国双発賛乱豊',
                       '圖戰隸樂黃權當蔣關禪顏收覽勳靈肅濟榮懷吳嚴鐵橫德續繡步澤應滿國雙發贊亂豐'))


def char_of(code, own, gaiji):
    """the character a JIS code (low byte first) draws; KOEI set high bits on a few codes of the table."""
    lo, hi = code[0] & 0x7F, code[1] & 0x7F
    ch = gaiji.get(code) or own.get((hi, lo)) or jis_to_sjis(hi, lo).decode('cp932')
    return TRADITIONAL.get(ch, ch)


def jis(text, codes):
    out = b''
    for c in text:
        hi, lo = sjis_to_jis(T.encode('san1', c, codes))
        out += bytes([lo, hi])
    return out


def glyph(ch):
    im = Image.new('1', (16, 16), 1)
    drawer(im)(ch, 0, 0, 16)
    bits = bytearray(32)
    for y in range(16):
        for x in range(16):
            if not im.getpixel((x, y)):
                bits[2 * y + x // 8] |= 0x80 >> (x % 8)
    return bytes(bits)


def apply(a, tsv, names_tsv, out):
    disk = T.disk('san1', a)
    main, k = bytearray(disk.read('SANMAIN.EXE')), bytearray(disk.read('KANJIF.DAT'))
    codes = T.load_codes('san1')
    gaiji = N.own_glyphs('san1', None)
    with jptable.open_(tsv) as f:
        rows = list(csv.DictReader(f, delimiter='\t', quoting=csv.QUOTE_NONE))
    wanted = []
    for r in rows:
        o = int(r['offset'], 16)
        old = N.name_end('san1', bytes(main[o:o + 2 * len(r['jp']) + 2]))
        assert N.decode('san1', old, gaiji) == r['jp'], f"{r['offset']}: {N.decode('san1', old, gaiji)} != {r['jp']}"
        new = jis(r['tc'], codes)
        assert len(new) <= len(old), f"{r['offset']}: {r['tc']} is longer than {r['jp']}"
        main[o:o + len(old)] = new + bytes(len(old) - len(new))
        wanted.append(r['tc'])
    with open(names_tsv, encoding='utf-8') as f:
        wanted += [r['tc'] for r in csv.DictReader(f, delimiter='\t', quoting=csv.QUOTE_NONE)]
    table = read_codes(k)
    for c in sorted({c for w in wanted for c in w}):
        code = jis(c, codes)
        if code not in table:
            table.append(code)
    assert len(table) <= ROOM, f'{len(table)} codes, room for {ROOM}'
    T.save_codes('san1', codes)
    own = own_codes(T.codes_path('san1'))
    k[TABLE:TABLE + 2 * ROOM] = b''.join(table) + bytes(2 * (ROOM - len(table)))
    for i, code in enumerate(table):
        g = GLYPHS + (FIRST + i) * 32
        k[g:g + 32] = glyph(char_of(code, own, gaiji))
    disk.write('SANMAIN.EXE', bytes(main))
    disk.write('KANJIF.DAT', bytes(k))
    with open(out, 'wb') as f:
        f.write(disk.d)
    print(f'{len(rows)} strings, {len(table)} large glyphs, {len(codes)} own codes -> {out}')


if __name__ == '__main__':
    assert sys.argv[1] == 'apply'
    apply(*sys.argv[2:])
