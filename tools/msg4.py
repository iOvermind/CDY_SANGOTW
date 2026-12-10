"""MESSAGE.S4 and PREMSG.S4 of 三國志Ⅳ PK (San4WPK): parts, records, and the messages inside a record, in the
readable form of tools/msg.py.

A file is LS11. A part is a u16 offset table and the records it points at; unlike San5 and San6 it has no
record count (the count is the first offset / 2).

A record is a small script that the game reads byte by byte (0x48BB62). It splits at 05 05 05 into segments,
and segment m is message p<part>-r<record>-m<m>. Text has no 01 22 lead-in as in San5 and San6: every byte from
20 up is text, so where a code ends is known only by reading it as the game does:
  01 49 <cond>    condition: skip to the end of the segment when false (0x48B82A)
  01 53 <expr>    select: skip <expr> segments (always 02 15 n, a random number below n)
  01 43 <u16>     the text of another record, id part*1000+record (ids below 1000 are p00)
  01 4A <u16>     jump to another record; nothing after it runs
  01 xx           any other: two bytes that do nothing
  02 <expr>       print a value: 02 ss 64 a name (ss 01-0A people, 0B-0D cities), 02 ss 66 and 02 ss 32 other
                  strings of a person, 02 ss 30 aa attribute aa of person ss's city, any other 02 ss aa a number
  1B 4B, 1B 48    draw half-width kana as katakana, as hiragana. Every other byte below 20 resets to hiragana.
  1B xx           any other: two bytes (1B 43 and 1B 57 go on to the drawing code)
  05 05 05        end of the segment. 0A, 08 and 09 go on to the drawing code; any other byte below 20 is skipped.
  <cond> = <cmp> {06 op <cmp>}     op & |
  <cmp>  = <expr> [04 op <expr>]   op ! < = > { (<=) } (>=)
  <expr> = <term> {03 op <term>}   op + - * / %
  <term> = 1 to 4 digits, 02 ss ... (term() has the lengths), or any other byte (value 0)
Text is Shift-JIS plus the 外字 EB9F-EBFC (FONT.S4, byte for byte FONT.S5). Half-width kana A6-DF are drawn
as hiragana, or as katakana between 1B 4B and 1B 48; DE and DF after one make it voiced (0x48BCEC).

A segment's head is the codes before it first prints anything (a condition, a select); its body is the rest.
Nothing after a jump runs, so a head with a jump is the whole segment.

The readable form of a body is msg.py's: its text with 0A as a newline and each code as a placeholder:
  {p00-r052}  call     {01:64}  3-byte print     {1f}  2-byte print     {#014a5146}  any other code
A 4-byte print (02 02 30 64, the name of a person's city) and a jump at the end of a body are raw codes.

Kana are written as kana, with no placeholder for 1B 4B and 1B 48. encode() derives the bytes again: each
kana its half-width byte (with DE or DF when voiced), each run of katakana between 1B 4B and 1B 48. This is
exact for the Japanese, which the self-check below proves: it has no full-width kana (lead bytes 82 and 83
only for full-width digits), no half-width byte A1-A5 or B0, and each of its twelve 1B 4B .. 1B 48 pairs
wraps one whole run of katakana. Switch placeholders would put {#1b4b}..{#1b48} in the text, and
build_message's rule that raw codes keep the Japanese order would make translators carry them into Chinese.
A translation has no kana (build_message's kana rule), so a Chinese body never gets a half-width byte, and
encode() refuses the half-width forms U+FF61-FF9F, which cp932 writes as the single bytes the game draws as
hiragana.

With no lead-in, a body must not start with an ASCII digit after a head that ends in a number: the game
reads the digits as part of the number. segment() refuses such a body; p13-r010-m00 and p13-r012-m00 start
with a full-width １ after 01 53 02 15 32.

Usage: python3 -I tools/msg4.py [file ...]   self-check: decode every message of MESSAGE.S4 and PREMSG.S4
(original/San4WPK by default) and rebuild every record from its decoded bodies, byte for byte."""
import os, struct, sys
sys.path.insert(0, os.path.dirname(__file__))
import codetable, ls11, msg

END = msg.END
KATA, HIRA = b'\x1b\x4b', b'\x1b\x48'
DIGITS = range(0x30, 0x3A)
PRINTS = ('text', 'call', 'print')


def records(part):
    n = struct.unpack_from('<H', part, 0)[0] // 2
    offs = list(struct.unpack_from(f'<{n}H', part, 0)) + [len(part)]
    assert offs == sorted(offs), 'offsets out of order'
    return [part[offs[i]:offs[i + 1]] for i in range(n)]


def part(recs):
    off, table = 2 * len(recs), []
    for r in recs:
        table.append(off)
        off += len(r)
    assert off <= 0xFFFF, f'part of {off} bytes: past a u16 offset'
    return struct.pack(f'<{len(recs)}H', *table) + b''.join(recs)


def parts(path):
    return [records(p) for p in ls11.unpack(open(path, 'rb').read())]


def dictionary(path):
    return open(path, 'rb').read()[0x10:0x110]


def pack(recs_by_part, dic):
    return ls11.pack([part(r) for r in recs_by_part], dic)


def number(s, i):
    """End of the number whose first digit is s[i]. The game reads at most four digits (0x48B20E)."""
    j = i + 1
    while j < min(len(s), i + 4) and s[j] in DIGITS:
        j += 1
    return j


def term(s, i):
    """End of the operand at s[i] (0x48B2AA)."""
    if i >= len(s):
        return len(s)
    if s[i] != 0x02:
        return number(s, i) if s[i] in DIGITS else i + 1
    ss, j = s[i + 1] if i + 1 < len(s) else 0, i + 2
    if ss <= 0x0A:  # a person's attribute; 30 is the person's city, then the city's attribute
        j += 2 if j < len(s) and s[j] == 0x30 else 1
    elif ss <= 0x0D or ss == 0x64:  # a city's attribute; a callback
        j += 1
    elif ss in (0x14, 0x15):  # 14 n: true n% of the time; 15 n: a random number below n
        j = number(s, j) if j < len(s) and s[j] in DIGITS else j + 1
    elif ss == 0x1B:  # one reference to a person (2 bytes)
        j += 2
    elif ss in (0x16, 0x17, 0x18, 0x19, 0x1C, 0x1D, 0x1E):  # two references
        j += 4
    return min(j, len(s))  # 1A, 1F and the rest: no operand


def expr(s, i):
    i = term(s, i)
    while i < len(s) and s[i] == 0x03:
        i = term(s, i + 2)
    return i


def comparison(s, i):
    i = expr(s, i)
    return expr(s, i + 2) if i < len(s) and s[i] == 0x04 else i


def condition(s, i):
    i = comparison(s, i)
    while i < len(s) and s[i] == 0x06:
        i = comparison(s, i + 2)
    return i


def text_end(s, i):
    """Index just past the text that starts at s[i]: text bytes, 0A and the kana switches."""
    while i < len(s):
        if msg.lead(s[i]):
            i += 2
        elif s[i] >= 0x20 or s[i] == 0x0A:
            i += 1
        elif s.startswith((KATA, HIRA), i):
            i += 2
        else:
            break
    return min(i, len(s))


def tokens(seg):
    """[(kind, bytes)] read as the game reads them; kind text, call, print, head (a condition or select), jump
    or raw. Joins back to seg."""
    out, i = [], 0
    while i < len(seg):
        b, c = seg[i], seg[i + 1] if i + 1 < len(seg) else None
        if b >= 0x20 or b == 0x0A or seg.startswith((KATA, HIRA), i):
            kind, j = 'text', text_end(seg, i)
        elif b == 0x01 and c in (0x43, 0x4A):
            kind, j = 'call' if c == 0x43 else 'jump', i + 4
        elif b == 0x01 and c == 0x49:
            kind, j = 'head', condition(seg, i + 2)
        elif b == 0x01 and c == 0x53:
            kind, j = 'head', expr(seg, i + 2)
        elif b == 0x02:
            kind, j = 'print', expr(seg, i)
        else:
            kind, j = 'raw', i + (2 if b in (0x01, 0x1B) else 1)
        j = min(j, len(seg))
        out.append((kind, seg[i:j]))
        i = j
    return out


def split(seg):
    """(head, body): the codes before the segment first prints, and the rest."""
    cut = 0
    for kind, code in tokens(seg):
        if kind in PRINTS:
            break
        if kind == 'jump':
            return seg, b''
        cut += len(code)
    return seg[:cut], seg[cut:]


def decode_text(data, table):
    """Text bytes -> str, line by line: every control byte, 0A too, sets the game back to hiragana."""
    return '\n'.join(msg.decode_text(line, table) for line in data.split(b'\n'))


def render(body, table):
    """Readable text of a body: its text with each code as a placeholder."""
    out = []
    for kind, code in tokens(body):
        if kind == 'text':
            out.append(decode_text(code, table))
        else:
            kind = {2: 'func', 3: 'slot'}.get(len(code), 'raw') if kind == 'print' else kind
            out.append(msg.placeholder(kind, code))
    return ''.join(out)


def kana_bytes():
    """{kana: (katakana?, half-width bytes)}, the inverse of decode_text; the voicing marks DE and DF alone
    keep the mode they are in (None). B0 is left out: the game draws it as no kana, and the Japanese writes ー
    full-width."""
    out = {}
    for b in [*range(0xA6, 0xB0), *range(0xB1, 0xE0)]:
        for tail in (b'', b'\xde', b'\xdf'):
            for kata in (False, True):
                ch = decode_text((KATA if kata else b'') + bytes([b]) + tail, {})
                if len(ch) == 1:
                    out.setdefault(ch, (None if b >= 0xDE else kata, bytes([b]) + tail))
    return out


KANA = kana_bytes()


def encode_text(text, enc):
    out, kata = [], False
    for ch in text:
        if '｡' <= ch <= 'ﾟ':
            raise ValueError(f'half-width {ch!r} in {text!r}: the game draws half-width kana as hiragana')
        want, code = KANA.get(ch) or (False, None)
        want = kata if want is None else want
        if want != kata:
            out.append(KATA if want else HIRA)
            kata = want
        out.append(code or enc(ch))
    return b''.join(out + [HIRA] * kata)


def encode(text, enc):
    """Readable text -> body bytes, the inverse of render(): each placeholder becomes its code, kana their
    half-width bytes, and enc encodes every other character (codetable.encoder)."""
    out, pos = [], 0
    for m in list(msg.PLACEHOLDER.finditer(text)) + [None]:
        out.append(encode_text(text[pos:m.start() if m else len(text)], enc))
        if m:
            out.append(msg.code_of(m.group(0)))
            pos = m.end()
    return b''.join(out)


def segment(seg, text, enc):
    """seg with its body replaced by the encoding of text. With no lead-in the game finds where the head ends
    by reading it, so a body that it would read as part of the head (digits after a number) is refused."""
    head, body = split(seg)[0], encode(text, enc)
    if END in body or split(head + body) != (head, body):
        raise ValueError(f'{text!r} runs into the head {head.hex(" ")}: the game would read it differently')
    return head + body


def rebuild(rec, texts, enc):
    """rec with the body of each segment m in texts ({m: readable text}) replaced by its encoding."""
    segs = rec.split(END)
    for m, text in texts.items():
        segs[m] = segment(segs[m], text, enc)
    return END.join(segs)


def messages(path, table):
    """{id: (head, body, readable)} for every message of a MESSAGE.S4 or PREMSG.S4 that prints text."""
    out = {}
    for p, recs in enumerate(parts(path)):
        for r, rec in enumerate(recs):
            for m, seg in enumerate(rec.split(END)):
                head, body = split(seg)
                text = render(body, table)
                if msg.PLACEHOLDER.sub('', text).strip():
                    out[f'p{p:02d}-r{r:03d}-m{m:02d}'] = (head, body, text)
    return out


if __name__ == '__main__':
    import games
    gaiji = games.PROFILES['san5'].gaiji()  # FONT.S4 is FONT.S5
    # The identity table: each 外字 code stands for itself. The real one cannot round-trip: seven of its
    # characters are also in cp932, and the Japanese writes 蔡 both as 外字 EBA4 and as cp932 E4EF.
    same = {code: chr(0xF0000 + code) for code in gaiji}
    enc = codetable.encoder(same)
    game = os.path.join(os.path.dirname(__file__), '..', 'original', 'San4WPK')
    for path in sys.argv[1:] or [os.path.join(game, f) for f in ('MESSAGE.S4', 'PREMSG.S4')]:
        ps = parts(path)
        texts = messages(path, gaiji)
        assert not [k for k, (_, _, t) in texts.items() if '�' in t], 'a byte the table cannot decode'
        back = [[rebuild(rec, {m: render(split(seg)[1], same) for m, seg in enumerate(rec.split(END))}, enc)
                 for rec in recs] for recs in ps]
        bad = [f'p{p:02d}-r{r:03d}' for p, recs in enumerate(ps) for r, rec in enumerate(recs) if back[p][r] != rec]
        assert not bad, f'records that do not rebuild: {bad[:10]}'
        assert [part(r) for r in back] == list(ls11.unpack(open(path, 'rb').read())), 'parts differ'
        chars = sum(len(msg.PLACEHOLDER.sub('', t).replace('\n', '')) for _, _, t in texts.values())
        print(f'{os.path.basename(path)}: {len(ps)} parts, {sum(map(len, ps))} records, {len(texts)} messages with '
              f'text, {chars} characters; every record rebuilds from its decoded bodies')
