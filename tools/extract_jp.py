"""Read the Japanese of every table in tools/data that git keeps as tokens (tools/jptable.py) out of the
player's own game files, and write work/jp/strings.tsv (token, text).

  .venv/bin/python -I tools/extract_jp.py <original dir> <out dir> [<dump dir>]

<original dir> holds the Steam game folders (San1 ... San6WPK), <dump dir> (default work/dump) the decrypted
exe images san3_dump.bin ... san6_dump.bin. Each table row names where its Japanese is (an rva, a resource
id, an offset on a PC-98 disk); the text read there must hash to the row's token, so a different game
version fails here and not in the build. Exits 1, after writing what it found, when a token is not found."""
import os, sys
sys.path.insert(0, os.path.dirname(__file__))
import jptable


def c_string(data, at):
    return data[at:data.index(b'\0', at)]


def exe_strings(dump, escapes):
    """{rva: text} reader of the NUL-terminated strings of an exe image, written with escapes."""
    image = open(dump, 'rb').read()

    def text(rva):
        s = c_string(image, int(rva, 16)).decode('cp932')
        for ch, esc in escapes:
            s = s.replace(ch, esc)
        return s
    return text


def resources(pe_path):
    import rsrc
    pe = rsrc.open_image(pe_path)
    found = {t.key: t.text.replace('\n', '\\n') for _, _, _, tokens in rsrc.parsed(pe) for t in rsrc.texts(tokens)}
    return found.get


def pc98_disk(original, game):
    import pc98_fd, pc98_text as T
    exe = os.path.join(original, f'San{game[-1]}', f'San{game[-1]}.exe')
    return T.Disk(pc98_fd.disks(exe)[0], T.GAMES[game]['geometry'])


def pc98_strings(original, game):
    import pc98_text as T
    found = {f'{at:#06x}': T.escape(t) for at, t in T.strings(game, pc98_disk(original, game).read(T.GAMES[game]['main']))}
    return found.get


def san2_open(original):
    import pc98_text as T
    exe = pc98_disk(original, 'san2').read('OPEN.EXE')
    return lambda offset: T.escape(c_string(exe, int(offset, 16)).decode('cp932'))


def san1_kanjif(original):
    import pc98_names as N
    main, own = pc98_disk(original, 'san1').read('SANMAIN.EXE'), N.own_glyphs('san1', None)
    return lambda offset: N.decode('san1', N.name_end('san1', main[int(offset, 16):int(offset, 16) + 400]), own)


def names(original, dumps):
    """{token: name} of every name field the name tables translate, read the way their builds read them."""
    import build_names, codetable, extract_names, pc98_fd, pc98_names as N, pc98_text as T, san3_build, san4_names, san5_names
    found, g6 = set(), codetable.gaiji()
    san6 = os.path.join(original, 'San6WPK')
    for name in sorted(os.listdir(san6)):
        tables = build_names.layout(name)
        if tables:
            data = open(os.path.join(san6, name), 'rb').read()
            found.update(codetable.decode(raw, g6) for _, _, _, raw in build_names.fields(data, tables) if raw)
            if name.upper().startswith('SNDATA'):
                found.update(n for o in extract_names.officers(os.path.join(san6, name), extract_names.jp) for n in o)
    san4_names.GAME, san5_names.GAME = os.path.join(original, 'San4WPK'), os.path.join(original, 'San5WPK')
    records = [san4_names.records(open(os.path.join(dumps, 'san4_dump.bin'), 'rb').read()), san5_names.records()]
    found.update(jp for r in records for items in r.values() for _, _, _, jp, _ in items)
    image = open(os.path.join(dumps, 'san3_dump.bin'), 'rb').read()
    for first, n, rec, at, size, _, _ in san3_build.TABLES.values():
        found.update(san3_build.decode(san3_build.field(image, b + at, size)[0], g6)
                     for b in range(first, first + n * rec, rec) if image[b + at])
    for game in ('san1', 'san2'):
        a, b = pc98_fd.disks(os.path.join(original, f'San{game[-1]}', f'San{game[-1]}.exe'))[:2]
        disks = {'A': T.Disk(a, T.GAMES[game]['geometry']), 'B': T.Disk(b, T.GAMES[game]['geometry'])}
        own = N.own_glyphs(game, disks)
        found.update(N.decode(game, raw, own) for _, _, _, raw, _ in N.fields(game, disks))
    return {jptable.token(n): n for n in found if n}


def sources(original, dumps):
    """{table: (key column, reader)}; a reader is made only when its table is read."""
    dump = lambda game: os.path.join(dumps, f'{game}_dump.bin')
    esc = [('\n', '\\n'), ('\t', '\\t'), ('\x1b', '\\x1b')]
    launcher = lambda n: os.path.join(original, f'San{n}' + ('WPK' if n >= 4 else ''),
                                      f'San{n}' + ('WPK' if n >= 4 else '') + '_Launcher.exe')
    out = {
        'exe_tc.tsv': ('rva', lambda: exe_strings(dump('san6'), esc)),
        'san3_exe_tc.tsv': ('rva', lambda: exe_strings(dump('san3'), esc[:2])),   # San3 keeps ESC as it is
        'san4_exe_tc.tsv': ('rva', lambda: exe_strings(dump('san4'), esc)),
        'san5_exe_tc.tsv': ('rva', lambda: exe_strings(dump('san5'), esc)),
        'rsrc_tc.tsv': ('id', lambda: resources(dump('san6'))),
        'san3_rsrc_tc.tsv': ('id', lambda: resources(dump('san3'))),
        'san4_rsrc_tc.tsv': ('id', lambda: resources(dump('san4'))),
        'san5_rsrc_tc.tsv': ('id', lambda: resources(dump('san5'))),
        'launcher_tc.tsv': ('id', lambda: resources(launcher(6))),
        'san1_tc.tsv': ('offset', lambda: pc98_strings(original, 'san1')),
        'san2_tc.tsv': ('offset', lambda: pc98_strings(original, 'san2')),
        'san2_open_tc.tsv': ('offset', lambda: san2_open(original)),
        'san1_kanjif.tsv': ('offset', lambda: san1_kanjif(original)),
    }
    pool = []
    def name(jp):   # a name table's key is its Japanese: the token itself, looked up among the names
        if not pool:
            pool.append(names(original, dumps))
        return pool[0].get(jp)
    for table in ('names_tc.tsv', 'names_officers.tsv', 'san1_names.tsv', 'san2_names.tsv', 'san3_names.tsv',
                  'san4_names.tsv', 'san4_names_manual.tsv', 'san5_names.tsv'):
        out[table] = (None, lambda: name)
    for n in range(1, 6):
        out[f'launcher_san{n}_tc.tsv'] = ('id', lambda n=n: resources(launcher(n)))
    return out


def main(original, out_dir, dumps=os.path.join(jptable.ROOT, 'work', 'dump')):
    known, missing = {}, []
    srcs = sources(original, dumps)
    assert set(srcs) == set(jptable.TABLES), set(srcs) ^ set(jptable.TABLES)
    for name in jptable.TABLES:
        key, make = srcs[name]
        lines = open(os.path.join(jptable.DATA, name), encoding='utf-8').read().splitlines()
        head = lines[0].split('\t')
        cols = jptable.jp_columns(lines[0])
        read, found = make(), 0
        for line in lines[1:]:
            cells = line.split('\t')
            for i in cols:
                if not cells[i]:
                    continue
                k = i if key is None else head.index(key)
                try:
                    text = read(cells[k])
                except (ValueError, UnicodeDecodeError, IndexError):
                    text = None
                if text is not None and jptable.token(text) == cells[i]:
                    known[cells[i]] = text
                    found += 1
                else:
                    missing.append(f'{name} {cells[k]}: {"not found" if text is None else repr(text)} does not match {cells[i]}')
        print(f'{name}: {found}', file=sys.stderr)
    jptable.save(known, os.path.join(out_dir, 'strings.tsv'))
    print(f'{len(known)} strings -> {os.path.join(out_dir, "strings.tsv")}', file=sys.stderr)
    if missing:
        sys.exit('\n'.join(missing[:20]) + f'\n{len(missing)} cells not found')


if __name__ == '__main__':
    main(*sys.argv[1:])
