"""Draft the decision table for the exe strings: one row per text string of the Steam 版 .data, with
a proposed class, the official Taiwan counterpart from align_cd_strings.py (the 1999 update exe
San6_2000.exe first, the 繁中光碟版 SAN6.EXE where the update has none), and whether every reference can
be redirected (needed when the translation outgrows the slot).

Classes:
  debug     every reference feeds the debug logger (sub_1B3180), or the text is a trace line
  file      a path, file name or registry key
  font      a font face name
  reading   half-width katakana only (the 讀音 data stays kana; UI labels among them are reviewed)
  unref     no reference: in-place only, and only if it is a known table entry
  ui        everything else

Usage: python3 -I tools/exe_draft.py <exe_strings.jsonl> <out.tsv> <source>=<align.jsonl>...  (primary first)"""
import json, re, sys

DEBUG_LOGGER = 'sub_1B3180'
RELOCATABLE = {'push', 'mov-imm', 'lea', 'pointer'}
HALF = re.compile('^[｡-ﾟ]+$')
TRACE = re.compile(r'::|\.cpp|ERROR|Error|error|-->|==>|[A-Za-z]{4,}.*\n$|\n$')


def klass(r):
    t = r['text']
    refs = [x for x in r['refs'] if x['kind'] != 'none']
    if not refs:
        return 'unref'
    if all(x.get('call') == DEBUG_LOGGER for x in refs):
        return 'debug'
    if '\\' in t or re.search(r'\.(s6|bmp|ini|exe|dll|txt|dat|wav|mid|hlp|cnt|ttf|tte)\b', t, re.I):
        return 'file'
    if 'ＭＳ' in t:
        return 'font'
    if HALF.match(t):
        return 'reading'
    if TRACE.search(t) and re.search('[A-Za-z]', t):
        return 'debug'
    return 'ui'


def main(strings, out, *aligns):
    al = {}
    for spec in reversed(aligns):  # the primary source wins
        source, path = spec.split('=', 1)
        for r in map(json.loads, open(path, encoding='utf-8')):
            if 'cd' in r or r['rva'] not in al:
                al[r['rva']] = dict(r, source=source if 'cd' in r else '')
    cols = ['rva', 'jp', 'bytes', 'slot', 'refs', 'relocatable', 'class', 'official', 'source', 'method', 'sim']
    with open(out, 'w', encoding='utf-8') as f:
        f.write('\t'.join(cols) + '\n')
        for r in map(json.loads, open(strings, encoding='utf-8')):
            if r['rva'] not in al and not HALF.match(r['text']):
                continue
            a = al.get(r['rva'], {})
            refs = [x for x in r['refs'] if x['kind'] != 'none']
            kinds = ','.join(sorted({x['kind'] for x in refs}))
            row = [r['rva'], r['text'].replace('\n', '\\n'), r['bytes'], r['slot'], kinds,
                   'y' if refs and all(x['kind'] in RELOCATABLE for x in refs) and not r['inner_refs'] else 'n',
                   klass(r), a.get('cd', '').replace('\n', '\\n'), a.get('source', ''), a.get('method', ''), a.get('sim', '')]
            f.write('\t'.join(map(str, row)) + '\n')


if __name__ == '__main__':
    main(*sys.argv[1:])
