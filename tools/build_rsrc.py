"""Rebuild San6WPK.exe's MENU, DIALOG and STRINGTABLE resources with the text of tools/data/rsrc_tc.tsv
and write a .rc that links them into winmm.dll. Each template keeps the exe's bytes (geometry, styles,
fonts, control ids); only its strings change, and the control rects of tools/data/dialog_geometry.tsv
(dialog_fit.py). Fails if a translatable string has no translation or a
translation breaks a rule below.
Usage: python3 -I tools/build_rsrc.py <san6_dump.bin> <out dir>   (writes <out dir>/san6cht.rc and *.bin)
       python3 -I tools/build_rsrc.py <launcher.exe> <out dir> <tsv> <rc name>"""
import os, re, sys
sys.path.insert(0, os.path.dirname(__file__))
import rsrc, tc_rules
from extract_rsrc import translatable

TSV = os.path.join(os.path.dirname(__file__), 'data', 'rsrc_tc.tsv')
GEOMETRY = os.path.join(os.path.dirname(__file__), 'data', 'dialog_geometry.tsv')
OFFICIAL_LAYOUT = os.path.join(os.path.dirname(__file__), 'data', 'dialog_official_layout.tsv')
GEOMETRY_HEADER = 'dialog\tindex\tid\tx\ty\tcx\tcy\treason'
LANG = 'LANGUAGE 0x04, 0x01'  # zh-TW; the only language in the DLL, so FindResource always picks it
KANA = re.compile('[぀-ヿｦ-ﾟ]')
# Buttons that drop the exe's trailing "...": the official translation's label, which fits the official layout.
NO_ELLIPSIS = {'dialog-221-0', 'dialog-230-0'}


MINGLIU = {277, 299}  # San6 dialogs in 細明體 (see the fonts below)

def load_tsv(path=TSV):
    """{id: (jp, tc)}; cells write a newline as \\n. Lines end in \\n only: San5's menus hold 1E and 1F."""
    out = {}
    lines = open(path, encoding='utf-8').read().rstrip('\n').split('\n')
    assert lines[0] == 'id\tjp\ttc', lines[0]
    for n, line in enumerate(lines[1:], 2):
        key, jp, tc = line.split('\t')
        assert key not in out, f'line {n}: duplicate {key}'
        out[key] = (jp.replace('\\n', '\n'), tc.replace('\\n', '\n'))
    return out


def load_geometry(path=GEOMETRY):
    """{dialog name: {control index: (id, (x, y, cx, cy))}}; index '-' (key None, id None) is the dialog's rect."""
    out = {}
    lines = open(path, encoding='utf-8').read().splitlines()
    assert lines[0] == GEOMETRY_HEADER, lines[0]
    for n, line in enumerate(lines[1:], 2):
        d, i, cid, x, y, cx, cy, _ = line.split('\t')
        key, i = int(d) if d.isdigit() else d, None if i == '-' else int(i)
        assert i not in out.get(key, {}), f'line {n}: duplicate'
        out.setdefault(key, {})[i] = (None if cid == '-' else int(cid), tuple(map(int, (x, y, cx, cy))))
    return out


def geometry_row(name, i, cid, rect, why):
    return '\t'.join(map(str, (name, '-' if i is None else i, '-' if cid is None else cid, *rect, why)))


def problems(jp, tc, key=None):
    """Why tc, the text of key, cannot replace jp, or []."""
    out = []
    if KANA.search(tc):
        out.append('kana left')
    for tag in re.findall(r'\(&\w\)|&\w', jp):
        if tag not in tc:
            out.append('lost accelerator ' + tag)
    if jp.endswith('...') != tc.endswith('...') and key not in NO_ELLIPSIS:
        out.append('trailing ... differs')
    if '\t' in jp and jp.split('\t')[1:] != tc.split('\t')[1:]:
        out.append('accelerator key text after tab differs')
    for fmt in re.findall(r'%\w', jp):
        if tc.count(fmt) != jp.count(fmt):
            out.append('format ' + fmt)
    if jp.count('\n') < tc.count('\n'):
        out.append('more lines than jp')
    return out + tc_rules.problems(tc)


def not_big5(tc):
    """Characters an ANSI edit or combo box loses on a Big5 system (docs/adr/0002). Only a warning:
    windows that store Unicode keep them."""
    return [ch for ch in tc if ch >= '\x80' and ch.encode('cp950', 'replace') == b'?']


# Controls the Chinese edition hides: {dialog: {index: id}}. The ﾙﾋﾞ (a reading in half-width katakana)
# means nothing for Chinese names; the game accepts it empty (RVA 0x195E3C skips the check). 262 武將資訊,
# 305 武將列傳 and 269 英傑回憶錄 show it (from RVA 0x595C) above the name.
HIDDEN = {203: {7: 4294967295, 8: 1100}, 262: {56: 20209}, 305: {2: 1436}, 269: {3: 1221}}


def placed(template, moves):
    """(template with the rects of moves {index: (id, rect)}, [problems]); the build stops on a problem."""
    controls = rsrc.dialog_layout(template).controls
    ok = {i: r for i, (cid, r) in moves.items()
          if i is None and cid is None or i is not None and i < len(controls) and controls[i].id == cid}
    return rsrc.place(template, ok), [f'control {i}: not in the dialog, or its id is not {cid}'
                                      for i, (cid, _) in moves.items() if i not in ok]


def main(image, outdir, tsv=TSV, rc_name='san6cht.rc'):
    pe = rsrc.open_image(image)
    table = load_tsv(tsv)
    os.makedirs(outdir, exist_ok=True)
    geometry = load_geometry() if tsv == TSV else {}
    rc, errors, used = [LANG], [], set()
    for rtype, name, _, tokens in rsrc.parsed(pe):
        replace = {}
        for t in rsrc.texts(tokens):
            if not translatable(t.text):
                continue
            if t.key not in table:
                errors.append(f'{t.key}: no translation for {t.text!r}')
                continue
            jp, tc = table[t.key]
            if jp != t.text:
                errors.append(f'{t.key}: tsv jp {jp!r} != exe {t.text!r}')
            errors += [f'{t.key}: {p}: {tc!r}' for p in problems(jp, tc, t.key)]
            if not_big5(tc):
                print(f'warning {t.key}: not Big5: {"".join(not_big5(tc))}', file=sys.stderr)
            replace[t.key] = tc
            used.add(t.key)
        fonts = rsrc.fonts(tokens)
        if tsv == TSV and rtype == rsrc.RT_DIALOG and name in MINGLIU:
            # San6's info panel: 細明體, whose figures keep a gap at each side; 新細明體's 0 fills its width and the
            # last of right-aligned figures lost its right edge at a 150% screen. Not every dialog: 細明體's
            # half-width letters and spaces are wider, and the scenario buttons' lines no longer fitted.
            fonts = {k: 'MingLiU' if v == 'PMingLiU' else v for k, v in fonts.items()}
        replace.update(fonts)
        built = rsrc.build(tokens, replace)
        if rtype == rsrc.RT_DIALOG and name in geometry:
            built, wrong = placed(built, geometry.pop(name))
            errors += [f'dialog {name}: {w}' for w in wrong]
        if rtype == rsrc.RT_DIALOG and name in HIDDEN and tsv == TSV:
            controls = rsrc.dialog_layout(built).controls
            errors += [f'dialog {name}: hidden control {i} is not id {cid}' for i, cid in HIDDEN[name].items()
                       if i >= len(controls) or controls[i].id != cid]
            built = rsrc.hide(built, HIDDEN[name])
        fname = f'{rsrc.KINDS[rtype]}_{name}.bin'
        with open(os.path.join(outdir, fname), 'wb') as f:
            f.write(built)
        rc.append(f'{name} {rtype} "{fname}"')
    errors += [f'{k}: not in the exe' for k in table.keys() - used]
    errors += [f'dialog_geometry.tsv: dialog {k} not in the exe' for k in geometry]
    if errors:
        sys.exit('\n'.join(errors[:60]) + f'\n{len(errors)} problems')
    with open(os.path.join(outdir, rc_name), 'w') as f:
        f.write('\n'.join(rc) + '\n')
    print(f'{len(rc) - 1} resources, {len(used)} strings translated', file=sys.stderr)


if __name__ == '__main__':
    main(*sys.argv[1:])
