"""Style lint for Chinese translations of San6 messages. Rules:
  end-punct: every non-dialogue message ends with sentence punctuation (official CD convention:
             event titles and chronicle lines end in 。 even though the Japanese has none).
  kana:      no Japanese kana left in the Chinese.
  digits:    no full-width digits (counts in Chinese numerals, values in half-width).
  width:     no line wider, and no more lines, than the cap of its part (tools/data/line_caps.tsv).
Usage: python3 -I tools/lint_tc.py <source.jsonl> <translation.jsonl> [--fix]
--fix appends 。 where end-punct fails and rewrites the file in place."""
import json, re, sys

END = ('。', '！', '？', '」', '』', '…', '）')
KANA = re.compile(r'[぀-ヿ]')
FULL_DIGIT = re.compile('[０-９]')
src = {x['id']: x for x in map(json.loads, open(sys.argv[1], encoding='utf-8'))}
rows = [json.loads(l) for l in open(sys.argv[2], encoding='utf-8')]
fix = '--fix' in sys.argv
problems = 0
CAPS = {l.split('\t')[0]: (int(l.split('\t')[1]), int(l.split('\t')[2]))
        for l in open('tools/data/line_caps.tsv', encoding='utf-8').read().splitlines()[1:]}
for r in rows:
    kind = src[r['id']]['kind']
    if kind != 'dialogue' and not r['tc'].rstrip().endswith(END):
        problems += 1
        if fix:
            r['tc'] = r['tc'].rstrip() + '。'
        else:
            print(f"{r['id']}\tend-punct\t{r['tc'][-12:]!r}")
    chars, nlines = CAPS[r['id'][:3]]
    ls = r['tc'].split('\n')
    if len(ls) > nlines or max(len(l) for l in ls) > chars:
        problems += 1
        print(f"{r['id']}\twidth\t{len(ls)} lines, widest {max(len(l) for l in ls)} (cap {nlines}x{chars})")
    if KANA.search(r['tc']):
        problems += 1
        print(f"{r['id']}\tkana\t{KANA.findall(r['tc'])}")
    if FULL_DIGIT.search(r['tc']):
        problems += 1
        print(f"{r['id']}\tdigits\t{FULL_DIGIT.findall(r['tc'])}")
if fix:
    with open(sys.argv[2], 'w', encoding='utf-8') as o:
        for r in rows:
            o.write(json.dumps(r, ensure_ascii=False) + '\n')
print(f'# {problems} problem(s){" (end-punct fixed)" if fix else ""}', file=sys.stderr)
sys.exit(1 if problems and not fix else 0)
