"""Merge the officer table and the other fixed-field pairs into one 專名表 (proper-noun table)
for translators: jp<TAB>tc<TAB>kind. Usage: python3 -I tools/build_glossary.py <out.tsv>"""
import csv, os, re, sys
sys.path.insert(0, os.path.dirname(__file__))
import jptable

D = 'tools/data/'
rows = {}
for r in csv.DictReader(jptable.open_(D + 'names_officers.tsv'), delimiter='\t'):
    rows.setdefault(r['jp_surname'] + r['jp_given'], (r['tc_surname'] + r['tc_given'], 'officer'))
    if r['jp_courtesy']:
        rows.setdefault(r['jp_courtesy'], (r['tc_courtesy'], 'courtesy'))
KANJI = re.compile(r'^[㐀-鿿豈-﫿\U00020000-\U0003134f]{2,}$')
for r in csv.DictReader(open(jptable.NAMES_MISC, encoding='utf-8'), delimiter='\t'):
    jp, tc = r['jp'], r['tc']
    if KANJI.match(jp) and KANJI.match(tc) and jp not in rows:
        rows[jp] = (tc, 'term')
# Official-CD renderings that history contradicts; see tools/data/name_fixes.tsv.
FIXES = [(r['cd'], r['fixed']) for r in csv.DictReader(open(D + 'name_fixes.tsv', encoding='utf-8'), delimiter='\t')]
def fix(tc):
    for bad, good in FIXES:
        tc = tc.replace(bad, good)
    return tc
rows = {jp: (fix(tc), kind) for jp, (tc, kind) in rows.items()}
# Terms the user decided; they override everything above. See tools/data/term_decisions.tsv.
for r in csv.DictReader(open(D + 'term_decisions.tsv', encoding='utf-8'), delimiter='\t'):
    rows[r['jp']] = (r['tc'], 'decision')
with open(sys.argv[1], 'w', encoding='utf-8') as o:
    o.write('jp\ttc\tkind\n')
    for jp in sorted(rows):
        o.write(f'{jp}\t{rows[jp][0]}\t{rows[jp][1]}\n')
print(sys.argv[1], len(rows))
