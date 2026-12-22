"""The exe-string review page: jp | official Taiwan rendering | ours | how it is applied | note.

Reads work/review/exe_review.tsv and works out, for each row, whether the translation is written in
place, relocated (references rewritten), or kept Japanese.
Usage: python3 -I tools/exe_review_html.py <san6_dump.bin> <out.html>"""
import html, os, sys
sys.path.insert(0, os.path.dirname(__file__))
import codetable, exe_tc, exe_merge


def main(dump, out):
    image = open(dump, 'rb').read()
    enc = codetable.encoder(codetable.table())
    applied = {rva: tc for rva, _, tc in exe_tc.load()}
    refs = exe_tc.load_refs()
    body, counts = [], {}
    for r in exe_merge.rows(exe_merge.REVIEW):
        rva = int(r['rva'], 16)
        if rva not in applied:
            how = '保留日文' if r['decision'] == 'keep' else '字同日文' if r['tc'] == r['jp'] else '未套用'
        else:
            size = exe_tc.slot(image, rva, r['jp'].replace('\\n', '\n').encode('cp932'))
            how = '原位' if len(enc(applied[rva])) <= size else f'搬移（{len(refs.get(rva, []))} 處參照）'
        counts[how.split('（')[0]] = counts.get(how.split('（')[0], 0) + 1
        cells = [r['rva'], r['jp'], f"{r['official']}" + (f"<sub>{r['source']}</sub>" if r['official'] else ''),
                 r['tc'] if r['decision'] == 'tc' else '', how, r['note']]
        cls = ' class="diff"' if r['decision'] == 'tc' and r['official'] and r['tc'] != r['official'] else ''
        body.append(f'<tr{cls}>' + ''.join(f'<td>{c if "<sub>" in c else html.escape(c)}</td>' for c in cells) + '</tr>')
    summary = '、'.join(f'{k} {v}' for k, v in counts.items())
    with open(out, 'w', encoding='utf-8') as f:
        f.write(f'''<!DOCTYPE html><html lang="zh-Hant"><meta charset="utf-8"><title>exe 字串審閱</title>
<style>body{{font-family:"PMingLiU","Noto Serif TC",serif;margin:1em}}table{{border-collapse:collapse;font-size:14px}}
td,th{{border:1px solid #ccc;padding:2px 6px;vertical-align:top;white-space:pre-wrap}}th{{background:#eee;position:sticky;top:0}}
tr.diff td:nth-child(4){{background:#fff3c4}}sub{{color:#888}}</style>
<h1>San6WPK.exe 字串審閱</h1><p>{len(body)} 筆：{summary}。黃底＝和官方譯文不同（原因見備註）。官方欄的小字：2000＝1999 年更新版 exe，cd＝1998 年光碟版 exe。\\n＝換行。</p>
<table><tr><th>RVA</th><th>日文</th><th>官方</th><th>本版</th><th>套用</th><th>備註</th></tr>
{"".join(body)}</table></html>''')
    print(f'{len(body)} rows: {summary}', file=sys.stderr)


if __name__ == '__main__':
    main(*sys.argv[1:])
