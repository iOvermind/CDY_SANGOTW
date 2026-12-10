"""The Japanese strings of San3.exe (三國志Ⅲ, Steam) and their translation batches.

The input is extract_exe_strings.py's output for the decrypted image (jp jsonl, one row per string with
its slot and references); the decrypted image itself stays in scratch. Kept: every string of .rdata or
.data that the code references. Font faces and the save-folder format stay Japanese (the DLL swaps the
faces; the save folder is shared with the Japanese game). The full-width number lists (ages, years) are
rewritten here, in half-width digits, not by translators.

A translation may outgrow its slot only when every reference to the string can be redirected (push,
mov imm32, lea disp32, or an aligned pointer); otherwise it must fit `max_bytes` (inside encoding: one
byte per ASCII character, two per other character).

  draft <strings.jsonl> <outdir> [N]   write N batch files B1..BN.jsonl (rva, jp, max_bytes, calls, tc, notes)
  check <batch.jsonl>...               list each row's problems
  merge <strings.jsonl> <batch.jsonl>...   write tools/data/san3_exe_tc.tsv (rva, jp, tc)
  fixed <strings.jsonl> <san3_dump.bin>    write tools/data/san3_fixed_copies.tsv: strings the code copies
                                       with a fixed length (mov esi, string; ... rep movs), which caps them
                                       at the original's bytes wherever they live"""
import json, os, re, sys
sys.path.insert(0, os.path.dirname(__file__))
import tc_rules

DATA = os.path.join(os.path.dirname(__file__), 'data')
TSV = os.path.join(DATA, 'san3_exe_tc.tsv')
FIXED = os.path.join(DATA, 'san3_fixed_copies.tsv')
RELOCATABLE = {'push', 'mov-imm', 'lea', 'pointer'}
FMT = re.compile(r'%[-+ #0-9.]*[a-zA-Z]')
KANA = re.compile('[぀-ヿｦ-ﾟ]')
HALF_PUNCT = re.compile(r'[!?,:;.]')
CITY = re.compile(r'(%[0-9]*d)\.(?=%s)')  # %d.%s: city number and name
FULL_NUMBER = re.compile('[０-９]+')
LINE_CHARS = 29        # the widest line of the original messages
FORMAT_BUFFER = 255    # wvsprintfA into 0x104 bytes
ARG_BYTES = {'s': 12, 'd': 4, 'u': 4, 'l': 10}


# Strings with colour codes (ESC C n), which extract_exe_strings.py leaves out: {rva: (jp, tc)}.
ESCAPED = {
    '0B7858': ('1.承知する 2.拒否する \x1bC%d3.条件提示\n\x1bC%d4.軍師助言 \x1bC75.使者捕縛 6. 情  報',
               '1.同意 2.拒絕 \x1bC%d3.提出條件\n\x1bC%d4.軍師建言 \x1bC75.扣押使者 6. 資  訊'),
    '0B7C74': ('\x1bC2このデータディスクは使えません\x07\x1bC7', '\x1bC2無法使用這張資料磁片\x07\x1bC7'),
    '0B80A8': ('\x1bC%c%s\x1bC7の戦術', '\x1bC%c%s\x1bC7的戰術'),
    '0BF224': ('\x1bC6武将名%6s\x1bC7', '\x1bC6武將名%6s\x1bC7'),
}


def kept(row):
    t = row['text']
    return row['refs'] and not re.search('ゴシック|ｺﾞｼｯｸ|明朝|書体|Koei', t)


def mechanical(jp):
    """The translation of a row no translator needs to see, or None."""
    if re.fullmatch('[０-９]+', jp):
        return jp.translate({0xFF10 + i: 0x30 + i for i in range(10)})
    if re.fullmatch('[－ ]+', jp) or re.fullmatch(r'\d+\.\w+', jp):  # 46.南海: a column-width sample
        return jp
    return None


def relocatable(row):
    refs = [x for x in row['refs'] if x['kind'] != 'none']
    return bool(refs) and not row['inner_refs'] and all(x['kind'] in RELOCATABLE for x in refs)


def fixed_copies():
    if not os.path.exists(FIXED):
        return set()
    return {l.split('\t')[0] for l in open(FIXED, encoding='utf-8').read().splitlines()[1:]}


def limit(row, fixed=None):
    """Bytes a translation may take, or None when it can move. Code that reads the string itself (a
    refused reference, often inline dwords) or copies it with a fixed count takes the original's bytes:
    no more than those."""
    if row['rva'] in (fixed_copies() if fixed is None else fixed):
        return min(row['slot'], size(row['text']))
    if relocatable(row):
        return None
    if any(x['kind'] == 'refused' for x in row['refs']):
        return min(row['slot'], size(row['text']))
    return row['slot']


def size(text):
    return sum(1 if ord(c) < 0x80 else 2 for c in text)


def width(line):
    return sum(0.5 if ord(c) < 0x80 or 0xFF61 <= ord(c) <= 0xFF9F else 1 for c in FMT.sub('ＸＸ', line))


def draft(strings, outdir, n=4):
    rows = [json.loads(l) for l in open(strings, encoding='utf-8')]
    out = []
    for r in rows:
        if not kept(r) or mechanical(r['text']) is not None:
            continue
        calls = sorted({x['call'] for x in r['refs'] if x.get('call')})
        out.append({'rva': r['rva'], 'jp': r['text'], 'max_bytes': limit(r),
                    'calls': calls, 'tc': '', 'notes': ''})
    os.makedirs(outdir, exist_ok=True)
    n = int(n)
    step = -(-len(out) // n)
    for i in range(n):
        with open(os.path.join(outdir, f'B{i + 1}.jsonl'), 'w', encoding='utf-8') as f:
            for r in out[i * step:(i + 1) * step]:
                f.write(json.dumps(r, ensure_ascii=False) + '\n')
    print(f'{len(out)} rows in {n} batches -> {outdir}', file=sys.stderr)


def problems(row):
    jp, tc = row['jp'], row['tc']
    if not tc:
        return ['tc empty']
    out = []
    if FMT.findall(jp) != FMT.findall(tc):
        out.append(f'format directives {FMT.findall(tc)} != {FMT.findall(jp)}')
    if '\x1b' in jp and re.findall('\x1b..', jp) != re.findall('\x1b..', tc):
        out.append('control codes differ')
    if KANA.search(tc):
        out.append('kana: ' + ''.join(sorted(set(KANA.findall(tc)))))
    if HALF_PUNCT.search(FMT.sub('', CITY.sub(r'\1', tc))):
        out.append('half-width punctuation')
    out += tc_rules.problems(tc)
    if row.get('max_bytes') is not None and size(tc) > row['max_bytes']:
        out.append(f'{size(tc)} bytes, the slot holds {row["max_bytes"]}')
    lines, jlines = tc.split('\n'), jp.split('\n')
    if len(lines) > max(len(jlines), 1) + (1 if len(jlines) < 3 else 0):
        out.append(f'{len(lines)} lines, the original has {len(jlines)}')
    wide = [l for l in lines if width(l) > LINE_CHARS]
    if wide:
        out.append(f'line wider than {LINE_CHARS}: {wide[0]!r}')
    expanded = size(FMT.sub('', tc)) + sum(ARG_BYTES.get(f[-1], 12) for f in FMT.findall(tc))
    if expanded > FORMAT_BUFFER:
        out.append(f'{expanded} bytes once formatted, the buffer holds {FORMAT_BUFFER}')
    return out


def check(*paths):
    total = 0
    for path in paths:
        for line in open(path, encoding='utf-8'):
            row = json.loads(line)
            for p in problems(row):
                print(f'{os.path.basename(path)} {row["rva"]} {row["jp"]!r}: {p}')
                total += 1
    print(f'# {total} problem(s)')
    return total


def merge(strings, *batches):
    rows = [json.loads(l) for l in open(strings, encoding='utf-8')]
    done = {}
    for path in batches:
        for line in open(path, encoding='utf-8'):
            r = json.loads(line)
            if r['tc'] and not problems(r):
                done[r['rva']] = r['tc']
    out = ['rva\tjp\ttc']
    esc = lambda s: s.replace('\n', '\\n').replace('\t', '\\t')
    for r in rows:
        if not kept(r):
            continue
        tc = mechanical(r['text'])
        tc = done.get(r['rva']) if tc is None else tc
        if tc and tc != r['text']:
            out.append(f"{r['rva']}\t{esc(r['text'])}\t{esc(tc)}")
    out += [f'{rva}\t{esc(jp)}\t{esc(tc)}' for rva, (jp, tc) in ESCAPED.items()]
    with open(TSV, 'w', encoding='utf-8') as f:
        f.write('\n'.join(out) + '\n')
    print(f'{len(out) - 1} rows -> {TSV}', file=sys.stderr)


def fixed(strings, dump):
    import capstone
    image = open(dump, 'rb').read()
    md = capstone.Cs(capstone.CS_ARCH_X86, capstone.CS_MODE_32)
    out = ['rva\tat']
    for line in open(strings, encoding='utf-8'):
        r = json.loads(line)
        for x in r['refs']:
            if x['kind'] != 'mov-imm':
                continue
            at = int(x['at'], 16)
            ins = list(md.disasm(image[at:at + 60], 0x400000 + at))[:10]
            if ins and ins[0].op_str.startswith('esi,') and any('movs' in i.mnemonic for i in ins):
                out.append(f"{r['rva']}\t{x['at']}")
                break
    with open(FIXED, 'w', encoding='utf-8') as f:
        f.write('\n'.join(out) + '\n')
    print(f'{len(out) - 1} strings copied with a fixed length -> {FIXED}', file=sys.stderr)


if __name__ == '__main__':
    cmd, *args = sys.argv[1:]
    r = {'draft': draft, 'check': check, 'merge': merge, 'fixed': fixed}[cmd](*args)
    sys.exit(1 if cmd == 'check' and r else 0)
