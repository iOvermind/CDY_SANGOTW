"""Pair the exe strings of the Steam 版 with those of the 繁中光碟版 (both from extract_exe_strings.py).

Both exes keep their literals in largely the same order, so the two lists are aligned by dynamic
programming (Needleman-Wunsch) over the text strings of each. A pair scores by what survives
translation: the kanji they share (Japanese forms mapped to traditional ones through the 專名表's
character pairs), their printf directives, their ASCII, and their length.

Each pair gets a method and a confidence:
  anchor      high    kanji/format overlap of at least 0.5
  between     medium  a run of unmatched strings between two anchors, equal in count on both sides
                      (paired in order, e.g. kana-only strings such as なし ↔ 無)
Anything else is left unpaired.

Usage: python3 -I tools/align_cd_strings.py <steam.jsonl> <cd.jsonl> <out.jsonl>"""
import json, os, re, sys
sys.path.insert(0, os.path.dirname(__file__))
import jptable

DATA = os.path.join(os.path.dirname(__file__), 'data')
FMT = re.compile(r'%[-+ #0-9.]*[a-zA-Z]')
HAN = re.compile('[一-鿿]')
TEXT = re.compile('[　-ヿ一-鿿！-～｡-ﾟ]')


def char_map():
    """{jp char: tc char} from same-length name pairs."""
    m = {}

    def add(jp, tc):
        if len(jp) == len(tc):
            for a, b in zip(jp, tc):
                if a != b and HAN.match(a) and HAN.match(b):
                    m.setdefault(a, b)
    rows = [l.split('\t') for l in jptable.read(os.path.join(DATA, 'names_officers.tsv')).splitlines()[1:]]
    for r in rows:
        for i in range(3):
            add(r[i], r[i + 3])
    for l in open(jptable.PROPER_NOUNS, encoding='utf-8').read().splitlines()[1:]:
        jp, tc = l.split('\t')[:2]
        add(jp, tc)
    return m


def is_text(r):
    """A literal of the program: in .data (.rdata holds tables whose bytes only happen to decode) and
    not a 3-byte pointer-like run."""
    t, raw = r['text'], r['bytes']
    if r['section'] != '.data' or not TEXT.search(t):
        return False
    return not (raw <= 3 and (ord(t[-1]) < 0x80 or ord(t[0]) < 0x80 or '\uff61' <= t[0] <= '\uff9f'))


def features(text, cmap=None):
    han = HAN.findall(text)
    if cmap is not None:
        han = [cmap.get(c, c) for c in han]
    ascii_ = re.sub(r'[^A-Za-z0-9]', '', FMT.sub('', text))
    return set(han), FMT.findall(text), ascii_, len(text)


def sim(a, b):
    ha, fa, aa, la = a
    hb, fb, ab, lb = b
    score, weight = 0.0, 0.0
    if ha or hb:
        score += len(ha & hb) / max(len(ha), len(hb))
        weight += 1
    if fa or fb:
        score += 1.0 if fa == fb else 0.0
        weight += 1
    if aa or ab:
        score += 1.0 if aa == ab else 0.0
        weight += 1
    return score / weight if weight else 0.0


def align(A, B):
    """[(i, j, sim)] from a global alignment of feature lists A, B."""
    n, m, gap = len(A), len(B), -0.15
    # band around the diagonal keeps the table small; the lists drift by at most a few hundred
    band = abs(n - m) + 400
    NEG = -1e9
    score = [[NEG] * (m + 1) for _ in range(n + 1)]
    move = [[0] * (m + 1) for _ in range(n + 1)]
    score[0][0] = 0
    for i in range(n + 1):
        lo, hi = max(0, i * m // max(n, 1) - band), min(m, i * m // max(n, 1) + band)
        for j in range(lo, hi + 1):
            if i == 0 and j == 0:
                continue
            best, how = NEG, 0
            if i and j and score[i - 1][j - 1] > NEG:
                s = sim(A[i - 1], B[j - 1])
                v = score[i - 1][j - 1] + (s - 0.3)
                if v > best:
                    best, how = v, 1
            if i and score[i - 1][j] + gap > best:
                best, how = score[i - 1][j] + gap, 2
            if j and score[i][j - 1] + gap > best:
                best, how = score[i][j - 1] + gap, 3
            score[i][j], move[i][j] = best, how
    pairs, i, j = [], n, m
    while i or j:
        how = move[i][j]
        if how == 1:
            pairs.append((i - 1, j - 1, sim(A[i - 1], B[j - 1])))
            i, j = i - 1, j - 1
        elif how == 2:
            i -= 1
        else:
            j -= 1
    return pairs[::-1]


def classify(pairs, steam, cd):
    """{steam index: (cd index, sim, method, confidence)}"""
    anchors = [(i, j, s) for i, j, s in pairs if s >= 0.5]
    out = {i: (j, s, 'anchor', 'high') for i, j, s in anchors}
    for (i0, j0, _), (i1, j1, _) in zip(anchors, anchors[1:]):
        gi, gj = list(range(i0 + 1, i1)), list(range(j0 + 1, j1))
        if gi and len(gi) == len(gj) and len(gi) <= 8:
            for i, j in zip(gi, gj):
                out[i] = (j, sim(steam[i], cd[j]), 'between', 'medium')
    return out


def main(steam_path, cd_path, out_path):
    cmap = char_map()
    steam = [r for r in map(json.loads, open(steam_path, encoding='utf-8')) if is_text(r)]
    cd = [r for r in map(json.loads, open(cd_path, encoding='utf-8')) if is_text(r)]
    A = [features(r['text'], cmap) for r in steam]
    B = [features(r['text']) for r in cd]
    paired = classify(align(A, B), A, B)
    with open(out_path, 'w', encoding='utf-8') as f:
        for i, r in enumerate(steam):
            row = {'rva': r['rva'], 'jp': r['text']}
            if i in paired:
                j, s, method, conf = paired[i]
                row.update(cd_rva=cd[j]['rva'], cd=cd[j]['text'], sim=round(s, 2), method=method, confidence=conf)
            f.write(json.dumps(row, ensure_ascii=False) + '\n')
    n = len(paired)
    print(f'{len(steam)} steam text strings, {len(cd)} cd; paired {n} '
          f'({sum(1 for v in paired.values() if v[3] == "high")} high)', file=sys.stderr)


if __name__ == '__main__':
    main(*sys.argv[1:])
