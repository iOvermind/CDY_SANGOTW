"""Collect (Japanese, Traditional Chinese) pairs of short fixed-width strings from data files that
have the same size on the Steam and CD sides (scenario, battle and city data). A differing byte is
widened to its NUL-terminated field; fields that decode as text on both sides become a pair.
Kana-reading fields are blank on the CD side and drop out. Only short fields (<= MAXLEN chars) are
kept, so this yields proper nouns and labels, not dialogue.
Usage: python3 -I tools/extract_pairs.py <steam_dir> <cd_dir> <out.tsv> FILE..."""
import collections, os, sys

MAXLEN = 8
MIN_COUNT = 20
HERE = os.path.dirname(__file__)
GAIJI = {int(l.split('\t')[0], 16): l.split('\t')[1]
         for l in open(os.path.join(HERE, 'data', 'gaiji.tsv'), encoding='utf-8').read().splitlines()[1:]}

def is_sjis_lead(b): return 0x81 <= b <= 0x9f or 0xe0 <= b <= 0xf0

def dec_jp(raw):
    out, i = [], 0
    while i < len(raw):
        b = raw[i]
        if is_sjis_lead(b) and i + 1 < len(raw):
            code = int.from_bytes(raw[i:i + 2], 'big')
            if b == 0xf0:
                out.append(GAIJI.get(code, '〔%04X〕' % code))
            else:
                try: out.append(raw[i:i + 2].decode('cp932'))
                except UnicodeDecodeError: return None
            i += 2
        else:
            return None  # half-width kana = reading field, or binary
    return ''.join(out).strip()

def dec_tc(raw):
    try:
        s = raw.decode('big5hkscs').strip()
    except UnicodeDecodeError:
        return None
    return s if s and all(ord(c) > 0x2e7f and c.isprintable() for c in s) else None

def field_at(a, i):
    # Names often follow a binary field with no NUL in between, so walk back only over
    # double-byte characters (lead byte >= 0x81), two bytes at a time.
    s = i - (i % 2 != 0 and False)
    while s >= 2 and is_sjis_lead(a[s - 2]) and a[s - 1] >= 0x40 and i - s < 2 * MAXLEN:
        s -= 2
    if not (is_sjis_lead(a[s]) if s < len(a) else False):
        s += 1
    return s, a.find(b'\0', s)

def pairs(a, b):
    seen = set()
    for i in range(len(a)):
        if a[i] == b[i]:
            continue
        s, _ = field_at(a, i)
        if s in seen:
            continue
        seen.add(s)
        ea, eb = a.find(b'\0', s), b.find(b'\0', s)
        ja, tb = dec_jp(a[s:ea].rstrip(b' ')), dec_tc(b[s:eb].rstrip(b' '))
        if ja and tb and len(ja) <= MAXLEN and all(ord(c) > 0x2e7f or c == '〔' or c == '〕' for c in ja):
            yield ja, tb

if __name__ == '__main__':
    steam, cd, outp, *files = sys.argv[1:]
    found = collections.defaultdict(collections.Counter)
    for name in files:
        a = open(os.path.join(steam, name), 'rb').read()
        b = open(os.path.join(cd, name.upper()), 'rb').read()
        assert len(a) == len(b), name
        for ja, tb in pairs(a, b):
            found[ja][tb] += 1
    # Real fields repeat in every scenario file (>= MIN_COUNT hits); one-off hits are binary noise.
    # Drop strings that are only the tail of a longer kept string (a field read from mid-way).
    keep = {ja for ja, c in found.items() if sum(c.values()) >= MIN_COUNT}
    keep = {ja for ja in keep if not any(o != ja and o.endswith(ja) and sum(found[o].values()) >= sum(found[ja].values()) for o in keep)
            or len(ja) <= 2}
    with open(outp, 'w', encoding='utf-8') as o:
        o.write('jp\ttc\tcount\talternatives\n')
        for ja in sorted(keep):
            (tb, n), *alt = found[ja].most_common()
            o.write(f'{ja}\t{tb}\t{n}\t{"、".join(t for t, _ in alt)}\n')
    print(outp, len(found), 'distinct JP strings;', sum(1 for v in found.values() if len(v) > 1), 'with several TC renderings')
