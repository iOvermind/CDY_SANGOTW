"""San5 字碼表: the inside encoding of 三國志Ⅴ PK (San5WPK), the San5 counterpart of codetable.py.

Inside the game every byte string is Shift-JIS (cp932) plus the codes of this table. San5's text engine
masks JIS codes to 7 bits and sends EB9F-EBFC and EC40-EC9E to its own 外字 tables, so the custom codes
can only sit where cp932 is empty and the engine still reaches TextOutA (docs/notes/san5pk-survey.md):

    85 40 - 86 FC   376      EB 40 - EB 9E    94      EF 40 - EF FC   188
    EA A5 - EA FC    88      EC 9F - EC FC    94                      840 in all

Trail byte 7F is never used. The DLL's run-time path codes take F1-F9, outside these ranges.
The DLL reads the table as san5cht.tbl (CODE=char per line, CRLF), the same format as San6.

Usage: python3 -I tools/codetable5.py --ranges     prints the ranges and their sizes"""
import os, sys
sys.path.insert(0, os.path.dirname(__file__))
import codetable

RANGES = [(0x85, 0x40, 0xFC), (0x86, 0x40, 0xFC), (0xEA, 0xA5, 0xFC), (0xEB, 0x40, 0x9E), (0xEC, 0x9F, 0xFC),
          (0xEF, 0x40, 0xFC)]
RUNTIME_LEADS = range(0xF1, 0xFA)
in_cp932, encoder, decode, write = codetable.in_cp932, codetable.encoder, codetable.decode, codetable.write


def custom_codes():
    """Every custom code in assignment order."""
    for lead, first, last in RANGES:
        for trail in range(first, last + 1):
            if trail != 0x7F:
                yield lead << 8 | trail


CUSTOM = frozenset(custom_codes())
assert len(CUSTOM) == 840


def is_custom(code):
    return code in CUSTOM


def build(texts, pins=None):
    """{code: char}: pins first (code -> char, each a custom code), then the next free custom code for each
    character of texts that cp932 lacks."""
    table = dict(pins or {})
    assert all(is_custom(c) and not in_cp932(ch) and len(ch) == 1 for c, ch in table.items()), 'bad pin'
    assert len(set(table.values())) == len(table), 'a character pinned twice'
    have = set(table.values())
    free = (c for c in custom_codes() if c not in table)
    for text in texts:
        for ch in text:
            if ch in have or ch < '\x80' or in_cp932(ch):
                continue
            code = next(free, None)
            assert code is not None, 'out of custom codes'
            table[code] = ch
            have.add(ch)
    return table


if __name__ == '__main__':
    for lead, first, last in RANGES:
        n = sum(1 for t in range(first, last + 1) if t != 0x7F)
        print(f'{lead:02X}{first:02X}-{lead:02X}{last:02X}  {n}')
    print(f'total {len(CUSTOM)}')
