"""Translations of strings inside San6WPK.exe (tools/data/exe_tc.tsv: rva, jp, tc).

A translation that fits the string's slot (the string, its terminator, and the zero padding up to the
next 4-byte boundary; one NUL kept) is written over the original in the unpacked image. One that does
not fit is relocated: the DLL keeps it in its own memory and rewrites every reference to the original
VA. Those references are listed in tools/data/exe_refs.tsv (rva, site, at, kind), written by --refs
from extract_exe_strings.py's output, and only when every reference of the string is an operand the
sweep verified (push imm32, mov imm32, lea disp32, an aligned pointer-table dword). The build checks
that each site holds the string's VA and that the instruction at `at` has the expected opcode. The
choice popups' translated button labels go out with their Japanese lengths (g_choice_labels), and the
message buffer's size (build_message.CODE) as g_code_patches.

Usage: python3 -I tools/exe_tc.py <san6_dump.bin> <out.h>
       python3 -I tools/exe_tc.py --refs <exe_strings.jsonl>   (rewrites exe_refs.tsv, prints refusals)"""
import json, os, re, struct, sys
sys.path.insert(0, os.path.dirname(__file__))
import build_message, codetable, jptable, tc_rules

TSV = os.path.join(codetable.DATA, 'exe_tc.tsv')
REFS = os.path.join(codetable.DATA, 'exe_refs.tsv')
BASE = 0x400000
TEXT = (0x1000, 0x30E53A)
RELOCATABLE = ('push', 'mov-imm', 'lea', 'pointer')
FMT = re.compile(r'%[-+ #0-9.]*\w')
# Where the button labels of the question-and-buttons popups (dialog 202, made by 0x5B5860 from 11 calls)
# come from: pointer tables (rva, entries) and the strings 張松's two CStrings are made from. The DLL sizes
# each button by its Japanese label (g_choice_labels); tools/check_choice_labels.py checks the 11 calls.
CHOICE_TABLES = ((0x36BF1C, 90), (0x36C750, 3), (0x36C9D4, 3), (0x3730C8, 2), (0x373114, 4), (0x373124, 2),
                 (0x3731E4, 2), (0x373228, 2), (0x3733E0, 2), (0x37A984, 3))
CHOICE_STRINGS = (0x37326C, 0x37327C)


def load(path=TSV):
    """[(rva, jp, tc)]; \\n in the tsv is a newline, \\t a tab, \\x1b the escape of a colour code."""
    lines = jptable.read(path).split('\n')
    assert lines[0] == 'rva\tjp\ttc', lines[0]
    out = []
    for line in lines[1:]:
        if line:
            rva, jp, tc = line.split('\t')
            out.append((int(rva, 16), *(s.replace('\\n', '\n').replace('\\t', '\t').replace('\\x1b', '\x1b') for s in (jp, tc))))
    return out


def load_refs(path=REFS):
    """{string rva: [(site, at, kind)]}"""
    out = {}
    lines = open(path, encoding='utf-8').read().split('\n')
    assert lines[0] == 'rva\tsite\tat\tkind', lines[0]
    for line in lines[1:]:
        if line:
            rva, site, at, kind = line.split('\t')
            out.setdefault(int(rva, 16), []).append((int(site, 16), int(at, 16), kind))
    return out


def slot(image, rva, old):
    """Bytes available for the new string, its NUL excluded."""
    end = rva + len(old) + 1
    while end % 4 and image[end] == 0:
        end += 1
    return end - rva - 1


def site_problem(image, rva, site, at, kind, text=TEXT):
    """Why this reference cannot be rewritten, or None."""
    if struct.unpack_from('<I', image, site)[0] != BASE + rva:
        return f'site {site:06X} does not hold the VA'
    op = image[at]
    in_text = text[0] <= site < text[1]
    ok = {'push': in_text and op == 0x68 and site == at + 1,
          'mov-imm': in_text and (0xB8 <= op <= 0xBF and site == at + 1 or op == 0xC7),
          'lea': in_text and op == 0x8D and image[at + 1] & 0xC7 == 0x05 and site == at + 2,
          'pointer': not in_text and site % 4 == 0 and site == at}.get(kind)
    return None if ok else f'site {site:06X}: not a {kind} reference'


def problems(image, rva, jp, tc, enc, refs, text=TEXT):
    """(original bytes, slot size, new bytes, [why the row cannot be applied])"""
    old, errors = jp.encode('cp932'), []
    if image[rva:rva + len(old) + 1] != old + b'\0':
        errors.append(f'image has {image[rva:rva + len(old) + 1]!r}')
    size = slot(image, rva, old)
    try:
        new = enc(tc)
    except ValueError as e:
        return old, size, b'', [str(e)]
    if len(new) > size:
        if rva not in refs:
            errors.append(f'{len(new)} bytes encoded, slot holds {size}, and no verified references to relocate')
        else:
            errors += [p for site, at, kind in refs[rva] if (p := site_problem(image, rva, site, at, kind, text))]
    if FMT.findall(jp) != FMT.findall(tc):
        errors.append('format directives differ')
    return old, size, new, errors + tc_rules.problems(tc)


def c_bytes(b):
    return '"' + ''.join(f'\\x{x:02x}' for x in b) + '"'


def fnv1a(b):
    """FNV-1a, 32 bits: the digest the DLLs know original bytes by (src/dll/digest.h)."""
    h = 0x811C9DC5
    for x in b:
        h = (h ^ x) * 0x01000193 & 0xFFFFFFFF
    return h


def c_digest(b):
    """'length, digest' of an original string up to its first NUL, as the DLL compares it (then a NUL)."""
    b = b.split(b'\0', 1)[0]
    return f'{len(b)}, 0x{fnv1a(b):08x}'


def choice_labels(image, rows, enc):
    """{translated label bytes: Japanese length} of every choice popup label; exits if one translation
    stands for Japanese labels of different lengths."""
    rvas = [struct.unpack_from('<I', image, t + 4 * k)[0] - BASE for t, n in CHOICE_TABLES for k in range(n)]
    out = {}
    for rva in rvas + list(CHOICE_STRINGS):
        jp = image[rva:image.index(b'\0', rva)]
        if rva not in rows:
            continue  # untranslated: its own length is the Japanese one
        tc = enc(rows[rva])
        if out.setdefault(tc, len(jp)) != len(jp):
            sys.exit(f'choice label {rows[rva]!r} stands for Japanese labels of {out[tc]} and {len(jp)} bytes')
    return out


def main(dump, out):
    image = open(dump, 'rb').read()
    enc = codetable.encoder(codetable.table())
    refs = load_refs()
    inplace, relocs, sites, errors = [], [], [], []
    for rva, jp, tc in load():
        old, size, new, why = problems(image, rva, jp, tc, enc, refs)
        errors += [f'{rva:06X} {jp!r}: {w}' for w in why]
        if len(new) <= size:
            inplace.append(f'    {{0x{rva:06x}, {size + 1}, {c_digest(old)}, {c_bytes(new)}}},')
        else:
            relocs.append(f'    {{0x{rva:06x}, {len(sites)}, {len(refs[rva])}, {c_digest(old)}, {c_bytes(new)}}},')
            sites += [f'0x{site:06x}' for site, _, _ in refs[rva]]
    if errors:
        sys.exit('\n'.join(errors))
    labels = choice_labels(image, {rva: tc for rva, _, tc in load()}, enc)
    with open(out, 'w') as f:
        f.write('/* Generated by tools/exe_tc.py from tools/data/exe_tc.tsv and exe_refs.tsv. */\n')
        f.write('/* {rva, slot bytes with NUL, original length, its digest (src/dll/digest.h), tc bytes} */\n')
        f.write('static const ExeString g_exe_strings[] = {\n' + '\n'.join(inplace) + '\n};\n')
        f.write('/* {rva, first site, site count, original length, its digest, tc bytes} */\n')
        f.write('static ExeReloc g_exe_relocs[] = {\n' + '\n'.join(relocs or ['    {0}']) + '\n};\n')
        f.write('static const DWORD g_exe_sites[] = {' + ', '.join(sites or ['0']) + '};\n')
        f.write(f'#define NEXERELOC {len(relocs)}\n')
        f.write('/* {label bytes, Japanese length}: the choice popups\' translated button labels */\n')
        f.write('static const ChoiceLabel g_choice_labels[] = {\n' +
                '\n'.join(f'    {{{c_bytes(tc)}, {n}}},' for tc, n in sorted(labels.items())) + '\n};\n')
        f.write('/* {rva, length, jp bytes, tc bytes}: .text rewritten after SteamStub decrypts it */\n#define CODE_PATCHES 1\n')
        f.write('static const CodePatch g_code_patches[] = {\n' + '\n'.join(
            f'    {{0x{rva:06x}, {len(jp)}, {c_bytes(jp)}, {c_bytes(tc)}}},' for rva, jp, tc in build_message.CODE) + '\n};\n')
        f.write(f'#define NCODEPATCHES {len(build_message.CODE)}\n')
    for rva, jp, _ in build_message.CODE:
        assert image[rva:rva + len(jp)] == jp, f'code at {rva:06X} differs'
    print(f'{len(inplace)} exe strings in place, {len(relocs)} relocated through {len(sites)} references', file=sys.stderr)


def write_refs(strings, tsv=TSV, refs_path=REFS, enc=None, served=None):
    """exe_refs.tsv for every row that outgrows its slot; refusals go to stdout. served(rva, ref): the
    reference is served some other way (San3's copy stubs) and needs no rewriting."""
    rows = {int(r['rva'], 16): r for r in map(json.loads, open(strings, encoding='utf-8'))}
    enc = enc or codetable.encoder(codetable.table())
    out, refused = [], []
    for rva, jp, tc in load(tsv):
        r = rows.get(rva)
        if r is None or len(enc(tc)) <= r['slot']:
            continue
        refs = [x for x in r['refs'] if x['kind'] != 'none' and not (served and served(rva, x))]
        bad = [x for x in refs if x['kind'] not in RELOCATABLE]
        if served and not refs and any(served(rva, x) for x in r['refs']):
            continue
        if not refs or bad or r['inner_refs']:
            why = 'no references' if not refs else 'references into the string' if r['inner_refs'] else \
                '; '.join(f"{x['site']} {x['insn']}" for x in bad)
            refused.append(f'{rva:06X}\t{jp!r}\t{len(enc(tc))}>{r["slot"]}\t{why}')
            continue
        out += [f"{rva:06X}\t{x['site']}\t{x.get('at', x['site'])}\t{x['kind']}" for x in refs]
    # strings the extractor does not list (ASCII only, as San5's "up") keep the references written by hand
    if os.path.exists(refs_path):
        kept = [line for line in open(refs_path, encoding='utf-8').read().splitlines()[1:]
                if line and int(line.split('\t')[0], 16) not in rows]
        out = sorted(out + kept)
    with open(refs_path, 'w', encoding='utf-8') as f:
        f.write('rva\tsite\tat\tkind\n' + ''.join(line + '\n' for line in out))
    print('\n'.join(refused))
    print(f'{len(out)} references written, {len(refused)} strings refused', file=sys.stderr)


if __name__ == '__main__':
    if sys.argv[1] == '--refs':
        write_refs(sys.argv[2])
    else:
        main(*sys.argv[1:])
