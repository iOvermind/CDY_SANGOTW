"""San6 MESSAGE.S6: parts, records, and the messages inside a record.

A part is u16 count n, then n u16 offsets from the part start; record i spans offsets[i] ..
offsets[i+1] (the last runs to the end of the part).

A record is a small script. It splits at 05 05 05 into segments, and segment m is message
p<part>-r<record>-m<m>. A segment may start with a condition (05 05 04 <expression>), a select
(01 53 <expression>) or other code; this head stays as it is. The body after it prints:
  01 22 <text>    literal text: Shift-JIS, half-width kana drawn as hiragana (katakana between
                  1B 4B and 1B 48), 0A newline, ASCII (printf %d %s %u, chronicle tags N[...])
  01 43 <u16>     the text of another record, id part*1000+record (p00 holds pronouns, endings ...)
  02 <ss> <aa>    a name or value of slot ss (01-05 people, 0B-0D cities, 15-17 forces ...)
  02 <ff>         a value printed by function ff (D1, D3)
Anything else in a body (a jump 01 4A, a nested condition) is kept as raw code.

The readable form of a body is its text with each code written as a placeholder:
  {p00-r141}  call     {03:65}  slot name     {d3}  function     {#0505..}  raw code
encode() turns a readable text back into body bytes, one 01 22 per line as the game writes it."""
import os, re, sys, unicodedata
sys.path.insert(0, os.path.dirname(__file__))
import ls11

END = b'\x05\x05\x05'
LIT = b'\x01\x22'
CALL = b'\x01\x43'
PLACEHOLDER = re.compile(r'\{(p\d\d-r\d\d\d|[0-9a-f]{2}:[0-9a-f]{2}|[0-9a-f]{2}|#[0-9a-f]+)\}')
TRAILING_PRINTS = re.compile(rb"(?:\x01\x43..|\x02[\x00-\x7f][\x65\x66\xc8])+\Z", re.S)  # c8: San5 names


def records(part: bytes):
    n = int.from_bytes(part[:2], 'little')
    offs = [int.from_bytes(part[2 + 2 * i:4 + 2 * i], 'little') for i in range(n)] + [len(part)]
    assert offs[0] == 2 + 2 * n, (offs[0], n)
    return [part[offs[i]:offs[i + 1]] for i in range(n)]


def join(recs):
    """The part bytes of a list of records; inverse of records()."""
    offs, pos = [], 2 + 2 * len(recs)
    for r in recs:
        offs.append(pos)
        pos += len(r)
    assert pos < 0x10000, f'part is {pos} bytes; offsets are 16-bit'
    return len(recs).to_bytes(2, 'little') + b''.join(o.to_bytes(2, 'little') for o in offs) + b''.join(recs)


def load(path):
    return [records(p) for p in ls11.unpack(open(path, 'rb').read())]


def lead(b):
    return 0x81 <= b <= 0x9F or 0xE0 <= b <= 0xFC


def literal_end(seg, i):
    """Index just past the literal text that starts at seg[i] (after 01 22)."""
    while i < len(seg):
        b = seg[i]
        if (lead(b) or b == 0x1B) and i + 1 < len(seg):
            i += 2
        elif b == 0x0A or b >= 0x20:
            i += 1
        else:
            break
    return i


def tokens(body):
    """[(kind, bytes)] with kind lit (01 22 and its text), call, slot, func or raw; joins back to body."""
    out, i = [], 0
    while i < len(body):
        if body.startswith(LIT, i):
            j = literal_end(body, i + 2)
            out.append(('lit', body[i:j]))
        elif body.startswith(CALL, i) and i + 4 <= len(body):
            j = i + 4
            out.append(('call', body[i:j]))
        elif body[i] == 0x02 and i + 1 < len(body):
            x = body[i + 1]
            if x < 0x80 and i + 2 < len(body) and body[i + 2] >= 0x20:
                j = i + 3
                out.append(('slot', body[i:j]))
            else:
                j = i + 2
                out.append(('func', body[i:j]))
        else:
            j = body.find(LIT, i)
            j = len(body) if j < 0 else j
            out.append(('raw', body[i:j]))
        i = j
    return out


def split(seg):
    """(head, body): the condition or select that picks this message, and what it prints."""
    if not seg.startswith((b'\x05\x05\x04', b'\x01\x53')):
        first = tokens(seg)[:1]
        cut = len(first[0][1]) if first and first[0][0] == 'raw' else 0
        return seg[:cut], seg[cut:]
    first = seg.find(LIT)
    head = seg if first < 0 else seg[:first]
    m = TRAILING_PRINTS.search(head)
    cut = m.start() if m else len(head)
    return seg[:cut], seg[cut:]


def placeholder(kind, code):
    if kind == 'call':
        n = int.from_bytes(code[2:4], 'little')
        return f'{{p{n // 1000:02d}-r{n % 1000:03d}}}'
    if kind == 'slot':
        return f'{{{code[1]:02x}:{code[2]:02x}}}'
    if kind == 'func':
        return f'{{{code[1]:02x}}}'
    return '{#' + code.hex() + '}'


def code_of(ph):
    """Placeholder text -> code bytes; inverse of placeholder()."""
    m = PLACEHOLDER.fullmatch(ph)
    assert m, ph
    v = m.group(1)
    if v.startswith('p'):
        n = int(v[1:3]) * 1000 + int(v[5:8])
        return CALL + n.to_bytes(2, 'little')
    if v.startswith('#'):
        return bytes.fromhex(v[1:])
    return b'\x02' + bytes.fromhex(v.replace(':', ''))


def decode_text(data, table):
    """Literal text bytes -> str. table maps two-byte codes to characters (外字 or the 字碼表)."""
    out, i, kata = [], 0, False
    while i < len(data):
        b = data[i]
        if b == 0x1B and i + 1 < len(data):
            kata = data[i + 1] == 0x4B
            i += 2
        elif lead(b) and i + 1 < len(data):
            code = b << 8 | data[i + 1]
            try:
                out.append(table.get(code) or data[i:i + 2].decode('cp932'))
            except UnicodeDecodeError:  # a stray byte in the Japanese (p54-r022): the game draws junk
                out.append('\ufffd')
            i += 2
        elif 0xA1 <= b <= 0xDF:  # the engine draws these single bytes as hiragana
            k = unicodedata.normalize('NFKC', bytes([b]).decode('cp932'))
            out.append(k if kata else ''.join(chr(ord(c) - 0x60) if 'ァ' <= c <= 'ヶ' else c for c in k))
            i += 1
        else:
            out.append(chr(b) if b == 0x0A or 0x20 <= b < 0x7F else '\ufffd')
            i += 1
    return unicodedata.normalize('NFC', ''.join(out).replace('゛', '゙').replace('゜', '゚'))


def render(body, table):
    """Readable text of a body: literal text with each code as a placeholder."""
    return ''.join(decode_text(code[2:], table) if kind == 'lit' else placeholder(kind, code)
                   for kind, code in tokens(body))


def encode(text, enc):
    """Readable text -> body bytes: each placeholder becomes its code; text goes out one 01 22 per
    line. enc encodes one line of characters (codetable.encoder)."""
    out, pos = [], 0
    for m in list(PLACEHOLDER.finditer(text)) + [None]:
        chunk = text[pos:m.start() if m else len(text)]
        for line in re.findall(r'[^\n]*\n|[^\n]+', chunk):
            out.append(LIT + enc(line.rstrip('\n')) + (b'\n' if line.endswith('\n') else b''))
        if m:
            out.append(code_of(m.group(0)))
            pos = m.end()
    return b''.join(out)


def messages(path, table):
    """{id: (head, body, readable)} for every message of a MESSAGE.S6 that prints text."""
    out = {}
    for p, recs in enumerate(load(path)):
        for r, rec in enumerate(recs):
            for m, seg in enumerate(rec.split(END)):
                head, body = split(seg)
                text = render(body, table)
                if PLACEHOLDER.sub('', text).strip():
                    out[f'p{p:02d}-r{r:03d}-m{m:02d}'] = (head, body, text)
    return out
