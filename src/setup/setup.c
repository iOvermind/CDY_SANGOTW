/* 三國志中文化安裝程式. Pick steamapps\common, scan it for the six game folders, then tick which games to
   install or update. Drawn like CDY_BOPOMOFO's installer (docs/DESIGN.md「安裝視窗」there): the tile, the
   name and version, one card per page, buttons at the bottom right, tinted with the Windows accent colour
   and following light or dark mode. Pages: 選資料夾 → 選遊戲 → 安裝中 → 結果.

   tools/setup_pack.py appends the payload to this exe: our own files ("San6WPK/winmm.dll") and a patch per
   game ("San6WPK.sgp", tools/patch_build.py) that makes the Chinese data files from the player's own Steam
   files, so the installer carries none of the original game:
     entries  { u16 path_len; char path[path_len] (UTF-8); u32 size; u8 data[size]; }
     trailer  { char magic[8] = "SANGOTW2"; u32 count; u32 first_entry_offset; }
   The list shows only the games in the payload. A patch's source is read from <game>\sangotw_backup\ when a
   copy is there (San6's outputs replace their own sources), else from the game folder; a game whose sources
   are not the Steam files cannot be ticked. A file the install replaces is first copied to
   <game>\sangotw_backup\ unless a copy is already there, so the backup keeps the first version found and
   reinstalling never overwrites it. An output already equal to the patch's is left alone. */
#ifndef UNICODE
#define UNICODE
#endif
#ifndef _UNICODE
#define _UNICODE
#endif
#include <windows.h>
#include <windowsx.h>
#include <shlobj.h>
#include <dwmapi.h>
#include <gdiplus.h>
#include <stdio.h>

#include "patch.h"

#ifndef VERSION
#define VERSION "0.0.0"
#endif
#define WIDEN2(s) L##s
#define WIDEN(s) WIDEN2(s)
#define BACKUP L"sangotw_backup"

/* ---- the games and the payload ---- */

typedef struct {
    const wchar_t *folder, *exe, *name;
    const wchar_t *stale; /* a file an older test build left that must go, or NULL */
} Game;

static const Game GAMES[] = {
    {L"San1", L"San1.exe", L"三國志", NULL},
    {L"San2", L"San2.exe", L"三國志Ⅱ", NULL},
    {L"San3", L"San3.exe", L"三國志Ⅲ", NULL},
    {L"San4WPK", L"San4WPK.exe", L"三國志Ⅳ 威力加強版", L"winmm.dll"},
    {L"San5WPK", L"San5WPK.exe", L"三國志Ⅴ 威力加強版", NULL},
    {L"San6WPK", L"San6WPK.exe", L"三國志Ⅵ 威力加強版", NULL},
};
enum { NGAMES = sizeof GAMES / sizeof *GAMES };

/* What the scan found for one game. */
typedef enum { ABSENT, MISMATCH, FRESH, OUTDATED, CURRENT } Found;
static const wchar_t *const FOUND_TEXT[] = {L"找不到", L"檔案跟 Steam 版對不上", L"未安裝", L"有新版，可更新", L"已是最新"};

typedef struct { int game; wchar_t rel[MAX_PATH]; DWORD size, offset; } Entry;

static Entry *g_entries;   /* our own files */
static int g_count;
static sg_patch g_patch[NGAMES];
static unsigned char *g_patch_data[NGAMES];
static DWORD g_bytes[NGAMES]; /* own files and patch outputs, for the progress bar */
static int g_rows, g_row_game[NGAMES]; /* the games in the payload, one row each */
static wchar_t g_games_text[200];      /* their names, for the folder page */
static wchar_t g_self[MAX_PATH];

static int read_at(HANDLE f, DWORD off, void *buf, DWORD n)
{
    DWORD got;
    return SetFilePointer(f, off, NULL, FILE_BEGIN) != INVALID_SET_FILE_POINTER
        && ReadFile(f, buf, n, &got, NULL) && got == n;
}

static HANDLE open_self(void) { return CreateFileW(g_self, GENERIC_READ, FILE_SHARE_READ, NULL, OPEN_EXISTING, 0, NULL); }

static int game_of(const wchar_t *name, size_t len)
{
    for (int g = 0; g < NGAMES; g++)
        if (len == wcslen(GAMES[g].folder) && !_wcsnicmp(name, GAMES[g].folder, len)) return g;
    return -1;
}

static int load_patch(HANDLE f, int g, DWORD off, DWORD size)
{
    if (g < 0 || g_patch_data[g] || !(g_patch_data[g] = malloc(size ? size : 1))) return 0;
    if (!read_at(f, off, g_patch_data[g], size) || sg_parse(g_patch_data[g], size, &g_patch[g])) return 0;
    for (uint32_t i = 0; i < g_patch[g].count; i++) g_bytes[g] += g_patch[g].entries[i].out_size;
    return 1;
}

static int load_payload(void)
{
    HANDLE f = open_self();
    if (f == INVALID_HANDLE_VALUE) return 0;
    DWORD end = GetFileSize(f, NULL);
    struct { char magic[8]; DWORD count, first; } t;
    int ok = end > sizeof t && read_at(f, end - sizeof t, &t, sizeof t) && !memcmp(t.magic, "SANGOTW2", 8);
    if (ok) g_entries = calloc(t.count, sizeof *g_entries);
    DWORD off = ok ? t.first : 0;
    for (DWORD i = 0; ok && i < t.count; i++) {
        unsigned short len;
        char path[MAX_PATH];
        DWORD size;
        ok = read_at(f, off, &len, 2) && len < MAX_PATH && read_at(f, off + 2, path, len) && read_at(f, off + 2 + len, &size, 4);
        if (!ok) break;
        path[len] = 0;
        Entry *e = &g_entries[g_count];
        MultiByteToWideChar(CP_UTF8, 0, path, -1, e->rel, MAX_PATH);
        wchar_t *slash = wcschr(e->rel, L'/');
        size_t n = wcslen(e->rel);
        e->size = size;
        e->offset = off + 2 + len + 4;
        off = e->offset + size;
        if (!slash) { /* "<game>.sgp" */
            ok = n > 4 && !_wcsicmp(e->rel + n - 4, L".sgp") && load_patch(f, game_of(e->rel, n - 4), e->offset, size);
            continue;
        }
        e->game = game_of(e->rel, slash - e->rel);
        for (wchar_t *p = e->rel; *p; p++) if (*p == L'/') *p = L'\\';
        if (e->game >= 0) g_bytes[e->game] += size, g_count++;
    }
    CloseHandle(f);
    for (int g = 0; g < NGAMES; g++)
        if (g_bytes[g]) {
            if (g_rows) wcsncat(g_games_text, L"、", 200 - wcslen(g_games_text) - 1);
            wcsncat(g_games_text, GAMES[g].name, 200 - wcslen(g_games_text) - 1);
            g_row_game[g_rows++] = g;
        }
    if (g_rows == NGAMES) wcscpy(g_games_text, L"三國志一到六代");
    return ok && g_rows;
}

static int exists(const wchar_t *p) { return GetFileAttributesW(p) != INVALID_FILE_ATTRIBUTES; }

/* What went wrong, in the words Windows uses on this machine. */
static void why(wchar_t *buf, int n)
{
    DWORD e = GetLastError();
    if (e == ERROR_SHARING_VIOLATION || e == ERROR_LOCK_VIOLATION) { wcsncpy(buf, L"遊戲還開著，請先關閉遊戲", n); return; }
    if (!FormatMessageW(FORMAT_MESSAGE_FROM_SYSTEM | FORMAT_MESSAGE_IGNORE_INSERTS, NULL, e, 0, buf, n, NULL))
        _snwprintf(buf, n, L"錯誤 %lu", e);
    for (wchar_t *p = buf; *p; p++) if (*p == L'\r' || *p == L'\n') *p = 0;
}

static void make_parents(wchar_t *path)
{
    for (wchar_t *p = path + 3; *p; p++)
        if (*p == L'\\') { *p = 0; CreateDirectoryW(path, NULL); *p = L'\\'; }
}

static const wchar_t *sub_of(const Entry *e) { return e->rel + wcslen(GAMES[e->game].folder) + 1; }

/* A patch's path ("san6cht/bmp/125.bmp") as a Windows path under the game folder. */
static void patch_path(const char *rel, wchar_t *out)
{
    MultiByteToWideChar(CP_UTF8, 0, rel, -1, out, MAX_PATH);
    for (wchar_t *p = out; *p; p++) if (*p == L'/') *p = L'\\';
}

/* The whole file, malloc'd; NULL if it cannot be read. */
static unsigned char *slurp(const wchar_t *path, size_t *n)
{
    HANDLE f = CreateFileW(path, GENERIC_READ, FILE_SHARE_READ | FILE_SHARE_WRITE, NULL, OPEN_EXISTING, 0, NULL);
    LARGE_INTEGER size;
    unsigned char *d = NULL;
    DWORD got;
    if (f == INVALID_HANDLE_VALUE) return NULL;
    if (GetFileSizeEx(f, &size) && size.QuadPart < 0x40000000 && (d = malloc(size.QuadPart ? (size_t)size.QuadPart : 1))
        && !(ReadFile(f, d, (DWORD)size.QuadPart, &got, NULL) && got == size.QuadPart)) {
        free(d);
        d = NULL;
    }
    *n = d ? (size_t)size.QuadPart : 0;
    CloseHandle(f);
    return d;
}

/* The source of a patch entry: the backup's copy when it is the Steam file, else the game's file when that
   is (a backup made over an earlier, hand-copied patch holds patched files). When neither is, the backup's
   copy if there is one. *shown is the path to name in a message, relative to the game folder. */
static unsigned char *read_source(const wchar_t *dir, const sg_entry *e, size_t *n, wchar_t *shown)
{
    wchar_t sub[MAX_PATH], path[MAX_PATH];
    unsigned char *kept = NULL, *d;
    size_t kept_n = 0;
    patch_path(e->src_path, sub);
    _snwprintf(path, MAX_PATH, L"%s\\" BACKUP L"\\%s", dir, sub);
    if ((kept = slurp(path, &kept_n))) {
        _snwprintf(shown, MAX_PATH, BACKUP L"\\%s", sub);
        if (!sg_check_source(e, kept, kept_n)) { *n = kept_n; return kept; }
    }
    _snwprintf(path, MAX_PATH, L"%s\\%s", dir, sub);
    if ((d = slurp(path, n)) && (!kept || !sg_check_source(e, d, *n))) {
        free(kept);
        wcscpy(shown, sub);
        return d;
    }
    free(d);
    *n = kept_n;
    return kept;
}

/* Whether the installed file already holds exactly this entry's bytes. */
static int same_file(HANDLE self, const Entry *e, const wchar_t *path)
{
    HANDLE f = CreateFileW(path, GENERIC_READ, FILE_SHARE_READ | FILE_SHARE_WRITE, NULL, OPEN_EXISTING, 0, NULL);
    if (f == INVALID_HANDLE_VALUE) return 0;
    static char a[1 << 16], b[1 << 16];
    int same = GetFileSize(f, NULL) == e->size;
    DWORD off = 0, got;
    while (same && off < e->size) {
        DWORD n = e->size - off < sizeof a ? e->size - off : sizeof a;
        same = ReadFile(f, a, n, &got, NULL) && got == n && read_at(self, e->offset + off, b, n) && !memcmp(a, b, n);
        off += n;
    }
    CloseHandle(f);
    return same;
}

/* Whether the file at path is this patch entry's output. */
static int made_already(const sg_entry *e, const wchar_t *path)
{
    size_t n;
    unsigned char *d = slurp(path, &n), sha[32];
    int same = d && n == e->out_size;
    if (same) {
        sg_sha256(d, n, sha);
        same = !memcmp(sha, e->out_sha, 32);
    }
    free(d);
    return same;
}

/* ---- state ---- */

typedef enum { PAGE_FOLDER, PAGE_CHOOSE, PAGE_WORKING, PAGE_DONE } Page;

static struct {
    Page page;
    wchar_t root[MAX_PATH];
    Found found[NGAMES];
    wchar_t status[NGAMES][MAX_PATH + 40]; /* the status column; for MISMATCH it names the file */
    int ticked[NGAMES];
    wchar_t folder_error[256];
    /* install progress and results, written by the worker before it posts WM_STEP / WM_FINISHED */
    volatile LONG done_bytes;
    DWORD total_bytes;
    volatile LONG current;
    wchar_t result[NGAMES][MAX_PATH + 100];
    int failed;
} S;

#define WM_STEP (WM_APP + 1)
#define WM_FINISHED (WM_APP + 2)

static HWND g_wnd, g_edit;

static int installable(int g) { return S.found[g] >= FRESH; }

static void game_dir(const wchar_t *root, int g, wchar_t *out)
{
    wcsncpy(out, root, MAX_PATH);
    size_t n = wcslen(out);
    while (n && (out[n - 1] == L'\\' || out[n - 1] == L'/')) out[--n] = 0;
    _snwprintf(out + n, MAX_PATH - n, L"\\%s", GAMES[g].folder);
}

/* The user may pick the Steam folder or steamapps instead of steamapps\common: walk down to it. */
static void settle(wchar_t *p)
{
    wchar_t q[MAX_PATH];
    static const wchar_t *const down[] = {L"\\steamapps\\common", L"\\common"};
    for (int i = 0; i < 2; i++) {
        _snwprintf(q, MAX_PATH, L"%s%s", p, down[i]);
        if (exists(q)) { wcsncpy(p, q, MAX_PATH); return; }
    }
}

/* Installed and up to date: every own file equal and every patch output's SHA-256 the patch's. */
static int up_to_date(HANDLE self, int g, const wchar_t *dir)
{
    wchar_t path[MAX_PATH], sub[MAX_PATH];
    _snwprintf(path, MAX_PATH, L"%s\\winspool.drv", dir);
    if (!exists(path)) return 0;
    for (int i = 0; i < g_count; i++) {
        if (g_entries[i].game != g) continue;
        _snwprintf(path, MAX_PATH, L"%s\\%s", dir, sub_of(&g_entries[i]));
        if (!same_file(self, &g_entries[i], path)) return 0;
    }
    for (uint32_t i = 0; i < g_patch[g].count; i++) {
        patch_path(g_patch[g].entries[i].out_path, sub);
        _snwprintf(path, MAX_PATH, L"%s\\%s", dir, sub);
        if (!made_already(&g_patch[g].entries[i], path)) return 0;
    }
    return 1;
}

/* The first patch source that is not the Steam file, in *shown; 0 if every one is. */
static int bad_source(int g, const wchar_t *dir, wchar_t *shown)
{
    for (uint32_t i = 0; i < g_patch[g].count; i++) {
        const sg_entry *e = &g_patch[g].entries[i];
        size_t n;
        unsigned char *d = read_source(dir, e, &n, shown);
        int bad = !d || sg_check_source(e, d, n);
        free(d);
        if (bad) return 1;
    }
    return 0;
}

static int scan(void)
{
    HANDLE self = open_self();
    int any = 0;
    for (int g = 0; g < NGAMES; g++) {
        wchar_t dir[MAX_PATH], path[MAX_PATH], shown[MAX_PATH];
        game_dir(S.root, g, dir);
        _snwprintf(path, MAX_PATH, L"%s\\%s", dir, GAMES[g].exe);
        Found f = ABSENT;
        if (exists(path) && g_bytes[g]) {
            _snwprintf(path, MAX_PATH, L"%s\\winspool.drv", dir);
            f = up_to_date(self, g, dir) ? CURRENT : bad_source(g, dir, shown) ? MISMATCH : exists(path) ? OUTDATED : FRESH;
            any = 1;
        }
        S.found[g] = f;
        if (f == MISMATCH) _snwprintf(S.status[g], MAX_PATH + 40, L"%s：%s", FOUND_TEXT[f], shown);
        else wcscpy(S.status[g], FOUND_TEXT[f]);
        S.ticked[g] = f == FRESH || f == OUTDATED;
    }
    CloseHandle(self);
    return any;
}

static void progress(DWORD n)
{
    InterlockedExchangeAdd(&S.done_bytes, n);
    PostMessageW(g_wnd, WM_STEP, 0, 0);
}

static int copy_out(HANDLE self, const Entry *e, const wchar_t *dst)
{
    HANDLE f = CreateFileW(dst, GENERIC_WRITE, 0, NULL, CREATE_ALWAYS, FILE_ATTRIBUTE_NORMAL, NULL);
    if (f == INVALID_HANDLE_VALUE) return 0;
    static char buf[1 << 16];
    DWORD left = e->size, off = e->offset, put;
    int ok = 1;
    while (ok && left) {
        DWORD n = left < sizeof buf ? left : sizeof buf;
        ok = read_at(self, off, buf, n) && WriteFile(f, buf, n, &put, NULL) && put == n;
        left -= n, off += n;
        progress(n);
    }
    CloseHandle(f);
    return ok;
}

static int write_file(const wchar_t *dst, const unsigned char *d, size_t n)
{
    HANDLE f = CreateFileW(dst, GENERIC_WRITE, 0, NULL, CREATE_ALWAYS, FILE_ATTRIBUTE_NORMAL, NULL);
    if (f == INVALID_HANDLE_VALUE) return 0;
    DWORD put;
    int ok = WriteFile(f, d, (DWORD)n, &put, NULL) && put == n;
    CloseHandle(f);
    return ok;
}

/* Keep the first copy of a file this install replaces or removes: <game>\sangotw_backup\<same path>. */
static int back_up(const wchar_t *dir, const wchar_t *sub, int move)
{
    wchar_t src[MAX_PATH], dst[MAX_PATH];
    _snwprintf(src, MAX_PATH, L"%s\\%s", dir, sub);
    if (!exists(src)) return 1;
    _snwprintf(dst, MAX_PATH, L"%s\\" BACKUP L"\\%s", dir, sub);
    if (exists(dst)) return move ? DeleteFileW(src) : 1;
    make_parents(dst);
    return move ? MoveFileW(src, dst) : CopyFileW(src, dst, TRUE);
}

/* Make one patch output from the player's file. 1 when it is in place (made now or already), else 0 with
   the reason in S.result[g]. */
static int make_one(int g, const wchar_t *dir, const sg_entry *e, int *written)
{
    wchar_t sub[MAX_PATH], dst[MAX_PATH], shown[MAX_PATH], err[200];
    size_t sn, on;
    unsigned char *out = NULL, *src;
    int rc, ok = 0;
    patch_path(e->out_path, sub);
    _snwprintf(dst, MAX_PATH, L"%s\\%s", dir, sub);
    if (made_already(e, dst)) { progress(e->out_size); return 1; }
    if (!(src = read_source(dir, e, &sn, shown))) {
        why(err, 200);
        _snwprintf(S.result[g], MAX_PATH + 100, L"%s：讀不到 %s（%s）。", GAMES[g].name, shown, err);
        return 0;
    }
    rc = sg_make(e, src, sn, &out, &on);
    free(src);
    if (rc == SG_ESOURCE)
        _snwprintf(S.result[g], MAX_PATH + 100, L"%s：%s 跟 Steam 版對不上。", GAMES[g].name, shown);
    else if (rc)
        _snwprintf(S.result[g], MAX_PATH + 100, L"%s：%s 做不出來（%hs）。", GAMES[g].name, sub, sg_strerror(rc));
    else {
        make_parents(dst);
        if (!back_up(dir, sub, 0) || !write_file(dst, out, on)) {
            why(err, 200);
            _snwprintf(S.result[g], MAX_PATH + 100, L"%s：%s 寫不進去（%s）。", GAMES[g].name, sub, err);
        } else if (!made_already(e, dst))
            _snwprintf(S.result[g], MAX_PATH + 100, L"%s：寫進去的 %s 不對，請再裝一次。", GAMES[g].name, sub);
        else ok = 1, ++*written;
    }
    free(out);
    progress(e->out_size);
    return ok;
}

static DWORD WINAPI install(void *arg)
{
    (void)arg;
    HANDLE self = open_self();
    for (int g = 0; g < NGAMES; g++) {
        if (!S.ticked[g]) continue;
        InterlockedExchange(&S.current, g);
        PostMessageW(g_wnd, WM_STEP, 0, 0);
        wchar_t dir[MAX_PATH], err[200];
        game_dir(S.root, g, dir);
        int done = 0, failed = 0;
        if (GAMES[g].stale && !back_up(dir, GAMES[g].stale, 1)) {
            why(err, 200);
            _snwprintf(S.result[g], MAX_PATH + 100, L"%s：舊的 %s 移不走（%s）。", GAMES[g].name, GAMES[g].stale, err);
            failed = 1;
        }
        for (uint32_t i = 0; i < g_patch[g].count && !failed; i++)
            failed = !make_one(g, dir, &g_patch[g].entries[i], &done);
        for (int i = 0; i < g_count && !failed; i++) {
            const Entry *e = &g_entries[i];
            if (e->game != g) continue;
            wchar_t dst[MAX_PATH];
            _snwprintf(dst, MAX_PATH, L"%s\\%s", dir, sub_of(e));
            make_parents(dst);
            if (!back_up(dir, sub_of(e), 0) || !copy_out(self, e, dst)) {
                why(err, 200);
                _snwprintf(S.result[g], MAX_PATH + 100, L"%s：%s 寫不進去（%s）。", GAMES[g].name, sub_of(e), err);
                failed = 1;
            } else done++;
        }
        if (!failed) _snwprintf(S.result[g], MAX_PATH + 100, L"%s：完成，寫入 %d 個檔案。", GAMES[g].name, done);
        S.failed |= failed;
    }
    CloseHandle(self);
    PostMessageW(g_wnd, WM_FINISHED, 0, 0);
    return 0;
}

/* ---- look: CDY_BOPOMOFO's palette, opaque (its fallback when there is no Acrylic) ---- */

typedef DWORD Rgb; /* 0xRRGGBB */
static struct {
    int dark;
    Rgb accent, window, title, card, control, control_hover, field, ink, ink2, ink3, on_accent, error;
    ARGB stroke, stroke_strong, hover;
} P;

static Rgb mix(Rgb a, double t, Rgb b)
{
    Rgb out = 0;
    for (int s = 0; s < 24; s += 8)
        out |= (Rgb)(((a >> s) & 255) * t + ((b >> s) & 255) * (1 - t) + 0.5) << s;
    return out;
}

static void load_palette(void)
{
    DWORD light = 1, abgr = 0xffd47800, n = sizeof light;
    RegGetValueW(HKEY_CURRENT_USER, L"Software\\Microsoft\\Windows\\CurrentVersion\\Themes\\Personalize", L"AppsUseLightTheme",
                 RRF_RT_REG_DWORD, NULL, &light, &n);
    n = sizeof abgr;
    RegGetValueW(HKEY_CURRENT_USER, L"Software\\Microsoft\\Windows\\DWM", L"AccentColor", RRF_RT_REG_DWORD, NULL, &abgr, &n);
    Rgb accent = (abgr & 255) << 16 | (abgr & 0xff00) | (abgr >> 16 & 255);
    P.dark = !light;
    if (P.dark) {
        P.window = mix(accent, 0.18, 0x202020);
        P.title = mix(accent, 0.24, 0x202020);
        P.card = mix(0xffffff, 0.0512, P.window);
        P.control = mix(0xffffff, 0.0605, P.card);
        P.control_hover = mix(0xffffff, 0.0837, P.card);
        P.field = mix(accent, 0.08, 0x1c1c1c);
        P.accent = mix(accent, 0.52, 0xffffff);
        P.on_accent = 0x000000;
        P.ink = 0xffffff;
        P.ink2 = mix(0xffffff, 0.786, P.card);
        P.ink3 = mix(0xffffff, 0.5, P.card);
        P.error = 0xff99a4;
        P.stroke = 0x12ffffff, P.stroke_strong = 0x29ffffff, P.hover = 0x0fffffff;
    } else {
        P.window = mix(accent, 0.12, 0xf3f3f3);
        P.title = mix(accent, 0.18, 0xf3f3f3);
        P.card = mix(0xffffff, 0.72, P.window);
        P.control = mix(0xffffff, 0.7, P.card);
        P.control_hover = mix(0xf9f9f9, 0.5, P.card);
        P.field = 0xfbfbfb;
        P.accent = mix(accent, 0.82, 0x000000);
        P.on_accent = 0xffffff;
        P.ink = 0x1b1b1b;
        P.ink2 = 0x5f5f5f;
        P.ink3 = 0x8b8b8b;
        P.error = 0xc42b1c;
        P.stroke = 0x0f000000, P.stroke_strong = 0x29000000, P.hover = 0x09000000;
    }
}

static COLORREF cref(Rgb c) { return RGB(c >> 16 & 255, c >> 8 & 255, c & 255); }
static ARGB argb(Rgb c, double alpha) { return (ARGB)(alpha * 255 + 0.5) << 24 | c; }
static ARGB faded(ARGB c, double a) { return (ARGB)((c >> 24) * a + 0.5) << 24 | (c & 0xffffff); }

/* ---- layout, in DIPs ---- */

#define W 560.0f
#define H 476.0f
#define INSET 24.0f
#define CARD_TOP 92.0f
#define ROW_TOP 168.0f /* first game row on the choose page */
#define ROW_H 36.0f

typedef struct { float x, y, w, h; } Box;
static int in_box(Box b, float x, float y) { return x >= b.x && x < b.x + b.w && y >= b.y && y < b.y + b.h; }

typedef enum { ACT_NONE, ACT_BROWSE, ACT_SCAN, ACT_CANCEL, ACT_INSTALL, ACT_BACK, ACT_CLOSE, ACT_ROW } Act;
typedef struct { Act act; const wchar_t *label; int primary, enabled; Box box; } Button;

static float g_scale = 1;
static HFONT g_fonts[5];
enum { F_TITLE, F_BODY, F_STRONG, F_CAPTION, F_TILE };

static int any_ticked(void)
{
    for (int g = 0; g < NGAMES; g++) if (S.ticked[g]) return 1;
    return 0;
}

static float text_width(HDC dc, int font, const wchar_t *s)
{
    SelectObject(dc, g_fonts[font]);
    SIZE z;
    GetTextExtentPoint32W(dc, s, (int)wcslen(s), &z);
    return z.cx / g_scale;
}

/* The bottom-right buttons of the current page, primary first, laid out right to left. */
static int page_buttons(HDC dc, Button *out)
{
    int n = 0;
    switch (S.page) {
    case PAGE_FOLDER:
        out[n++] = (Button){ACT_SCAN, L"掃描", 1, 1, {0, 0, 0, 0}};
        out[n++] = (Button){ACT_CANCEL, L"取消", 0, 1, {0, 0, 0, 0}};
        break;
    case PAGE_CHOOSE:
        out[n++] = (Button){ACT_INSTALL, L"安裝", 1, any_ticked(), {0, 0, 0, 0}};
        out[n++] = (Button){ACT_BACK, L"上一步", 0, 1, {0, 0, 0, 0}};
        break;
    case PAGE_WORKING:
        break;
    case PAGE_DONE:
        out[n++] = (Button){ACT_CLOSE, L"完成", 1, 1, {0, 0, 0, 0}};
        break;
    }
    float right = W - INSET;
    for (int i = n - 1; i >= 0; i--) {
        float w = text_width(dc, F_BODY, out[i].label) + 40;
        if (w < 96) w = 96;
        out[i].box = (Box){right - w, H - INSET - 32, w, 32};
        right -= w + 8;
    }
    return n;
}

static Box browse_box(void) { return (Box){W - INSET - 16 - 96, 160, 96, 32}; }
static Box field_box(void) { return (Box){INSET + 16, 160, W - 2 * INSET - 32 - 96 - 8, 32}; }
static Box row_box(int g) { return (Box){INSET + 8, ROW_TOP + g * ROW_H, W - 2 * INSET - 16, ROW_H - 2}; }

/* Hover, press and keyboard focus index into items(): on the folder page 瀏覽 then the buttons, on the
   choose page the game rows then the buttons. -1 = none; the edit box keeps its own focus. */
static int g_hover = -1, g_press = -1, g_focus = -1, g_keyboard;

typedef struct { Act act; int row; Box box; int enabled; } Item;

static int items(HDC dc, Item *out)
{
    Button b[3];
    int nb = page_buttons(dc, b), n = 0;
    if (S.page == PAGE_FOLDER) out[n++] = (Item){ACT_BROWSE, -1, browse_box(), 1};
    if (S.page == PAGE_CHOOSE)
        for (int i = 0; i < g_rows; i++) out[n++] = (Item){ACT_ROW, i, row_box(i), installable(g_row_game[i])};
    for (int i = 0; i < nb; i++) out[n++] = (Item){b[i].act, -1, b[i].box, b[i].enabled};
    return n;
}

/* ---- drawing ---- */

static GpGraphics *g_gp;

static void round_path(GpPath *p, Box b, float r, float s)
{
    float x = b.x * s, y = b.y * s, w = b.w * s, h = b.h * s, d = 2 * r * s;
    GdipResetPath(p);
    if (d <= 0) { GdipAddPathRectangle(p, x, y, w, h); return; }
    GdipAddPathArc(p, x, y, d, d, 180, 90);
    GdipAddPathArc(p, x + w - d, y, d, d, 270, 90);
    GdipAddPathArc(p, x + w - d, y + h - d, d, d, 0, 90);
    GdipAddPathArc(p, x, y + h - d, d, d, 90, 90);
    GdipClosePathFigure(p);
}

static void fill_at(Box b, float r, ARGB c, float s)
{
    GpPath *p;
    GpSolidFill *br;
    GdipCreatePath(FillModeAlternate, &p);
    round_path(p, b, r, s);
    GdipCreateSolidFill(c, &br);
    GdipFillPath(g_gp, (GpBrush *)br, p);
    GdipDeleteBrush((GpBrush *)br);
    GdipDeletePath(p);
}

static void fill(Box b, float r, ARGB c) { fill_at(b, r, c, g_scale); }

static void outline(Box b, float r, ARGB c, float width)
{
    GpPath *p;
    GpPen *pen;
    float half = width / 2 / g_scale;
    GdipCreatePath(FillModeAlternate, &p);
    round_path(p, (Box){b.x + half, b.y + half, b.w - 2 * half, b.h - 2 * half}, r, g_scale);
    GdipCreatePen1(c, width, UnitPixel, &pen);
    GdipDrawPath(g_gp, pen, p);
    GdipDeletePen(pen);
    GdipDeletePath(p);
}

static void stroke(Box b, float r, ARGB c) { outline(b, r, c, 1); }

static void check_mark(Box b, ARGB c)
{
    GpPen *pen;
    float s = g_scale;
    GdipCreatePen1(c, 1.6f * s, UnitPixel, &pen);
    GpPointF pts[3] = {{(b.x + 5) * s, (b.y + 10) * s}, {(b.x + 8.5f) * s, (b.y + 13.5f) * s}, {(b.x + 15) * s, (b.y + 6.5f) * s}};
    GdipDrawLines(g_gp, pen, pts, 3);
    GdipDeletePen(pen);
}

static void focus_ring(Box b, float r)
{
    if (g_keyboard) outline((Box){b.x - 3, b.y - 3, b.w + 6, b.h + 6}, r + 3, argb(P.ink, 1), 2 * g_scale);
}

static void text(HDC dc, int font, const wchar_t *s, Box b, Rgb c, UINT align)
{
    SelectObject(dc, g_fonts[font]);
    SetTextColor(dc, cref(c));
    RECT r = {(LONG)(b.x * g_scale), (LONG)(b.y * g_scale), (LONG)((b.x + b.w) * g_scale), (LONG)((b.y + b.h) * g_scale)};
    DrawTextW(dc, s, -1, &r, align | DT_SINGLELINE | DT_VCENTER | DT_NOPREFIX | DT_END_ELLIPSIS);
}

static void paint(HWND w)
{
    PAINTSTRUCT ps;
    HDC wdc = BeginPaint(w, &ps);
    RECT cr;
    GetClientRect(w, &cr);
    HDC dc = CreateCompatibleDC(wdc);
    HBITMAP bmp = CreateCompatibleBitmap(wdc, cr.right, cr.bottom);
    SelectObject(dc, bmp);
    SetBkMode(dc, TRANSPARENT);
    HBRUSH bg = CreateSolidBrush(cref(P.window));
    FillRect(dc, &cr, bg);
    DeleteObject(bg);

    Button b[3];
    int nb = page_buttons(dc, b);
    Item it[12];
    int ni = items(dc, it);
    int edit_focused = GetFocus() == g_edit;

    GdipCreateFromHDC(dc, &g_gp);
    GdipSetSmoothingMode(g_gp, SmoothingModeAntiAlias);
    GdipSetPixelOffsetMode(g_gp, PixelOffsetModeHalf);
    Box tile = {INSET, INSET, 44, 44};
    fill(tile, 8, argb(P.accent, 1));
    Box card = {INSET, CARD_TOP, W - 2 * INSET, H - CARD_TOP - INSET - 32 - 16};
    fill(card, 6, argb(P.card, 1));
    stroke(card, 6, P.stroke);
    if (S.page == PAGE_FOLDER) {
        Box f = field_box(), bb = browse_box();
        fill(f, 4, argb(edit_focused ? P.field : P.control, 1));
        stroke(f, 4, P.stroke);
        if (edit_focused) fill((Box){f.x + 1, f.y + f.h - 2, f.w - 2, 2}, 1, argb(P.accent, 1));
        else fill((Box){f.x + 1, f.y + f.h - 1, f.w - 2, 1}, 0, argb(P.ink2, 1));
        fill(bb, 4, argb(g_hover == 0 ? P.control_hover : P.control, 1));
        stroke(bb, 4, P.stroke_strong);
    }
    if (S.page == PAGE_CHOOSE)
        for (int i = 0; i < g_rows; i++) {
            int g = g_row_game[i];
            Box r = row_box(i), c = {r.x + 8, r.y + (r.h - 20) / 2, 20, 20};
            double a = installable(g) ? 1 : 0.45;
            if (g_hover == i) fill(r, 4, P.hover); /* the rows are the first items on this page */
            if (S.ticked[g]) {
                fill(c, 4, argb(P.accent, a));
                check_mark(c, argb(P.on_accent, a));
            } else {
                fill(c, 4, argb(P.control, a));
                stroke(c, 4, argb(P.ink2, a));
            }
        }
    if (S.page == PAGE_WORKING) {
        float inner = card.w - 32, f = S.total_bytes ? (float)S.done_bytes / S.total_bytes : 0;
        Box bar = {card.x + 16, CARD_TOP + 16 + 30 + 22 + 14, inner, 3};
        fill((Box){bar.x, bar.y + 1, inner, 1}, 0.5f, argb(P.ink3, 1));
        fill((Box){bar.x, bar.y, inner * f > 3 ? inner * f : 3, 3}, 1.5f, argb(P.accent, 1));
    }
    for (int i = 0; i < nb; i++) {
        double a = b[i].enabled ? 1 : 0.45;
        int hovered = b[i].enabled && g_hover >= 0 && g_hover < ni && it[g_hover].act == b[i].act;
        if (b[i].primary) fill(b[i].box, 4, argb(hovered ? mix(P.accent, 0.9, P.ink) : P.accent, a));
        else {
            fill(b[i].box, 4, argb(hovered ? P.control_hover : P.control, a));
            stroke(b[i].box, 4, faded(P.stroke_strong, a));
        }
    }
    if (g_focus >= 0 && g_focus < ni) focus_ring(it[g_focus].box, 4);
    GdipDeleteGraphics(g_gp);

    /* text, with GDI's ClearType on the now opaque buffer */
    text(dc, F_TILE, L"三", tile, P.on_accent, DT_CENTER);
    text(dc, F_TITLE, L"三國志中文化", (Box){INSET + 60, INSET - 4, 400, 34}, P.ink, DT_LEFT);
    text(dc, F_CAPTION, L"CDY_SANGOTW · 版本 " WIDEN(VERSION), (Box){INSET + 60, INSET + 30, 400, 18}, P.ink2, DT_LEFT);
    float x = card.x + 16, inner = card.w - 32, y = CARD_TOP + 16;
    wchar_t line[400];
    switch (S.page) {
    case PAGE_FOLDER:
        text(dc, F_STRONG, L"選擇 Steam 的遊戲資料夾", (Box){x, y, inner, 22}, P.ink, DT_LEFT);
        _snwprintf(line, 400, L"選 steamapps\\common，按「掃描」找出底下的%s。", g_games_text);
        text(dc, F_BODY, line, (Box){x, y + 30, inner, 20}, P.ink2, DT_LEFT);
        text(dc, F_BODY, L"瀏覽…", browse_box(), P.ink, DT_CENTER);
        if (S.folder_error[0]) text(dc, F_CAPTION, S.folder_error, (Box){x, 202, inner, 20}, P.error, DT_LEFT);
        text(dc, F_CAPTION, L"注音讀音與筆劃資料取自國家發展委員會「全字庫」，", (Box){x, card.y + card.h - 16 - 40, inner, 18}, P.ink3, DT_LEFT);
        text(dc, F_CAPTION, L"依政府資料開放授權條款－第一版（data.gov.tw/license）使用。", (Box){x, card.y + card.h - 16 - 20, inner, 18}, P.ink3, DT_LEFT);
        break;
    case PAGE_CHOOSE: {
        int found = 0;
        for (int g = 0; g < NGAMES; g++) found += S.found[g] != ABSENT;
        _snwprintf(line, 400, L"找到 %d 款遊戲，勾選要安裝或更新的", found);
        text(dc, F_STRONG, line, (Box){x, y, inner, 22}, P.ink, DT_LEFT);
        text(dc, F_CAPTION, S.root, (Box){x, y + 28, inner, 18}, P.ink2, DT_LEFT | DT_PATH_ELLIPSIS);
        for (int i = 0; i < g_rows; i++) {
            int g = g_row_game[i];
            Box r = row_box(i);
            int absent = S.found[g] == ABSENT;
            text(dc, F_BODY, GAMES[g].name, (Box){r.x + 40, r.y, 260, r.h}, absent ? mix(P.ink, 0.45, P.card) : P.ink, DT_LEFT);
            text(dc, F_CAPTION, S.status[g], (Box){r.x + 200, r.y, r.w - 200 - 12, r.h},
                 absent ? mix(P.ink2, 0.45, P.card) : S.found[g] == MISMATCH ? P.error : S.found[g] == CURRENT ? P.ink3 : P.ink2,
                 DT_RIGHT);
        }
        break;
    }
    case PAGE_WORKING: {
        text(dc, F_STRONG, L"正在安裝…", (Box){x, y, inner, 22}, P.ink, DT_LEFT);
        text(dc, F_BODY, GAMES[S.current].name, (Box){x, y + 30, inner, 20}, P.ink2, DT_LEFT);
        _snwprintf(line, 400, L"%d%%", S.total_bytes ? (int)((double)S.done_bytes * 100 / S.total_bytes + 0.5) : 0);
        text(dc, F_CAPTION, line, (Box){x, y + 30 + 22 + 24, inner, 18}, P.ink3, DT_LEFT);
        break;
    }
    case PAGE_DONE:
        text(dc, F_STRONG, S.failed ? L"安裝沒有完成" : L"安裝完成", (Box){x, y, inner, 22}, P.ink, DT_LEFT);
        y += 30;
        for (int g = 0; g < NGAMES; g++)
            if (S.result[g][0]) {
                text(dc, F_BODY, S.result[g], (Box){x, y, inner, 20}, P.ink2, DT_LEFT);
                y += 22;
            }
        y += 8;
        text(dc, F_BODY, L"被覆蓋的檔案備份在各遊戲資料夾的 " BACKUP L"。", (Box){x, y, inner, 20}, P.ink2, DT_LEFT);
        text(dc, F_BODY, L"要還原時把它們放回去，或在 Steam 驗證遊戲檔案完整性。", (Box){x, y + 22, inner, 20}, P.ink2, DT_LEFT);
        break;
    }
    for (int i = 0; i < nb; i++) {
        double a = b[i].enabled ? 1 : 0.45;
        Rgb fg = b[i].primary ? P.on_accent : P.ink, under = mix(b[i].primary ? P.accent : P.control, a, P.window);
        text(dc, F_BODY, b[i].label, b[i].box, mix(fg, a, under), DT_CENTER);
    }
    BitBlt(wdc, 0, 0, cr.right, cr.bottom, dc, 0, 0, SRCCOPY);
    DeleteObject(bmp);
    DeleteDC(dc);
    EndPaint(w, &ps);
}

/* ---- behaviour ---- */

static void place_edit(void)
{
    Box f = field_box();
    float s = g_scale;
    int ih = (int)(20 * s);
    ShowWindow(g_edit, S.page == PAGE_FOLDER ? SW_SHOW : SW_HIDE);
    MoveWindow(g_edit, (int)((f.x + 10) * s), (int)(f.y * s + (f.h * s - ih) / 2), (int)((f.w - 20) * s), ih, TRUE);
}

static void go(Page p)
{
    S.page = p;
    g_hover = g_press = g_focus = -1;
    place_edit();
    SetFocus(p == PAGE_FOLDER ? g_edit : g_wnd);
    InvalidateRect(g_wnd, NULL, FALSE);
}

static int CALLBACK browse_init(HWND w, UINT msg, LPARAM l, LPARAM data)
{
    (void)l;
    if (msg == BFFM_INITIALIZED) SendMessageW(w, BFFM_SETSELECTIONW, TRUE, data);
    return 0;
}

static void browse(void)
{
    wchar_t cur[MAX_PATH], out[MAX_PATH];
    GetWindowTextW(g_edit, cur, MAX_PATH);
    BROWSEINFOW bi = {g_wnd, NULL, out, L"選 Steam 的 steamapps\\common 資料夾", BIF_RETURNONLYFSDIRS | BIF_NEWDIALOGSTYLE,
                      browse_init, (LPARAM)cur, 0};
    PIDLIST_ABSOLUTE id = SHBrowseForFolderW(&bi);
    if (!id) return;
    if (SHGetPathFromIDListW(id, out)) { settle(out); SetWindowTextW(g_edit, out); }
    CoTaskMemFree(id);
}

static void act(Act a, int row)
{
    switch (a) {
    case ACT_BROWSE: browse(); break;
    case ACT_SCAN: {
        GetWindowTextW(g_edit, S.root, MAX_PATH);
        settle(S.root);
        SetWindowTextW(g_edit, S.root);
        HCURSOR old = SetCursor(LoadCursorW(NULL, IDC_WAIT));
        int any = scan();
        SetCursor(old);
        if (any) { S.folder_error[0] = 0; go(PAGE_CHOOSE); }
        else {
            _snwprintf(S.folder_error, 256, L"這個資料夾底下找不到%s，請改選 Steam 的 steamapps\\common。", g_games_text);
            InvalidateRect(g_wnd, NULL, FALSE);
        }
        break;
    }
    case ACT_ROW:
        if (installable(g_row_game[row])) S.ticked[g_row_game[row]] = !S.ticked[g_row_game[row]];
        InvalidateRect(g_wnd, NULL, FALSE);
        break;
    case ACT_BACK: go(PAGE_FOLDER); break;
    case ACT_INSTALL:
        S.total_bytes = 0;
        S.done_bytes = 0;
        S.failed = 0;
        for (int g = 0; g < NGAMES; g++) {
            S.result[g][0] = 0;
            if (S.ticked[g]) S.total_bytes += g_bytes[g];
        }
        go(PAGE_WORKING);
        CloseHandle(CreateThread(NULL, 0, install, NULL, 0, NULL));
        break;
    case ACT_CANCEL:
    case ACT_CLOSE: DestroyWindow(g_wnd); break;
    case ACT_NONE: break;
    }
}

static int current_items(Item *it)
{
    HDC dc = GetDC(g_wnd);
    int n = items(dc, it);
    ReleaseDC(g_wnd, dc);
    return n;
}

static int hit(LPARAM lp)
{
    float x = GET_X_LPARAM(lp) / g_scale, y = GET_Y_LPARAM(lp) / g_scale;
    Item it[12];
    int n = current_items(it);
    for (int i = 0; i < n; i++)
        if (it[i].enabled && in_box(it[i].box, x, y)) return i;
    return -1;
}

static void press(int i)
{
    Item it[12];
    int n = current_items(it);
    if (i >= 0 && i < n && it[i].enabled) act(it[i].act, it[i].row);
}

/* Enter with nothing focused: the page's primary button. */
static void primary(void)
{
    Item it[12];
    int n = current_items(it);
    for (int i = 0; i < n; i++)
        if (it[i].act == ACT_SCAN || it[i].act == ACT_INSTALL || it[i].act == ACT_CLOSE) {
            if (it[i].enabled) act(it[i].act, -1);
            return;
        }
}

/* Tab and Shift+Tab walk the edit box (folder page, slot -1) and the enabled items. */
static void tab(int back)
{
    Item it[12];
    int n = current_items(it), edit = S.page == PAGE_FOLDER;
    int at = GetFocus() == g_edit ? -1 : g_focus;
    g_keyboard = 1;
    for (int step = 0; step < n + edit; step++) {
        at += back ? -1 : 1;
        if (at < (edit ? -1 : 0)) at = n - 1;
        if (at >= n) at = edit ? -1 : 0;
        if (at == -1 || it[at].enabled) break;
    }
    g_focus = at;
    SetFocus(at == -1 ? g_edit : g_wnd);
    InvalidateRect(g_wnd, NULL, FALSE);
}

static WNDPROC g_edit_proc;
static LRESULT CALLBACK edit_proc(HWND w, UINT msg, WPARAM wp, LPARAM lp)
{
    if (msg == WM_KEYDOWN && (wp == VK_TAB || wp == VK_RETURN || wp == VK_ESCAPE)) {
        if (wp == VK_TAB) tab(GetKeyState(VK_SHIFT) < 0);
        else act(wp == VK_RETURN ? ACT_SCAN : ACT_CANCEL, -1);
        return 0;
    }
    if (msg == WM_CHAR && (wp == '\t' || wp == '\r' || wp == 27)) return 0;
    if (msg == WM_SETFOCUS || msg == WM_KILLFOCUS) InvalidateRect(g_wnd, NULL, FALSE);
    return CallWindowProcW(g_edit_proc, w, msg, wp, lp);
}

static void make_fonts(void)
{
    static const struct { int px, weight; } spec[] = {{20, FW_NORMAL}, {14, FW_NORMAL}, {14, FW_BOLD}, {12, FW_NORMAL}, {30, FW_BOLD}};
    for (int i = 0; i < 5; i++) {
        if (g_fonts[i]) DeleteObject(g_fonts[i]);
        g_fonts[i] = CreateFontW(-(int)(spec[i].px * g_scale + 0.5f), 0, 0, 0, spec[i].weight, 0, 0, 0, DEFAULT_CHARSET, 0, 0,
                                 CLEARTYPE_QUALITY, 0, L"Microsoft JhengHei UI");
    }
    SendMessageW(g_edit, WM_SETFONT, (WPARAM)g_fonts[F_BODY], TRUE);
}

static void frame_colors(HWND w)
{
    BOOL dark = P.dark;
    DwmSetWindowAttribute(w, 20 /* DWMWA_USE_IMMERSIVE_DARK_MODE */, &dark, sizeof dark);
    COLORREF caption = cref(P.title);
    DwmSetWindowAttribute(w, 35 /* DWMWA_CAPTION_COLOR */, &caption, sizeof caption);
}

static HBRUSH g_edit_brush;

static LRESULT CALLBACK wndproc(HWND w, UINT msg, WPARAM wp, LPARAM lp)
{
    switch (msg) {
    case WM_PAINT: paint(w); return 0;
    case WM_ERASEBKGND: return 1;
    case WM_CTLCOLOREDIT: {
        Rgb bgc = GetFocus() == g_edit ? P.field : P.control;
        if (g_edit_brush) DeleteObject(g_edit_brush);
        g_edit_brush = CreateSolidBrush(cref(bgc));
        SetBkColor((HDC)wp, cref(bgc));
        SetTextColor((HDC)wp, cref(P.ink));
        return (LRESULT)g_edit_brush;
    }
    case WM_COMMAND:
        if ((HWND)lp == g_edit && (HIWORD(wp) == EN_SETFOCUS || HIWORD(wp) == EN_KILLFOCUS)) {
            InvalidateRect(g_edit, NULL, TRUE);
            InvalidateRect(w, NULL, FALSE);
        }
        return 0;
    case WM_MOUSEMOVE: {
        int h = hit(lp);
        if (h != g_hover) { g_hover = h; InvalidateRect(w, NULL, FALSE); }
        TRACKMOUSEEVENT t = {sizeof t, TME_LEAVE, w, 0};
        TrackMouseEvent(&t);
        return 0;
    }
    case WM_MOUSELEAVE: g_hover = -1; InvalidateRect(w, NULL, FALSE); return 0;
    case WM_LBUTTONDOWN:
        g_keyboard = 0;
        g_press = hit(lp);
        if (S.page != PAGE_FOLDER || g_press >= 0) SetFocus(w);
        InvalidateRect(w, NULL, FALSE);
        return 0;
    case WM_LBUTTONUP: {
        int h = hit(lp);
        if (h >= 0 && h == g_press) press(h);
        g_press = -1;
        return 0;
    }
    case WM_KEYDOWN:
        if (wp == VK_TAB) tab(GetKeyState(VK_SHIFT) < 0);
        else if (wp == VK_ESCAPE && S.page != PAGE_WORKING) act(S.page == PAGE_CHOOSE ? ACT_BACK : ACT_CLOSE, -1);
        else if ((wp == VK_RETURN || wp == VK_SPACE) && g_focus >= 0) press(g_focus);
        else if (wp == VK_RETURN) primary();
        else if ((wp == VK_UP || wp == VK_DOWN) && S.page == PAGE_CHOOSE) {
            int at = g_focus >= 0 && g_focus < g_rows ? g_focus : (wp == VK_UP ? g_rows : -1);
            do at += wp == VK_UP ? -1 : 1;
            while (at >= 0 && at < g_rows && !installable(g_row_game[at]));
            if (at >= 0 && at < g_rows) { g_focus = at; g_keyboard = 1; InvalidateRect(w, NULL, FALSE); }
        }
        return 0;
    case WM_STEP: InvalidateRect(w, NULL, FALSE); return 0;
    case WM_FINISHED: go(PAGE_DONE); return 0;
    case WM_CLOSE:
        if (S.page != PAGE_WORKING) DestroyWindow(w);
        return 0;
    case WM_DPICHANGED: {
        g_scale = HIWORD(wp) / 96.0f;
        make_fonts();
        RECT *r = (RECT *)lp;
        SetWindowPos(w, NULL, r->left, r->top, r->right - r->left, r->bottom - r->top, SWP_NOZORDER);
        place_edit();
        InvalidateRect(w, NULL, FALSE);
        return 0;
    }
    case WM_SETTINGCHANGE:
        load_palette();
        frame_colors(w);
        InvalidateRect(w, NULL, FALSE);
        InvalidateRect(g_edit, NULL, TRUE);
        break;
    case WM_DESTROY: PostQuitMessage(0); return 0;
    }
    return DefWindowProcW(w, msg, wp, lp);
}

/* The window icon: the accent tile with 三, corner radius a fifth of the side, like CDY_BOPOMOFO's 注. */
static HICON tile_icon(int px)
{
    GpBitmap *b;
    GdipCreateBitmapFromScan0(px, px, 0, PixelFormat32bppARGB, NULL, &b);
    GdipGetImageGraphicsContext((GpImage *)b, &g_gp);
    GdipSetSmoothingMode(g_gp, SmoothingModeAntiAlias);
    GdipGraphicsClear(g_gp, 0);
    fill_at((Box){0, 0, (float)px, (float)px}, px / 5.0f, argb(P.accent, 1), 1);
    GpFontFamily *fam;
    GpFont *font;
    GpSolidFill *ink;
    GpStringFormat *fmt;
    GdipCreateFontFamilyFromName(L"Microsoft JhengHei UI", NULL, &fam);
    GdipCreateFont(fam, px * 0.6875f, FontStyleBold, UnitPixel, &font);
    GdipCreateSolidFill(argb(P.on_accent, 1), &ink);
    GdipCreateStringFormat(0, 0, &fmt);
    GdipSetStringFormatAlign(fmt, StringAlignmentCenter);
    GdipSetStringFormatLineAlign(fmt, StringAlignmentCenter);
    GdipSetTextRenderingHint(g_gp, TextRenderingHintAntiAliasGridFit);
    RectF r = {0, px * 0.04f, (float)px, (float)px};
    GdipDrawString(g_gp, L"三", 1, font, &r, fmt, (GpBrush *)ink);
    GdipDeleteGraphics(g_gp);
    HICON icon;
    GdipCreateHICONFromBitmap(b, &icon);
    GdipDeleteStringFormat(fmt);
    GdipDeleteBrush((GpBrush *)ink);
    GdipDeleteFont(font);
    GdipDeleteFontFamily(fam);
    GdipDisposeImage((GpImage *)b);
    return icon;
}

static void default_path(wchar_t *out)
{
    wchar_t steam[MAX_PATH] = L"C:\\Program Files (x86)\\Steam";
    DWORD n = sizeof steam;
    RegGetValueW(HKEY_CURRENT_USER, L"Software\\Valve\\Steam", L"SteamPath", RRF_RT_REG_SZ, NULL, steam, &n);
    for (wchar_t *p = steam; *p; p++) if (*p == L'/') *p = L'\\';
    _snwprintf(out, MAX_PATH, L"%s\\steamapps\\common", steam);
}

int WINAPI wWinMain(HINSTANCE inst, HINSTANCE prev, PWSTR cmd, int show)
{
    (void)prev, (void)cmd;
    SetProcessDpiAwarenessContext(DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2);
    CoInitializeEx(NULL, COINIT_APARTMENTTHREADED);
    GdiplusStartupInput gin = {1, NULL, FALSE, FALSE};
    ULONG_PTR gtoken;
    GdiplusStartup(&gtoken, &gin, NULL);
    GetModuleFileNameW(NULL, g_self, MAX_PATH);
    if (!load_payload()) {
        MessageBoxW(NULL, L"安裝程式的資料不完整，請重新下載。", L"三國志中文化", MB_ICONERROR);
        return 1;
    }
    load_palette();
    WNDCLASSW wc = {CS_HREDRAW | CS_VREDRAW, wndproc, 0, 0, inst, NULL, LoadCursorW(NULL, IDC_ARROW), NULL, NULL, L"sangotw_setup"};
    RegisterClassW(&wc);
    DWORD style = WS_OVERLAPPED | WS_CAPTION | WS_SYSMENU | WS_MINIMIZEBOX;
    g_wnd = CreateWindowExW(0, wc.lpszClassName, L"《三國志中文化》(CDY_SANGOTW) 安裝", style, CW_USEDEFAULT, CW_USEDEFAULT, 100, 100,
                            NULL, NULL, inst, NULL);
    UINT dpi = GetDpiForWindow(g_wnd);
    g_scale = dpi / 96.0f;
    frame_colors(g_wnd);
    SendMessageW(g_wnd, WM_SETICON, ICON_BIG, (LPARAM)tile_icon(MulDiv(32, dpi, 96)));
    SendMessageW(g_wnd, WM_SETICON, ICON_SMALL, (LPARAM)tile_icon(MulDiv(16, dpi, 96)));
    RECT r = {0, 0, (LONG)(W * g_scale), (LONG)(H * g_scale)};
    AdjustWindowRectExForDpi(&r, style, FALSE, 0, dpi);
    int ww = r.right - r.left, wh = r.bottom - r.top;
    SetWindowPos(g_wnd, NULL, (GetSystemMetrics(SM_CXSCREEN) - ww) / 2, (GetSystemMetrics(SM_CYSCREEN) - wh) / 2, ww, wh, SWP_NOZORDER);

    wchar_t path[MAX_PATH];
    default_path(path);
    g_edit = CreateWindowExW(0, L"EDIT", path, WS_CHILD | ES_AUTOHSCROLL, 0, 0, 10, 10, g_wnd, NULL, inst, NULL);
    g_edit_proc = (WNDPROC)SetWindowLongPtrW(g_edit, GWLP_WNDPROC, (LONG_PTR)edit_proc);
    make_fonts();
    go(PAGE_FOLDER);
    SendMessageW(g_edit, EM_SETSEL, 0, -1);
    ShowWindow(g_wnd, show);
    MSG m;
    while (GetMessageW(&m, NULL, 0, 0) > 0) { TranslateMessage(&m); DispatchMessageW(&m); }
    GdiplusShutdown(gtoken);
    return 0;
}
