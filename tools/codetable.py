"""字碼表: the one owner of the inside encoding.

Inside the game every byte string is Shift-JIS (cp932) plus the codes of this table. A character with a
cp932 code keeps it; the game's own 外字 keep their F040-F0A1 codes (tools/data/gaiji.tsv); every other
character gets the next free custom code, first in lead bytes 0x85-0x86 (unassigned in cp932), then in
the user-defined area F0A2-F9FC. Codes are handed out in the order the sources list their text, so
adding text at the end never moves an existing code.

Sources, in order: the resource translations, the exe string patches, the names of the data files
(tools/data/names_tc.tsv), then the messages (tools/data/message_tc/). Names go before messages because
save files keep names in this encoding: the message translation, which grows the most, must not move
their codes.
The DLL reads the table as san6cht.tbl (CODE=char per line, CRLF).

Usage: python3 -I tools/codetable.py <out.tbl>"""
import os, sys
sys.path.insert(0, os.path.dirname(__file__))

DATA = os.path.join(os.path.dirname(__file__), 'data')
GAIJI_FIRST, GAIJI_LAST = 0xF040, 0xF0A1


def custom_codes():
    """Every custom code in assignment order."""
    for lead, first in [(0x85, 0x40), (0x86, 0x40)] + [(0xF0, 0xA2)] + [(lead, 0x40) for lead in range(0xF1, 0xFA)]:
        for trail in range(first, 0xFD):
            if trail != 0x7F:
                yield lead << 8 | trail


def in_cp932(ch):
    try:
        ch.encode('cp932')
        return True
    except UnicodeEncodeError:
        return False


def gaiji():
    """{code: char} for the game's 外字; every code F040-F0A1 the game uses must map."""
    rows = [line.split('\t') for line in open(os.path.join(DATA, 'gaiji.tsv'), encoding='utf-8').read().splitlines()]
    assert rows[0][:2] == ['sjis', 'char'], rows[0]
    out = {int(r[0], 16): r[1] for r in rows[1:]}
    assert all(GAIJI_FIRST <= c <= GAIJI_LAST and len(ch) == 1 for c, ch in out.items()), 'bad gaiji row'
    return out


def build(texts):
    """{code: char}: the 外字 plus a custom code for each character of texts that cp932 and the 外字 lack."""
    table = gaiji()
    have = set(table.values())
    codes = custom_codes()
    for text in texts:
        for ch in text:
            if ch in have or ch < '\x80' or in_cp932(ch):
                continue
            code = next(codes, None)
            assert code is not None, 'out of custom codes'
            table[code] = ch
            have.add(ch)
    return table


def sources():
    """The text of every source, in assignment order."""
    import build_message, build_rsrc, exe_tc, build_names
    yield from (tc for _, tc in build_rsrc.load_tsv().values())
    yield from (tc for _, _, tc in exe_tc.load())
    yield from build_names.texts()
    yield from build_message.texts()


def table():
    return build(sources())


def encoder(table):
    """char -> bytes in the inside encoding: cp932 first, then the table."""
    rev = {}
    for code, ch in table.items():
        rev.setdefault(ch, code.to_bytes(2, 'big'))

    def enc(text):
        out = b''
        for ch in text:
            if in_cp932(ch):
                out += ch.encode('cp932')
            elif ch in rev:
                out += rev[ch]
            else:
                raise ValueError(f'no inside code for {ch!r} U+{ord(ch):04X}')
        return out
    return enc


def decode(data, table):
    """Inside-encoded bytes -> str, the way the DLL decodes them."""
    out, i = [], 0
    while i < len(data):
        b = data[i]
        if (0x81 <= b <= 0x9F or 0xE0 <= b <= 0xFC) and i + 1 < len(data):
            code = b << 8 | data[i + 1]
            out.append(table.get(code) or data[i:i + 2].decode('cp932', 'replace'))
            i += 2
        else:
            out.append(data[i:i + 1].decode('cp932', 'replace'))
            i += 1
    return ''.join(out)


def write(table, path):
    with open(path, 'w', encoding='utf-8', newline='\r\n') as o:
        for code, ch in sorted(table.items()):
            o.write(f'{code:04X}={ch}\n')


def stats(table):
    custom = [c for c in table if not GAIJI_FIRST <= c <= GAIJI_LAST]
    total = sum(1 for _ in custom_codes())
    return f'{len(table) - len(custom)} gaiji, {len(custom)} custom codes of {total} ({total - len(custom)} free)'


if __name__ == '__main__':
    t = table()
    write(t, sys.argv[1])
    print(stats(t), file=sys.stderr)
