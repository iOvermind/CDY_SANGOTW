"""The resource-string review page: id | jp | official | ours before | decision | tc | note, from
work/review/rsrc_review.tsv. Rows where tc is not the official text are tinted.
Usage: python3 -I tools/rsrc_review_html.py <out.html>"""
import collections, html, os, sys
sys.path.insert(0, os.path.dirname(__file__))
from rsrc_official import REVIEW

LABEL = {'official': '照官方', 'edited': '官方修訂', 'ours': '沿用本版'}


def main(out):
    lines = open(REVIEW, encoding='utf-8').read().splitlines()
    head = lines[0].split('\t')
    rows = [dict(zip(head, l.split('\t'))) for l in lines[1:] if l]
    counts = collections.Counter(LABEL[r['decision']] for r in rows)
    body = []
    for r in rows:
        cells = [r['id'], r['jp'], r['official'], r['ours_before'], LABEL[r['decision']], r['tc'], r['note']]
        body.append(f'<tr class="{r["decision"]}">' + ''.join(f'<td>{html.escape(c)}</td>' for c in cells) + '</tr>')
    summary = '、'.join(f'{k} {v}' for k, v in counts.items())
    with open(out, 'w', encoding='utf-8') as f:
        f.write(f'''<!DOCTYPE html><html lang="zh-Hant"><meta charset="utf-8"><title>選單與對話框審閱</title>
<style>body{{font-family:"PMingLiU","Noto Serif TC",serif;margin:1em}}table{{border-collapse:collapse;font-size:14px}}
td,th{{border:1px solid #ccc;padding:2px 6px;vertical-align:top;white-space:pre-wrap}}th{{background:#eee;position:sticky;top:0}}
tr.edited td:nth-child(6){{background:#fff3c4}}tr.ours td:nth-child(6){{background:#ffd9d0}}</style>
<h1>San6WPK.exe 選單、對話框與字串表審閱</h1>
<p>{len(rows)} 筆：{summary}。官方＝1999 年更新版 exe（San6_2000.exe）的同一資源。黃底＝官方修訂，紅底＝沿用本版（原因見備註）。\\n＝換行。</p>
<table><tr><th>id</th><th>日文</th><th>官方</th><th>本版（先前）</th><th>決定</th><th>本版</th><th>備註</th></tr>
{"".join(body)}</table></html>''')
    print(f'{len(rows)} rows: {summary}', file=sys.stderr)


if __name__ == '__main__':
    main(*sys.argv[1:])
