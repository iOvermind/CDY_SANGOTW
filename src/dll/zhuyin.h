/* 注音選字 (docs/adr/0003): San4's name picker with 注音 in place of its kana.
 *
 * San4 names a new officer with its own picker (0x4A737F): a grid of 10 x 6 cells under the buttons ← →
 * 退格 下頁 取消 確定 and the pages 漢字 平假 片假 英數 符號 第二. Its first page shows the hiragana as an
 * index: a kana picked lists the kanji read with it (JIS level 1 is in reading order, so each kana is a
 * range of codes), 60 to a page, and a kanji picked goes into the name. Here the index shows the 37 注音
 * symbols, and a symbol picked lists the characters whose reading starts with it, from <tag>zy.txt
 * (tools/zhuyin.py) in ㄅㄆㄇㄈ order. Typed on the keyboard (the standard 注音 layout), every symbol and
 * tone narrows the list further. The 平假, 片假 and 第二 pages are left out.
 *
 * The reading the game asks for next (ルビ, 0x4A212F) is not asked: the field gets the name's stroke counts,
 * two digits a character, so that lists sorted by reading go by strokes. */

#define ZY_RVA_NAME_CALL 0xA21E4   /* call 0x4A737F: the name editor */
#define ZY_RVA_NAME 0xA737F
#define ZY_RVA_INDEX_CALL 0xA676E  /* call 0x4A64B7: one cell of the kana index */
#define ZY_RVA_INDEX 0xA64B7
#define ZY_RVA_LIST_CALL 0xA63F4   /* call 0x4A616B: the cells of a listing */
#define ZY_RVA_LIST 0xA616B
#define ZY_RVA_CELL 0xA6122        /* draws one cell: (x, y, code, colour) */
#define ZY_RVA_SHOW 0xA6BCA        /* shows the index (0, 0) or a listing (1, what) */
#define ZY_RVA_PICK_CALL 0xA70B8   /* call 0x4A6BCA: an index cell picked, its kana listed */
#define ZY_RVA_INPUT_CALL 0xA743D  /* call 0x41373F: the name editor waits for the picker */
#define ZY_RVA_INPUT 0x1373F
#define ZY_RVA_READING 0xA212F     /* asks the reading of an officer record */
#define ZY_RVA_CASES 0xA7128       /* the picker's buttons 0x100-0x10B */
#define ZY_RVA_NO_CASE 0xA7122
#define ZY_RVA_INDEX_LIMIT 0xA7060 /* cmp eax, 0x2C: index cells from 0x2C on are not picked in a name */
#define ZY_READING_FLAG 0x57F3C4   /* 1 while the reading is asked */
#define ZY_PAGE 0x57F3B8           /* byte: pages turned in the listing */
#define ZY_WHAT 0x57F3C0           /* byte: the listing shown */
#define ZY_LISTING 0x57F3DD        /* byte: a listing is shown, not the index */
#define ZY_READING_COPY 0x4ECC09
#define ZY_READING_SHOWN 0x4F9764  /* where 0x403E09 copies a reading to */
#define ZY_RVA_OFFICER 0x3CCF      /* (id) the officer record, its name first */
#define ZY_RVA_GET_READING 0x3E09  /* (id) the officer's reading, for screens */
#define ZY_RVA_GET_CITY_READING 0xC833C /* (city) the city's reading, for screens */
#define ZY_CITY_READING_SHOWN 0x57F970  /* where 0x4C833C copies it to */
#define ZY_RVA_BY_READING 0x73988  /* (a, b) the lists' order by reading */
#define ZY_CELLS 60
#define ZY_INDEX_KANA 0x2C         /* index cells that list; 0x2C on are the other pages */

static const wchar_t g_zy_order[] = L"ㄅㄆㄇㄈㄉㄊㄋㄌㄍㄎㄏㄐㄑㄒㄓㄔㄕㄖㄗㄘㄙㄧㄨㄩㄚㄛㄜㄝㄞㄟㄠㄡㄢㄣㄤㄥㄦ";
#define ZY_SYMBOLS 37

typedef struct { wchar_t reading[7]; unsigned short code; } ZyLine;
static ZyLine *g_zy;
static int g_zy_n;
static unsigned char *g_zy_strokes; /* by UTF-16 unit */
static unsigned short g_zy_symbol[ZY_SYMBOLS];
static wchar_t g_zy_typed[8]; /* the reading typed: symbols, then a tone digit */
static int g_zy_len;
static void *g_zy_picker;     /* the picker object while a name is picked */
static int g_zy_naming;

static unsigned short zy_code(wchar_t w) {
    unsigned char b[4];
    int n = codec_encode((const u16 *)&w, 1, b, sizeof b, NULL);
    return n == 2 ? (unsigned short)(b[0] << 8 | b[1]) : 0;
}

static void zy_load(void) {
    char path[MAX_PATH];
    snprintf(path, sizeof path, "%s\\san4zy.txt", g_dir);
    FILE *f = fopen(path, "rb");
    if (!f) { slog("注音選字: no %s", path); return; }
    g_zy = HeapAlloc(GetProcessHeap(), HEAP_ZERO_MEMORY, 16384 * sizeof *g_zy);
    g_zy_strokes = HeapAlloc(GetProcessHeap(), HEAP_ZERO_MEMORY, 65536);
    char line[128];
    int missing = 0;
    while (g_zy_n < 16384 && fgets(line, sizeof line, f)) {
        wchar_t w[64];
        int n = MultiByteToWideChar(CP_UTF8, 0, line, -1, w, 64);
        wchar_t *tab = n > 0 ? wcschr(w, L'\t') : NULL;
        if (!tab || tab - w > 6 || !tab[1] || tab[2] != L'\t') continue;
        ZyLine *z = &g_zy[g_zy_n];
        memcpy(z->reading, w, (tab - w) * sizeof *w);
        z->code = zy_code(tab[1]);
        g_zy_strokes[tab[1]] = (unsigned char)_wtoi(tab + 3);
        if (z->code) g_zy_n++;
        else missing++;
    }
    fclose(f);
    for (int i = 0; i < ZY_SYMBOLS; i++) g_zy_symbol[i] = zy_code(g_zy_order[i]);
    slog("注音選字: %d lines, %d without a code; ㄅ is %04X", g_zy_n, missing, g_zy_symbol[0]);
}

#define ZY_THIS __attribute__((thiscall))
typedef void(ZY_THIS *ZyCell)(void *, int, int, unsigned, unsigned);
typedef void(ZY_THIS *ZyShow)(void *, unsigned, unsigned);
typedef unsigned(ZY_THIS *ZyIndex)(void *, int, int, unsigned, unsigned, unsigned);
typedef int(ZY_THIS *ZyList)(void *, int, int, unsigned, unsigned *, unsigned *);
static unsigned char *zy_at(DWORD rva) { return (unsigned char *)g_exe + rva; }
static unsigned char *zy_byte(DWORD va) { return (unsigned char *)g_exe + (va - 0x400000); }
static int zy_reading_asked(void) { return *(int *)zy_byte(ZY_READING_FLAG) != 0; }

#define ZY_TONES 5
static const wchar_t g_zy_tone_marks[] = L"　ˊˇˋ˙"; /* the first tone is a blank cell */
static int zy_toned(void) { return g_zy_len && g_zy_typed[g_zy_len - 1] >= L'1' && g_zy_typed[g_zy_len - 1] <= L'5'; }
static int g_zy_start; /* the first candidate of the page shown */

typedef void(ZY_THIS *ZyColour)(void *, unsigned, unsigned);
typedef void(ZY_THIS *ZyMode)(void *, unsigned);
typedef void(ZY_THIS *ZyFill)(void *, int, int, int, int, unsigned, unsigned, unsigned);
typedef void(__cdecl *ZyPrint)(void *, int, int, const char *, const char *);
typedef void(ZY_THIS *ZyLock)(void *, unsigned);
typedef void(ZY_THIS *ZyUnlock)(void *);

/* What has been typed, right of the name (the name's box ends at 176; the cells at 252). */
static void zy_label(void) {
    void *obj = g_zy_picker;
    if (!obj) return;
    void *box = (char *)obj + 0x62, *screen = zy_byte(0x57FA58);
    unsigned fg = *(unsigned *)zy_byte(0x4E9BC0), bg = *(unsigned *)zy_byte(0x4E9BC4);
    wchar_t w[8];
    int n = 0;
    for (int i = 0; i < g_zy_len; i++) {
        wchar_t c = g_zy_typed[i];
        if (c >= L'2' && c <= L'5') w[n++] = g_zy_tone_marks[c - L'1'];
        else if (c != L'1') w[n++] = c;
    }
    static char text[20]; /* the game's print writes into its format string: not a constant */
    int k = codec_encode((const u16 *)w, n, (unsigned char *)text, sizeof text - 1, NULL);
    text[k > 0 ? k : 0] = 0;
    ((ZyLock)zy_at(0x8C107))(screen, 1);
    ((ZyColour)zy_at(0x243E6))(box, 0xF, fg);
    ((ZyMode)zy_at(0x2442B))(box, 0);
    ((ZyFill)zy_at(0x249C7))(box, 184, 8, 68, 16, bg, fg, 0);
    ((ZyMode)zy_at(0x2442B))(box, 4);
    if (text[0]) ((ZyPrint)zy_at(0x24380))(box, 184, 8, text, NULL);
    ((ZyUnlock)zy_at(0x8C0F7))(screen);
}

/* The index laid out as the standard 注音 keyboard, a column a key column: tones as digits, the first tone the
 * cells of the last row (the space bar, 空 in its middle), blanks as spaces. */
static const wchar_t g_zy_grid[] =
    L"ㄅㄉ34ㄓ25ㄚㄞㄢ"
    L"ㄆㄊㄍㄐㄔㄗㄧㄛㄟㄣ"
    L"ㄇㄋㄎㄑㄕㄘㄨㄜㄠㄤ"
    L"ㄈㄌㄏㄒㄖㄙㄩㄝㄡㄥ"
    L"111111111ㄦ";

static wchar_t zy_cell(unsigned i) { return i < sizeof g_zy_grid / sizeof *g_zy_grid - 1 ? g_zy_grid[i] : L' '; }

/* One cell of the index. */
static unsigned ZY_THIS zy_index(void *obj, int x, int y, unsigned i, unsigned colour, unsigned other) {
    if (zy_reading_asked() || !g_zy_n) return ((ZyIndex)zy_at(ZY_RVA_INDEX))(obj, x, y, i, colour, other);
    i &= 0xFF;
    g_zy_picker = obj;
    wchar_t c = zy_cell(i);
    unsigned code = c == L' ' ? 0x2020 : zy_code(i == 44 ? L'空' : c >= L'1' && c <= L'5' ? g_zy_tone_marks[c - L'1'] : c);
    if (!code) code = 0x2020;
    ((ZyCell)zy_at(ZY_RVA_CELL))(obj, x + (int)(i % 10) * 24, y + (int)(i / 10) * 24, code, 0x40F);
    if (i == 0 && zy_toned()) g_zy_len = 0; /* back from the candidates: a new reading */
    if (i == 59) zy_label();
    return code;
}

/* The candidates of the reading typed, each once, from the page reached. */
static int ZY_THIS zy_list(void *obj, int x, int y, unsigned what, unsigned *at, unsigned *out) {
    what &= 0xFF;
    if (zy_reading_asked() || !g_zy_n || what >= ZY_INDEX_KANA) return ((ZyList)zy_at(ZY_RVA_LIST))(obj, x, y, what, at, out);
    g_zy_picker = obj;
    static unsigned char seen[65536 / 8];
    memset(seen, 0, sizeof seen);
    int start = *zy_byte(ZY_PAGE) ? (int)*at : 0, found = 0, shown = 0, more = 0;
    for (int i = 0; zy_toned() && i < g_zy_n; i++) {
        const ZyLine *z = &g_zy[i];
        if (wcsncmp(z->reading, g_zy_typed, g_zy_len) || z->reading[g_zy_len]) continue;
        if (seen[z->code >> 3] & (1 << (z->code & 7))) continue;
        seen[z->code >> 3] |= 1 << (z->code & 7);
        if (found++ < start) continue;
        if (shown == ZY_CELLS) { more = 1; break; }
        ((ZyCell)zy_at(ZY_RVA_CELL))(obj, x + shown % 10 * 24, y + shown / 10 * 24, z->code, 0x40B);
        out[shown] = z->code;
        ((unsigned *)((char *)obj + 0xD2))[shown] = z->code;
        shown++;
    }
    g_zy_start = start;
    unsigned next = more ? (unsigned)(start + shown) : 0;
    *at = next;
    *(unsigned *)((char *)obj + 0x1C2) = next;
    zy_label();
    return shown;
}

/* The listing of what was typed, from a candidate on. */
static void zy_list_from(int start) {
    void *obj = g_zy_picker;
    if (!obj) return;
    *(unsigned *)((char *)obj + 0x1C6) = (unsigned)start;
    *zy_byte(ZY_PAGE) = start ? 1 : 0;
    *zy_byte(ZY_WHAT) = 0;
    ((ZyShow)zy_at(ZY_RVA_SHOW))(obj, 1, 0);
}

/* A symbol or tone added to the reading: the candidates once it has its tone, else the reading shown. */
static void zy_add(wchar_t c) {
    int tone = c >= L'1' && c <= L'5';
    if (tone && (!g_zy_len || zy_toned())) return;
    if (!tone && (zy_toned() || g_zy_len >= 4)) g_zy_len = 0;
    g_zy_typed[g_zy_len++] = c;
    g_zy_typed[g_zy_len] = 0;
    if (tone) zy_list_from(0);
    else zy_label();
}

/* A cell of the index picked (the game would list the kana's kanji). */
static void ZY_THIS zy_index_pick(void *obj, unsigned mode, unsigned cell) {
    cell &= 0xFF;
    if (zy_reading_asked() || !g_zy_n) { ((ZyShow)zy_at(ZY_RVA_SHOW))(obj, mode, cell); return; }
    g_zy_picker = obj;
    wchar_t c = zy_cell(cell);
    if (c != L' ') zy_add(c);
}

static int zy_listing(void) { return *zy_byte(ZY_LISTING) != 0; }

static void zy_turn(int forward) {
    void *obj = g_zy_picker;
    if (!obj || !zy_listing() || !zy_toned()) return;
    if (forward) {
        unsigned next = *(unsigned *)((char *)obj + 0x1C2);
        if (next) zy_list_from((int)next);
    } else if (g_zy_start) {
        zy_list_from(g_zy_start > ZY_CELLS ? g_zy_start - ZY_CELLS : 0);
    }
}

/* The standard 注音 keyboard: the key of each symbol in 注音 order, then the tones (space the first). */
static const char g_zy_keys[] = "1qaz2wsxedcrfv5tgbyhnujm8ik,9ol.0p;/-";
static const char g_zy_tone_keys[] = " 6347";

/* A key while a name is picked: 1 if it was the picker's, taken. */
static int zy_key(UINT m, WPARAM wp) {
    if (!g_zy_naming || !g_zy_picker || zy_reading_asked()) return 0;
    if (m == WM_KEYDOWN) {
        if (!zy_listing()) return 0;
        if (wp == VK_LEFT || wp == VK_PRIOR) zy_turn(0);
        else if (wp == VK_RIGHT || wp == VK_NEXT) zy_turn(1);
        else return 0;
        return 1;
    }
    if (m != WM_CHAR) return 0;
    char c = (char)tolower((int)wp);
    const char *k = c ? strchr(g_zy_keys, c) : NULL, *t = c ? strchr(g_zy_tone_keys, c) : NULL;
    if (k) zy_add(g_zy_order[k - g_zy_keys]);
    else if (t && g_zy_len && !zy_toned()) zy_add((wchar_t)(L'1' + (t - g_zy_tone_keys)));
    else if ((wp == VK_BACK || wp == VK_ESCAPE) && g_zy_len) {
        g_zy_len = wp == VK_BACK && !zy_toned() ? g_zy_len - 1 : 0;
        if (zy_listing()) ((ZyShow)zy_at(ZY_RVA_SHOW))(g_zy_picker, 0, 0);
        else zy_label();
    } else return 0;
    return 1;
}

/* The picker's answer to the name editor: ← → turn the candidates' pages, 退格 takes back a symbol. */
typedef unsigned(__cdecl *ZyInput)(void);
static unsigned __cdecl zy_input(void) {
    for (;;) {
        unsigned r = ((ZyInput)zy_at(ZY_RVA_INPUT))();
        if (zy_reading_asked() || !g_zy_n) return r;
        if ((r == 2 || r == 3) && zy_listing() && zy_toned()) { zy_turn(r == 3); continue; }
        if (r == 1 && g_zy_len && !zy_toned()) { g_zy_len--; zy_label(); continue; }
        return r;
    }
}

typedef int(__cdecl *ZyName)(char *);
static int __cdecl zy_name(char *buf) {
    g_zy_naming = 1, g_zy_len = 0;
    int r = ((ZyName)zy_at(ZY_RVA_NAME))(buf);
    g_zy_naming = 0, g_zy_picker = NULL;
    return r;
}

/* The reading not asked, never shown, never sorted by: the new officer's is a space, as the game stores an
empty one; 0x403E09, the only way to an officer's reading for a screen, gives an empty string; the lists the
game sorts by reading (forces, cities, officers) go by the names' strokes instead. */
static int __cdecl zy_reading(void *window) {
    (void)window;
    lstrcpyA((char *)zy_byte(ZY_READING_COPY), " ");
    return 1;
}

static const char *__cdecl zy_no_reading(int id) {
    (void)id;
    char *shown = (char *)zy_byte(ZY_READING_SHOWN);
    shown[0] = 0;
    return shown;
}

static const char *__cdecl zy_no_city_reading(int city) {
    (void)city;
    char *shown = (char *)zy_byte(ZY_CITY_READING_SHOWN);
    shown[0] = 0;
    return shown;
}

typedef const unsigned char *(__cdecl *ZyOfficer)(int);
static int zy_strokes_of(int id, unsigned char *out) {
    const unsigned char *name = ((ZyOfficer)zy_at(ZY_RVA_OFFICER))(id);
    wchar_t w[9];
    int n = decode(name, lstrlenA((const char *)name) < 8 ? lstrlenA((const char *)name) : 8, w, 9, NULL, NULL);
    for (int i = 0; i < n; i++) out[i] = g_zy_strokes[w[i]] ? g_zy_strokes[w[i]] : 99;
    return n;
}

/* 0x473988's contract: 1 when officer a goes after officer b; 0xFFFF (none) goes last. */
static int __cdecl zy_after(int a, int b) {
    if (a == b || b == 0xFFFF) return 0;
    if (a == 0xFFFF) return 1;
    unsigned char sa[9], sb[9];
    int na = zy_strokes_of(a, sa), nb = zy_strokes_of(b, sb);
    for (int i = 0; i < na && i < nb; i++)
        if (sa[i] != sb[i]) return sa[i] > sb[i];
    return na > nb;
}

static int zy_call_to(unsigned char *site, DWORD rva) {
    return site[0] == 0xE8 && site + 5 + *(LONG *)(site + 1) == zy_at(rva);
}

static void zy_point(unsigned char *site, void *to) {
    unsigned char call[5] = {0xE8};
    *(LONG *)(call + 1) = (LONG)((unsigned char *)to - (site + 5));
    write_code(site, call, 5);
}

static void zy_jump(unsigned char *from, void *to) {
    unsigned char jmp[5] = {0xE9};
    *(LONG *)(jmp + 1) = (LONG)((unsigned char *)to - (from + 5));
    write_code(from, jmp, 5);
}

static void zy_patch(void) {
    static LONG done;
    if (done || !g_zy_n) return;
    unsigned char *name = zy_at(ZY_RVA_NAME_CALL), *index = zy_at(ZY_RVA_INDEX_CALL), *list = zy_at(ZY_RVA_LIST_CALL);
    unsigned char *reading = zy_at(ZY_RVA_READING), *pick = zy_at(ZY_RVA_PICK_CALL), *input = zy_at(ZY_RVA_INPUT_CALL);
    DWORD *cases = (DWORD *)zy_at(ZY_RVA_CASES);
    static const unsigned char reading_jp[3] = {0x55, 0x8B, 0xEC};
    if (!readable(name, 5) || !zy_call_to(name, ZY_RVA_NAME) || !zy_call_to(index, ZY_RVA_INDEX)
        || !zy_call_to(list, ZY_RVA_LIST) || !zy_call_to(pick, ZY_RVA_SHOW) || !zy_call_to(input, ZY_RVA_INPUT) || memcmp(reading, reading_jp, 3) || cases[7] != 0x4A6F90)
        return; /* not decrypted yet, or another exe */
    zy_point(name, zy_name);
    zy_point(index, zy_index);
    zy_point(list, zy_list);
    zy_point(pick, zy_index_pick);
    zy_point(input, zy_input);
    zy_jump(reading, zy_reading);
    static const unsigned char get_jp[5] = {0x55, 0x8B, 0xEC, 0x6A, 0x0B}, by_jp[6] = {0x55, 0x8B, 0xEC, 0x83, 0xEC, 0x0C};
    unsigned char *get = zy_at(ZY_RVA_GET_READING), *by = zy_at(ZY_RVA_BY_READING);
    static const unsigned char city_jp[5] = {0x55, 0x8B, 0xEC, 0x6A, 0x07};
    unsigned char *city = zy_at(ZY_RVA_GET_CITY_READING);
    int hidden = !memcmp(get, get_jp, 5) + !memcmp(city, city_jp, 5), ordered = !memcmp(by, by_jp, 6);
    if (!memcmp(get, get_jp, 5)) zy_jump(get, zy_no_reading);
    if (!memcmp(city, city_jp, 5)) zy_jump(city, zy_no_city_reading);
    if (ordered) zy_jump(by, zy_after);
    DWORD none = (DWORD)(zy_at(ZY_RVA_NO_CASE));
    write_code((unsigned char *)&cases[7], &none, 4);  /* 平假 */
    write_code((unsigned char *)&cases[8], &none, 4);  /* 片假 */
    write_code((unsigned char *)&cases[11], &none, 4); /* 第二 */
    unsigned char *limit = zy_at(ZY_RVA_INDEX_LIMIT), all = ZY_CELLS;
    if (*limit == ZY_INDEX_KANA) write_code(limit, &all, 1); /* the keyboard's last row too */
    done = 1;
    slog("注音選字: picker patched, readings hidden %d of 2, lists by strokes %d", hidden, ordered);
}
