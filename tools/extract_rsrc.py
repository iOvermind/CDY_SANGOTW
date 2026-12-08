"""List the translatable MENU, DIALOG and STRINGTABLE text of the decrypted San6WPK.exe image, or of a
PE file such as San6WPK_Launcher.exe (its resources are not encrypted).
Writes one JSON row per string that holds non-ASCII text ({"id", "text"}), prints counts and the
resource-related imports. ASCII-only strings (OK, 999, placeholder captions) are left as they are.
Usage: python3 -I tools/extract_rsrc.py work/dump/san6_dump.bin work/jp/rsrc.jsonl
       python3 -I tools/extract_rsrc.py original/San6WPK/San6WPK_Launcher.exe work/jp/launcher_rsrc.jsonl"""
import collections, json, os, sys
sys.path.insert(0, os.path.dirname(__file__))
import rsrc

LOADERS = ('FindResource', 'LoadResource', 'SizeofResource', 'LockResource', 'LoadMenu', 'LoadString',
           'Dialog', 'SetDlgItemText', 'MessageBox', 'GetMenuString', 'ModifyMenu', 'InsertMenu', 'AppendMenu',
           'SetWindowText', 'LoadAccelerators')


def translatable(s):
    return any(ord(c) > 0x7f for c in s)


def rows(pe):
    for _, _, _, tokens in rsrc.parsed(pe):
        for t in rsrc.texts(tokens):
            if translatable(t.text):
                yield {'id': t.key, 'text': t.text}


def main(image, out):
    pe = rsrc.open_image(image)
    found = list(rows(pe))
    with open(out, 'w', encoding='utf-8') as f:
        for r in found:
            f.write(json.dumps(r, ensure_ascii=False) + '\n')
    counts = collections.Counter(r['id'].split('-')[0] for r in found)
    res = collections.Counter(rsrc.KINDS[t] for t, *_ in rsrc.parsed(pe))
    for kind in ('menu', 'dialog', 'string'):
        print(f'{kind}: {res[kind]} resources, {counts[kind]} strings')
    print(f'total: {len(found)} strings -> {out}')
    for dll, names in pe.imports().items():
        hits = [n for n in names if any(k in n for k in LOADERS)]
        if hits:
            print(f'{dll}: {" ".join(hits)}')


if __name__ == '__main__':
    main(*sys.argv[1:])
