"""Check a built winmm.dll: every translatable string of the exe is in the DLL's resources with the text
of rsrc_tc.tsv, every other byte of each template matches the exe, and the exe imports every function
the DLL hooks (names read from g_hooks in san6cht.c).
Usage: python3 -I tools/check_rsrc.py <san6_dump.bin> <winmm.dll> <san6cht.c>
       python3 -I tools/check_rsrc.py <launcher.exe> <proxy dll> <source> <tsv>"""
import os, re, sys
sys.path.insert(0, os.path.dirname(__file__))
import rsrc
from build_rsrc import TSV, load_tsv
from extract_rsrc import translatable


def main(image, dll, source, tsv=TSV):
    exe = rsrc.open_image(image)
    ours = {(t, n): tokens for t, n, _, tokens in rsrc.parsed(rsrc.PE(open(dll, 'rb').read(), mapped=False))}
    table, errors, checked = load_tsv(tsv), [], 0
    for rtype, name, _, tokens in rsrc.parsed(exe):
        mine = ours.get((rtype, name))
        if mine is None:
            errors.append(f'{rsrc.KINDS[rtype]} {name}: missing from the DLL')
            continue
        want = {t.key: table[t.key][1] for t in rsrc.texts(tokens) if translatable(t.text)}
        got = {t.key: t.text for t in rsrc.texts(mine)}
        for key, tc in want.items():
            checked += 1
            if got.get(key) != tc:
                errors.append(f'{key}: DLL has {got.get(key)!r}, tsv {tc!r}')
        faces = {t.key: t.text for t in mine if isinstance(t, rsrc.Text) and t.key.startswith('font-')}
        if faces != rsrc.fonts(tokens):
            errors.append(f'{rsrc.KINDS[rtype]} {name}: dialog font {faces} not the replacement')
        if rsrc.build(tokens, {**want, **rsrc.fonts(tokens)}) != rsrc.build(mine, {}):
            errors.append(f'{rsrc.KINDS[rtype]} {name}: template bytes differ beyond the strings')
    imports = {f'{d.lower()}:{n}' for d, names in exe.imports().items() for n in names}
    hooks = re.findall(r'\{"(\w+\.dll)", "(\w+)", hk_\2\}', open(source, encoding='utf-8').read())
    for d, n in hooks:
        if f'{d}:{n}' not in imports:
            errors.append(f'hook {d}!{n}: the exe does not import it')
    print(f'{len(ours)} resources in the DLL, {checked} strings checked; hooks: '
          + ' '.join(n for _, n in hooks))
    if errors:
        sys.exit('\n'.join(errors[:60]) + f'\n{len(errors)} problems')
    print('ok')


if __name__ == '__main__':
    main(*sys.argv[1:])
