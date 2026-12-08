"""Pick the trial-translation sample: JP text only, ids present on both sides.
Usage: python3 -I tools/pick_trial.py <jp.jsonl> <sealed.jsonl> <out.jsonl>"""
import json, sys
jp = [json.loads(l) for l in open(sys.argv[1], encoding='utf-8')]
both = {json.loads(l)['id'] for l in open(sys.argv[2], encoding='utf-8')}  # ids only, text unused
ok = [x for x in jp if x['id'] in both and '〔' not in x['text'] and len(x['text']) >= 4]

def take(prefixes, n, kind, minlen=0, maxlen=999, step=1):
    pool = [x for x in ok if x['id'][:3] in prefixes and minlen <= len(x['text']) <= maxlen]
    return [dict(x, kind=kind) for x in pool[::step][:n]]

sample = (take({'p26'}, 60, 'dialogue')
          + take({'p11'}, 25, 'short', maxlen=40, step=3) + take({'p08'}, 25, 'short', minlen=6, maxlen=40, step=7)
          + take({'p01', 'p02', 'p03'}, 40, 'description', minlen=60, step=9))
with open(sys.argv[3], 'w', encoding='utf-8') as o:
    for x in sample:
        o.write(json.dumps(x, ensure_ascii=False) + '\n')
print(len(sample), {k: sum(1 for x in sample if x['kind'] == k) for k in ('dialogue', 'short', 'description')})
