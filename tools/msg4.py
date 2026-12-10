"""MESSAGE.S4 and PREMSG.S4 of 三國志Ⅳ PK (San4WPK): LS11 files whose parts are a u16 offset table and the
records it points at. Unlike San5 and San6 a part has no record count (it is the first offset / 2) and a
record's text has no 01 22 lead-in (docs/notes/san4pk-survey.md, "MESSAGE.S4 的格式").

    parts(path)   -> [[record bytes, ...], ...]
    pack(parts, dic) -> bytes of the LS11 file
    part(records) -> bytes of one part"""
import os, struct, sys
sys.path.insert(0, os.path.dirname(__file__))
import ls11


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


if __name__ == '__main__':
    src = sys.argv[1]
    ps = parts(src)
    assert [part(r) for r in ps] == list(ls11.unpack(open(src, 'rb').read())), 'parts do not rebuild'
    print(f'{len(ps)} parts, {sum(map(len, ps))} records: rebuild ok')
