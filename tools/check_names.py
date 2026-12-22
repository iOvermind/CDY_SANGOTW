"""For every officer name in a Japanese message, check that the aligned Chinese message contains the
専名表 form. Reports misses so name typos in a candidate translation can be fixed before shipping.
Usage: python3 -I tools/check_names.py <jp.jsonl> <tc.jsonl> [text-key] > report.tsv"""
import csv, json, sys

jp = {x['id']: x['text'] for x in map(json.loads, open(sys.argv[1], encoding='utf-8'))}
key = sys.argv[3] if len(sys.argv) > 3 else 'text'
tc = {x['id']: x[key] for x in map(json.loads, open(sys.argv[2], encoding='utf-8'))}
names = [(r['jp'], r['tc']) for r in csv.DictReader(open('work/glossary/proper_nouns.tsv', encoding='utf-8'), delimiter='\t')
         if r['kind'] == 'officer' and len(r['jp']) >= 2]
names.sort(key=lambda n: -len(n[0]))  # longest first so 夏侯淵 wins over 夏侯
checked = missed = 0
print('id\tjp_name\texpected_tc')
for i, t in jp.items():
    if i not in tc:
        continue
    seen = t
    for j, c in names:
        if j in seen:
            seen = seen.replace(j, '＿')
            checked += 1
            if c not in tc[i]:
                missed += 1
                print(f'{i}\t{j}\t{c}')
print(f'# checked {checked} name occurrences, {missed} not found in the aligned text', file=sys.stderr)
