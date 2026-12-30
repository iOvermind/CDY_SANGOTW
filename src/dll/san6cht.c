/* san6cht: proxy winmm.dll for the Steam San6WPK.exe (三國志Ⅵ with PK); built with GAME_EXE for San3.exe
 * (三國志Ⅲ) as san3cht.
 *
 * The exe is wrapped in SteamStub, so it is never modified on disk. Windows loads this DLL from the
 * game folder in place of the system winmm.dll; it forwards the winmm functions and patches the exe's
 * import table so the GDI/USER text functions come here first.
 *
 * One encoding inside, translation at the Windows boundary (docs/adr/0002): every byte string inside
 * the game is Shift-JIS plus the 字碼表 of san6cht.tbl (codec.c). Text leaving the game through an A
 * function is decoded to UTF-16 and handed to the W function; text coming back through an A function
 * is encoded into the inside encoding. Messages to a window whose procedure is the game's own (MFC
 * subclasses) pass untouched: the game reads its own encoding, and its procedure hands the message on
 * through CallWindowProcA or DefWindowProcA, where it is translated.
 *
 * Spike extras: san6cht.log records fonts, text calls and the window text paths, and san6_dump.bin
 * is the exe image after SteamStub has decrypted it (for static analysis), written only when
 * result\want_dump exists, so a player's machine never gets one. */
#define _WIN32_WINNT 0x0501
#define _WIN32_IE 0x0600
/* The game this build serves (build.sh passes San3's): its exe, and the name of the patch's files
 * (<TAG>.tbl, <TAG>.ini, result\<TAG>.log, and the folder <TAG>\ of replaced data files and fonts). */
#ifndef GAME_EXE
#define GAME_EXE "San6WPK.exe"
#define TAG "san6cht"
#define DUMP "san6_dump.bin"
#define SAN6 1
#endif
#if defined(SAN4) || defined(SAN5) || defined(SAN6)
#define VIEW /* the picture enlarged and filtered from the 畫面 menu */
#include "filter.h"
#endif
#ifdef SAN3
#define WHOLE /* every window of the game's enlarged, its dialogs and Windows' controls with it (whole.c) */
#endif
#ifdef SAN6
#define VIEW_PANE /* what is enlarged is the map pane inside the frame, which keeps its size */
#endif
#include <windows.h>
#include <commctrl.h>
#include <shlobj.h>
#include <mmsystem.h>
#include <digitalv.h>
#include <stdio.h>
#include <stdarg.h>
#include <stddef.h>
#include <string.h>
#include <wchar.h>
#include <imm.h>
#include "codec.h"

#define WTAG_(s) L##s
#define WTAG(s) WTAG_(s)

/* ---- paths, log ---------------------------------------------------------------------------- */

static wchar_t g_dir[MAX_PATH];
static CRITICAL_SECTION g_lock;
static FILE *g_log;
static LONG g_text_calls, g_ui_calls, g_missing_logs;
static wchar_t g_face[LF_FACESIZE] = L"MingLiU", g_face_prop[LF_FACESIZE] = L"PMingLiU";
static wchar_t g_ui_face[LF_FACESIZE]; /* Windows' message font, which games take as their "system" one */
static int g_line_pct = 100;

static void slog(const char *fmt, ...) {
    if (!g_log) return;
    EnterCriticalSection(&g_lock);
    va_list ap;
    va_start(ap, fmt);
    fprintf(g_log, "[%lu] ", GetTickCount());
    vfprintf(g_log, fmt, ap);
    fputc('\n', g_log);
    fflush(g_log);
    va_end(ap);
    LeaveCriticalSection(&g_lock);
}

static void hexstr(const unsigned char *s, int n, char *out, int cap) {
    int k = 0;
    for (int i = 0; i < n && k + 3 < cap; i++) k += sprintf(out + k, "%02x ", s[i]);
    out[k] = 0;
}

static void utf8(const wchar_t *w, int n, char *out, int cap) {
    int k = WideCharToMultiByte(CP_UTF8, 0, w, n, out, cap - 1, NULL, NULL);
    out[k > 0 ? k : 0] = 0;
}

static void game_path(wchar_t out[MAX_PATH], const wchar_t *fmt, ...) {
    int k = _snwprintf(out, MAX_PATH, L"%ls\\", g_dir);
    va_list ap;
    va_start(ap, fmt);
    if (k > 0 && k < MAX_PATH) _vsnwprintf(out + k, MAX_PATH - k, fmt, ap);
    va_end(ap);
    out[MAX_PATH - 1] = 0;
}

static int ini_int(const wchar_t *section, const wchar_t *key, int fallback) {
    wchar_t path[MAX_PATH];
    game_path(path, WTAG(TAG) L".ini");
    return (int)GetPrivateProfileIntW(section, key, fallback, path);
}

static void ini_save_view(const wchar_t *key, int v) {
    wchar_t path[MAX_PATH], t[16];
    game_path(path, WTAG(TAG) L".ini");
    _snwprintf(t, 16, L"%d", v);
    WritePrivateProfileStringW(L"view", key, t, path);
}

static void ini_face(const wchar_t *key, wchar_t face[LF_FACESIZE]) {
    wchar_t path[MAX_PATH], raw[LF_FACESIZE * 3];
    char bytes[LF_FACESIZE * 6];
    game_path(path, WTAG(TAG) L".ini");
    if (GetPrivateProfileStringW(L"font", key, L"", raw, LF_FACESIZE * 3, path) &&
        WideCharToMultiByte(CP_ACP, 0, raw, -1, bytes, sizeof bytes, NULL, NULL))
        MultiByteToWideChar(CP_UTF8, 0, bytes, -1, face, LF_FACESIZE);
}

/* ---- the inside encoding -------------------------------------------------------------------- */

int cp932_decode(const unsigned char *s, int n, u16 *out, int cap) {
    return MultiByteToWideChar(932, 0, (const char *)s, n, (wchar_t *)out, cap);
}

int cp932_encode(u16 c, unsigned char out[2]) {
    wchar_t w = c;
    BOOL used = FALSE;
    int n = WideCharToMultiByte(932, WC_NO_BEST_FIT_CHARS, &w, 1, (char *)out, 2, NULL, &used);
    return used ? 0 : n;
}

static int decode(const unsigned char *s, int n, wchar_t *out, int cap, const INT *dx_in, INT *dx_out) {
    return codec_decode(s, n, (u16 *)out, cap, dx_in, dx_out);
}

static void load_table(void) {
    wchar_t path[MAX_PATH];
    game_path(path, WTAG(TAG) L".tbl");
    FILE *f = _wfopen(path, L"rb");
    if (!f) { slog("no code table " TAG ".tbl in the game folder"); return; }
    char line[256];
    int n = 0;
    while (fgets(line, sizeof line, f)) {
        unsigned code;
        char *eq = strchr(line, '=');
        if (!eq || sscanf(line, "%x", &code) != 1 || code > 0xffff) continue;
        wchar_t w[4];
        int len = MultiByteToWideChar(CP_UTF8, 0, eq + 1, -1, w, 4);
        if (len < 2) continue;
        unsigned cp = w[0];
        if (cp >= 0xd800 && cp < 0xdc00) cp = 0x10000 + ((cp - 0xd800) << 10) + (w[1] - 0xdc00);
        codec_add(code, cp);
        n++;
    }
    fclose(f);
    slog("code table: %d entries", n);
}

/* Game bytes as a NUL-terminated UTF-16 string, on the stack when short. */
typedef struct { wchar_t *p; int n; wchar_t small[256]; } Wide;

static wchar_t *widen(Wide *w, const char *s, int n) {
    if (n < 0) n = lstrlenA(s);
    int cap = n + 3;
    w->p = cap <= 256 ? w->small : HeapAlloc(GetProcessHeap(), 0, cap * sizeof(wchar_t));
    w->n = decode((const unsigned char *)s, n, w->p, cap, NULL, NULL);
    w->p[w->n] = 0;
    return w->p;
}

static void wfree(Wide *w) {
    if (w->p != w->small) HeapFree(GetProcessHeap(), 0, w->p);
}

/* UTF-16 into a game buffer of cap bytes (NUL included); returns bytes without the NUL. */
static int narrow(const wchar_t *w, int n, char *out, int cap, const char *fn) {
    if (!out || cap <= 0) return 0;
    unsigned missing;
    int k = codec_encode((const u16 *)w, n, (unsigned char *)out, cap - 1, &missing);
    out[k] = 0;
    if (missing && InterlockedIncrement(&g_missing_logs) <= 100)
        slog("%s: no inside code for U+%04X, wrote fallback", fn, missing);
    return k;
}

static int narrow_len(const wchar_t *w, int n) { return codec_encode((const u16 *)w, n, NULL, 0, NULL); }

/* UTF-16 in the system code page, for an ANSI window procedure that must see the text. */
static char *to_acp(const wchar_t *w) {
    int n = WideCharToMultiByte(CP_ACP, 0, w, -1, NULL, 0, NULL, NULL);
    char *a = HeapAlloc(GetProcessHeap(), 0, n > 0 ? n : 1);
    if (WideCharToMultiByte(CP_ACP, 0, w, -1, a, n, NULL, NULL) <= 0) a[0] = 0;
    return a;
}

/* ---- logs ----------------------------------------------------------------------------------- */

static void log_text(const char *fn, const char *s, int n) {
    LONG c = InterlockedIncrement(&g_text_calls);
    if (c > 2000 && c % 1000) return;
    if (n < 0) n = (int)strlen(s);
    wchar_t w[512];
    char hex[400], u[1024];
    int k = decode((const unsigned char *)s, n > 256 ? 256 : n, w, 512, NULL, NULL);
    hexstr((const unsigned char *)s, n > 64 ? 64 : n, hex, sizeof hex);
    utf8(w, k, u, sizeof u);
    slog("#%ld %s len=%d [%s] %s", c, fn, n, hex, u);
}

/* One line per window text call: function, message, target class, how the text went. */
static void log_ui(const char *fn, UINT msg, HWND h, const char *path, const wchar_t *w, int n) {
    LONG c = InterlockedIncrement(&g_ui_calls);
    if (c > 2000 && c % 1000) return;
    char cls[64] = "", u[512] = "";
    if (h) GetClassNameA(h, cls, sizeof cls);
    if (w) utf8(w, n < 0 ? -1 : (n > 120 ? 120 : n), u, sizeof u);
    slog("ui#%ld %s msg=%04x hwnd=%p class=%s unicode=%d path=%s %s", c, fn, msg, (void *)h, cls,
         h ? IsWindowUnicode(h) : -1, path, u);
}

/* ---- image dump ----------------------------------------------------------------------------- */

static LONG g_dumped;

static void dump_image(void) {
    if (InterlockedExchange(&g_dumped, 1)) return;
    unsigned char *base = (unsigned char *)GetModuleHandleA(NULL);
    IMAGE_NT_HEADERS *nt = (IMAGE_NT_HEADERS *)(base + ((IMAGE_DOS_HEADER *)base)->e_lfanew);
    SIZE_T size = nt->OptionalHeader.SizeOfImage;
    wchar_t path[MAX_PATH];
    /* Only on a developer's machine: a player's game folder never holds result\want_dump. */
    game_path(path, L"result\\want_dump");
    if (GetFileAttributesW(path) == INVALID_FILE_ATTRIBUTES) return;
    game_path(path, L"result\\" WTAG(DUMP));
    FILE *f = _wfopen(path, L"wb");
    if (!f) return;
    static unsigned char zero[4096];
    for (SIZE_T off = 0; off < size; off += 4096) {
        MEMORY_BASIC_INFORMATION mi;
        int ok = VirtualQuery(base + off, &mi, sizeof mi) && mi.State == MEM_COMMIT &&
                 !(mi.Protect & (PAGE_NOACCESS | PAGE_GUARD));
        fwrite(ok ? base + off : zero, 1, 4096, f);
    }
    fclose(f);
    slog("dumped image base=%p size=%lu to result\\" DUMP, base, (unsigned long)size);
}

/* ---- exe strings ---------------------------------------------------------------------------- */

/* jn, jh: the original string's length and digest (digest.h); the DLL carries no original text. */
typedef struct { DWORD rva; int slot, jn; unsigned long jh; const char *tc; } ExeString;
typedef struct { DWORD rva; int first, n, jn; unsigned long jh; const char *tc; char *buf; } ExeReloc;
typedef struct { DWORD rva; int n; const char *jp, *tc; } CodePatch;
typedef struct { const char *tc; int jp; } ChoiceLabel; /* San6: a button label and its Japanese length */
/* A copy the compiler inlined with the original's length (tools/san3_copies.py): the DLL replaces the
 * region start..end with a jump to a stub that copies tc to the destination, runs the block's kept
 * instructions and jumps to resume. reg: pushad slot of the register holding the destination (plus disp),
 * or -1 for the buffer at rva disp. lo..hi: the buffer's bytes when known; a copy never passes hi. */
typedef struct {
    DWORD start, end, resume;
    int reg;
    LONG disp;
    DWORD lo, hi;
    int nkeep;
    const char *keep;
    unsigned long orig; /* digest of the original bytes start..end */
    const char *tc;
} CopySite;
#include "digest.h"
#include "exe_tc.h"
#define NEXESTR (sizeof g_exe_strings / sizeof g_exe_strings[0])

static HMODULE g_self, g_exe;
static unsigned char *g_self_end, *g_exe_end;

/* The original string: jn bytes with digest jh, then a NUL. */
static int is_original(const char *p, int jn, unsigned long jh) { return !p[jn] && fnv1a(p, jn) == jh; }

/* Overwrite each string of tools/data/exe_tc.tsv whose bytes are still the original. Idempotent. */
static void patch_strings(const char *when) {
    int done = 0, already = 0, bad = 0;
    for (unsigned i = 0; i < NEXESTR; i++) {
        const ExeString *e = &g_exe_strings[i];
        if (!e->tc) continue; /* the {0} of a table with no strings */
        char *p = (char *)g_exe + e->rva;
        MEMORY_BASIC_INFORMATION mi;
        if (!VirtualQuery(p, &mi, sizeof mi) || mi.State != MEM_COMMIT || (mi.Protect & (PAGE_NOACCESS | PAGE_GUARD))) {
            bad++;
            continue;
        }
        size_t tl = strlen(e->tc);
        if (!memcmp(p, e->tc, tl + 1)) { already++; continue; }
        if (!is_original(p, e->jn, e->jh)) {
            if (bad++ < 5) slog("exe string %06lx: bytes differ, skipped", (unsigned long)e->rva);
            continue;
        }
        DWORD old;
        VirtualProtect(p, e->slot, PAGE_READWRITE, &old);
        memset(p, 0, e->slot);
        memcpy(p, e->tc, tl);
        VirtualProtect(p, e->slot, old, &old);
        done++;
    }
    slog("exe strings (%s): %d patched, %d already, %d skipped of %u", when, done, already, bad, (unsigned)NEXESTR);
}

static int readable(const void *p, SIZE_T n) {
    MEMORY_BASIC_INFORMATION mi;
    return VirtualQuery(p, &mi, sizeof mi) && mi.State == MEM_COMMIT && !(mi.Protect & (PAGE_NOACCESS | PAGE_GUARD)) &&
           (const unsigned char *)p + n <= (const unsigned char *)mi.BaseAddress + mi.RegionSize;
}

#ifdef COPY_SITES
/* Called by a copy stub: tc to dst, cut at a character boundary where it would pass the buffer's end. */
static void __cdecl copy_site(char *dst, const CopySite *c) {
    size_t n = strlen(c->tc);
    unsigned char *lo = g_exe ? (unsigned char *)g_exe + c->lo : NULL, *hi = lo + (c->hi - c->lo);
    if (c->hi && (unsigned char *)dst >= lo && (unsigned char *)dst < hi && n >= (size_t)(hi - (unsigned char *)dst)) {
        size_t room = hi - (unsigned char *)dst - 1, k = 0;
        while (k < n) {
            size_t step = ((unsigned char)c->tc[k] >= 0x80 && !((unsigned char)c->tc[k] >= 0xA1 && (unsigned char)c->tc[k] <= 0xDF)) ? 2 : 1;
            if (k + step > room) break;
            k += step;
        }
        static int logs;
        if (logs++ < 10) slog("copy site %06lx: %u bytes cut to %u at the buffer's end", (unsigned long)c->start, (unsigned)n, (unsigned)k);
        n = k;
    }
    memcpy(dst, c->tc, n);
    dst[n] = 0;
}

static LONG g_copies_done;

/* Replace every copy site once all of them still read their original bytes (some jump into each other's
 * shared stores, so they go together), after SteamStub has decrypted .text. Idempotent. */
static void patch_copies(const char *when) {
    if (g_copies_done || !NCOPYSITES) return;
    EnterCriticalSection(&g_lock);
    unsigned i, differ = 0, ours = 0;
    for (i = 0; i < NCOPYSITES; i++) {
        const CopySite *c = &g_copy_sites[i];
        unsigned char *p = (unsigned char *)g_exe + c->start;
        if (!readable(p, c->end - c->start)) { differ++; continue; }
        if (fnv1a(p, c->end - c->start) != c->orig) {
            if (*p == 0xE9) ours++;
            else differ++;
        }
    }
    static int logs;
    if (differ || ours) {
        if (logs++ < 3) slog("copy sites (%s): %u differ, %u already ours of %u", when, differ, ours, (unsigned)NCOPYSITES);
        if (ours == NCOPYSITES) InterlockedExchange(&g_copies_done, 1);
        LeaveCriticalSection(&g_lock);
        return;
    }
    unsigned char *code = VirtualAlloc(NULL, NCOPYSITES * 96, MEM_COMMIT | MEM_RESERVE, PAGE_EXECUTE_READWRITE), *q = code;
    if (!code) { slog("copy sites: VirtualAlloc failed"); LeaveCriticalSection(&g_lock); return; }
    for (i = 0; i < NCOPYSITES; i++) {
        const CopySite *c = &g_copy_sites[i];
        unsigned char *stub = q, *p = (unsigned char *)g_exe + c->start;
        *q++ = 0x60;                                              /* pushad */
        *q++ = 0x9C;                                              /* pushfd */
        if (c->reg < 0) {
            *q++ = 0xB8; *(DWORD *)q = (DWORD)(ULONG_PTR)g_exe + c->disp; q += 4;  /* mov eax, buffer */
        } else {
            *q++ = 0x8B; *q++ = 0x44; *q++ = 0x24; *q++ = (unsigned char)(4 + 4 * c->reg); /* mov eax, [esp+slot] */
            *q++ = 0x05; *(LONG *)q = c->disp; q += 4;            /* add eax, disp */
        }
        *q++ = 0x68; *(DWORD *)q = (DWORD)(ULONG_PTR)c; q += 4;  /* push site */
        *q++ = 0x50;                                              /* push eax */
        *q++ = 0xB8; *(DWORD *)q = (DWORD)(ULONG_PTR)copy_site; q += 4; /* mov eax, copy_site */
        *q++ = 0xFF; *q++ = 0xD0;                                 /* call eax */
        *q++ = 0x83; *q++ = 0xC4; *q++ = 0x08;                    /* add esp, 8 */
        *q++ = 0x9D;                                              /* popfd */
        *q++ = 0x61;                                              /* popad */
        memcpy(q, c->keep, c->nkeep); q += c->nkeep;              /* the block's other instructions */
        *q++ = 0xE9; *(LONG *)q = (LONG)(((unsigned char *)g_exe + c->resume) - (q + 4)); q += 4; /* jmp resume */
        DWORD old, n = c->end - c->start;
        VirtualProtect(p, n, PAGE_EXECUTE_READWRITE, &old);
        p[0] = 0xE9;
        *(LONG *)(p + 1) = (LONG)(stub - (p + 5));
        memset(p + 5, 0xCC, n - 5);
        VirtualProtect(p, n, old, &old);
    }
    FlushInstructionCache(GetCurrentProcess(), NULL, 0);
    InterlockedExchange(&g_copies_done, 1);
    slog("copy sites (%s): %u replaced, stubs %u bytes", when, (unsigned)NCOPYSITES, (unsigned)(q - code));
    LeaveCriticalSection(&g_lock);
}
#else
static void patch_copies(const char *when) { (void)when; }
#endif

#ifdef CODE_PATCHES
/* Bytes of .text rewritten once SteamStub has decrypted it: each only where the code still reads jp (San4,
 * San5 and San6: the message buffer's size). exe_tc.h holds {rva, length, jp bytes, tc bytes}. */
static LONG g_code_done;
static void patch_code(const char *when) {
    if (g_code_done) return;
    int done = 0, already = 0, pending = 0;
    for (unsigned i = 0; i < NCODEPATCHES; i++) {
        const CodePatch *c = &g_code_patches[i];
        unsigned char *p = (unsigned char *)g_exe + c->rva;
        if (!readable(p, c->n)) { pending++; continue; }
        if (!memcmp(p, c->tc, c->n)) { already++; continue; }
        if (memcmp(p, c->jp, c->n)) { pending++; continue; }
        DWORD old;
        VirtualProtect(p, c->n, PAGE_EXECUTE_READWRITE, &old);
        memcpy(p, c->tc, c->n);
        VirtualProtect(p, c->n, old, &old);
        done++;
    }
    if (done) FlushInstructionCache(GetCurrentProcess(), NULL, 0);
    if (done || already == (int)NCODEPATCHES)
        slog("code patches (%s): %d done, %d already, %d pending of %u", when, done, already, pending, (unsigned)NCODEPATCHES);
    if (!pending) InterlockedExchange(&g_code_done, 1);
}
#else
static const LONG g_code_done = 1;
static void patch_code(const char *when) { (void)when; }
#endif

static LONG g_relocs_done;

/* Point every verified reference of a relocated string (tools/data/exe_refs.tsv) at the DLL's copy of
 * its translation. A site is rewritten only while it still holds the original VA and the original
 * string is still there; code sites hold other bytes until SteamStub has decrypted .text, so this runs
 * again from later hooks until every site is done. Idempotent. */
static void patch_relocs(const char *when) {
    patch_copies(when);
    patch_code(when);
    if (g_relocs_done || !NEXERELOC) return;
    EnterCriticalSection(&g_lock);
    int done = 0, already = 0, pending = 0;
    for (unsigned i = 0; i < NEXERELOC; i++) {
        ExeReloc *r = &g_exe_relocs[i];
        DWORD va = (DWORD)(ULONG_PTR)g_exe + r->rva;
        size_t jl = r->jn, tl = strlen(r->tc);
        if (!readable((void *)(ULONG_PTR)va, jl + 1) || !is_original((const char *)(ULONG_PTR)va, r->jn, r->jh)) {
            if (pending++ < 5) slog("relocated string %06lx: original bytes differ, skipped", (unsigned long)r->rva);
            continue;
        }
        if (!r->buf) { /* writable, and never shorter than the original in case the game writes into it */
            r->buf = HeapAlloc(GetProcessHeap(), HEAP_ZERO_MEMORY, (tl > jl ? tl : jl) + 4);
            if (!r->buf) continue;
            memcpy(r->buf, r->tc, tl);
        }
        DWORD to = (DWORD)(ULONG_PTR)r->buf;
        for (int k = 0; k < r->n; k++) {
            DWORD *site = (DWORD *)((unsigned char *)g_exe + g_exe_sites[r->first + k]);
            if (!readable(site, 4)) { pending++; continue; }
            if (*site == to) { already++; continue; }
            if (*site != va) { pending++; continue; }
            DWORD old;
            VirtualProtect(site, 4, PAGE_EXECUTE_READWRITE, &old);
            *site = to;
            VirtualProtect(site, 4, old, &old);
            done++;
        }
    }
    if (done) FlushInstructionCache(GetCurrentProcess(), NULL, 0);
    static int logs;
    if (done || logs++ < 3)
        slog("exe references (%s): %d rewritten, %d already, %d pending of %u strings", when, done, already, pending,
             (unsigned)NEXERELOC);
    if (!pending) InterlockedExchange(&g_relocs_done, 1);
    LeaveCriticalSection(&g_lock);
}


/* ---- fonts ---------------------------------------------------------------------------------- */

/* Line advance of the font the game asked for, per substituted font: multi-line DrawTextA keeps the
 * game's line spacing whatever the substituted face measures. */
static struct { HFONT f; int advance; TEXTMETRICA tm; } g_fonts[256];
static LONG g_nfonts;

static int game_advance(HFONT f) {
    for (int i = 0; i < 256; i++)
        if (g_fonts[i].f == f) return g_fonts[i].advance;
    return 0;
}

/* The metrics of the font the game asked for, in place of the substituted one's; NULL if f is not one. */
static const TEXTMETRICA *game_metrics(HFONT f) {
    for (int i = 0; i < 256; i++)
        if (g_fonts[i].f == f && g_fonts[i].tm.tmHeight) return &g_fonts[i].tm;
    return NULL;
}

static int japanese_face(const wchar_t *face) {
    static const wchar_t *const ascii[] = {L"MS Mincho", L"MS Gothic", L"MS PMincho", L"MS PGothic", L"MS UI Gothic"};
    for (const wchar_t *c = face; *c; c++)
        if (*c >= 0x80) return 1;
    for (unsigned i = 0; i < sizeof ascii / sizeof ascii[0]; i++)
        if (!lstrcmpiW(face, ascii[i])) return 1;
    return 0;
}

/* P faces and UI Gothic are proportional, the rest fixed; an explicit pitch wins. */
static int proportional(const LOGFONTA *a, const wchar_t *face) {
    if ((a->lfPitchAndFamily & 3) == FIXED_PITCH) return 0;
    if ((a->lfPitchAndFamily & 3) == VARIABLE_PITCH) return 1;
    return wcsstr(face, L"\xff30") || wcsstr(face, L"MS P") || wcsstr(face, L"UI Gothic");
}

static HFONT make_font(const LOGFONTA *a) {
    LOGFONTW w = {0};
    w.lfHeight = a->lfHeight; w.lfWidth = a->lfWidth; w.lfEscapement = a->lfEscapement;
    w.lfOrientation = a->lfOrientation; w.lfWeight = a->lfWeight; w.lfItalic = a->lfItalic;
    w.lfUnderline = a->lfUnderline; w.lfStrikeOut = a->lfStrikeOut;
    w.lfOutPrecision = a->lfOutPrecision; w.lfClipPrecision = a->lfClipPrecision;
    w.lfQuality = a->lfQuality; w.lfPitchAndFamily = a->lfPitchAndFamily;
    wchar_t orig[LF_FACESIZE];
    orig[decode((const unsigned char *)a->lfFaceName, lstrlenA(a->lfFaceName), orig, LF_FACESIZE, NULL, NULL)] = 0;
    /* Japanese face requests (any CJK charset, or a Japanese face name under the default charset)
       get the configured face of the same pitch; symbol fonts and Western faces stay. */
    BYTE cs = a->lfCharSet;
    int cjk = cs == SHIFTJIS_CHARSET || cs == CHINESEBIG5_CHARSET || cs == GB2312_CHARSET || cs == HANGEUL_CHARSET;
    int ui = g_ui_face[0] && !lstrcmpiW(orig, g_ui_face); /* on Japanese Windows MS UI Gothic, so substituted */
    int sub = cs != SYMBOL_CHARSET && (cjk || japanese_face(orig) || ui);
    /* Windows' UI font becomes the fixed face: its Chinese is the same, and its figures keep a gap at each side,
       where the proportional face's 0 fills its width and runs into the next at 150% (San6's info panel). */
#ifdef SAN6
    int prop = !ui && proportional(a, orig);
#else
    int prop = ui || proportional(a, orig);
#endif
    w.lfCharSet = sub ? CHINESEBIG5_CHARSET : cs;
    lstrcpynW(w.lfFaceName, sub ? (prop ? g_face_prop : g_face) : orig, LF_FACESIZE);
    char face[LF_FACESIZE * 3], to[LF_FACESIZE * 3];
    utf8(orig, -1, face, sizeof face);
    utf8(w.lfFaceName, -1, to, sizeof to);
    slog("font h=%ld w=%ld weight=%ld charset=%d pitch=%d face=%s -> %s", a->lfHeight, a->lfWidth, a->lfWeight,
         a->lfCharSet, a->lfPitchAndFamily, face, to);
    dump_image();
    patch_relocs("font");
    HFONT f = CreateFontIndirectW(&w);
    if (sub && f) {
        HFONT game = CreateFontIndirectA(a); /* the real gdi32 one: only the exe's imports are hooked */
        HDC dc = CreateCompatibleDC(NULL);
        HGDIOBJ prev = SelectObject(dc, game);
        TEXTMETRICA tm;
        int adv = GetTextMetricsA(dc, &tm) ? tm.tmHeight + tm.tmExternalLeading : 0;
        SelectObject(dc, prev);
        DeleteDC(dc);
        DeleteObject(game);
        LONG i = InterlockedIncrement(&g_nfonts) - 1;
        g_fonts[i % 256].advance = adv;
        g_fonts[i % 256].tm = adv ? tm : (TEXTMETRICA){0};
        g_fonts[i % 256].f = f;
    }
    return f;
}

static HFONT WINAPI hk_CreateFontIndirectA(const LOGFONTA *lf) { return make_font(lf); }

static HFONT WINAPI hk_CreateFontA(int h, int w, int esc, int ori, int weight, DWORD it, DWORD un, DWORD so,
                                   DWORD cs, DWORD op, DWORD cp, DWORD q, DWORD pf, LPCSTR face) {
    LOGFONTA lf = {h, w, esc, ori, weight, (BYTE)it, (BYTE)un, (BYTE)so, (BYTE)cs, (BYTE)op, (BYTE)cp, (BYTE)q, (BYTE)pf};
    if (face) lstrcpynA(lf.lfFaceName, face, LF_FACESIZE);
    return make_font(&lf);
}

/* Fonts in <game>\san6cht\fonts are usable by face name without installing them. */
static void load_private_fonts(void) {
    static const wchar_t *const kinds[] = {L"*.ttf", L"*.otf", L"*.ttc"};
    for (unsigned k = 0; k < 3; k++) {
        wchar_t pattern[MAX_PATH];
        game_path(pattern, WTAG(TAG) L"\\fonts\\%ls", kinds[k]);
        WIN32_FIND_DATAW fd;
        HANDLE h = FindFirstFileW(pattern, &fd);
        if (h == INVALID_HANDLE_VALUE) continue;
        do {
            wchar_t path[MAX_PATH];
            char name[MAX_PATH * 3];
            game_path(path, WTAG(TAG) L"\\fonts\\%ls", fd.cFileName);
            utf8(fd.cFileName, -1, name, sizeof name);
            slog("private font %s: %d faces", name, AddFontResourceExW(path, FR_PRIVATE, NULL));
        } while (FindNextFileW(h, &fd));
        FindClose(h);
    }
}

/* ---- drawing -------------------------------------------------------------------------------- */

#ifdef SAN6
/* The question-and-buttons popups (dialog 202, made by 0x5B5860 from 11 places: 會議, the alliance, 張松,
 * 徐庶, 夢 and 漢室 questions, ...) lay themselves out in the DC's default font, Windows' System font
 * (0x63629D): each button (the longest label's bytes + 1) x tmAveCharWidth wide and tmHeight x 4/3 high,
 * the question measured with DT_CALCRECT, the first button right at its bottom, the popup the question's
 * width and 20 a side. The System font is a bitmap font, which Windows' GDI scaling draws about 15% wider
 * than it measures: the question was cut on the right and ran into the first button. And the Chinese
 * labels, shorter than the Japanese, made the buttons about half as wide. Here their text, measured and
 * drawn, and their buttons go in the names' font (細明體 16 px, as the game's ＭＳ 明朝 16 becomes), which
 * measures as the Japanese System font the layout was made for (16 high, 8 a half-width); each button is as
 * wide as its Japanese label made it (choice_label_length); the question stands CHOICE_GAP above the first
 * button; and the question's box is never narrower than the buttons, as the longer Japanese questions
 * always were (漢室's three short lines are narrower). */
#define CHOICE_GAP 4         /* px between the question and the first button (0 in the game) */
#define CHOICE_BUTTON_W 0x80 /* the popup object's button width and height, set before the question is measured */
static unsigned char *choice_of(HWND h);

/* The popup object of the window a DC draws in, or NULL. */
static unsigned char *choice_dc(HDC dc) { return dc ? choice_of(WindowFromDC(dc)) : NULL; }

static HFONT choice_font(void) {
    static HFONT f;
    if (!f) {
        LOGFONTW lf = {0};
        lf.lfHeight = -16, lf.lfWeight = FW_NORMAL, lf.lfCharSet = CHINESEBIG5_CHARSET;
        lstrcpynW(lf.lfFaceName, g_face, LF_FACESIZE);
        f = CreateFontIndirectW(&lf);
    }
    return f;
}

static BOOL WINAPI hk_GetTextMetricsA(HDC dc, LPTEXTMETRICA tm) {
    if (!choice_dc(dc)) return GetTextMetricsA(dc, tm);
    HGDIOBJ was = SelectObject(dc, choice_font());
    BOOL ok = GetTextMetricsA(dc, tm);
    SelectObject(dc, was);
    return ok;
}
#else
static unsigned char *choice_dc(HDC dc) { (void)dc; return NULL; }
static HFONT choice_font(void) { return NULL; }
#define CHOICE_GAP 0
#define CHOICE_BUTTON_W 0
#endif

#ifdef SAN5
/* San5 copies 16 - min(tmDescent, tmExternalLeading) rows of each glyph cell it draws (0x41DE63): MS
 * Gothic says 0, MingLiU 3, which cut the feet off every Chinese glyph. The game is told the metrics of
 * the font it asked for. */
static BOOL WINAPI hk_GetTextMetricsA(HDC dc, LPTEXTMETRICA tm) {
    const TEXTMETRICA *g = game_metrics((HFONT)GetCurrentObject(dc, OBJ_FONT));
    if (!g) return GetTextMetricsA(dc, tm);
    *tm = *g;
    return TRUE;
}
#endif

#ifdef VIEW
static void note_view(HDC dc, const char *fn);
#else
#define note_view(dc, fn) ((void)0)
#endif

static BOOL WINAPI hk_TextOutA(HDC dc, int x, int y, LPCSTR s, int n) {
    wchar_t w[1024];
    log_text("TextOutA", s, n);
    note_view(dc, "TextOutA");
    return TextOutW(dc, x, y, w, decode((const unsigned char *)s, n, w, 1024, NULL, NULL));
}

static BOOL WINAPI hk_ExtTextOutA(HDC dc, int x, int y, UINT o, const RECT *r, LPCSTR s, UINT n, const INT *dx) {
    wchar_t w[1024];
    INT wdx[1024];
    log_text("ExtTextOutA", s, (int)n);
    note_view(dc, "ExtTextOutA");
    if (o & ETO_GLYPH_INDEX) return ExtTextOutA(dc, x, y, o, r, s, n, dx);
    int k = decode((const unsigned char *)s, (int)n, w, 1024, dx, wdx);
    return ExtTextOutW(dc, x, y, o, r, w, k, dx ? wdx : NULL);
}

static LONG WINAPI hk_TabbedTextOutA(HDC dc, int x, int y, LPCSTR s, int n, int nt, const INT *tabs, int org) {
    wchar_t w[1024];
    log_text("TabbedTextOutA", s, n);
    note_view(dc, "TabbedTextOutA");
    return TabbedTextOutW(dc, x, y, w, decode((const unsigned char *)s, n, w, 1024, NULL, NULL), nt, tabs, org);
}


/* Multi-line text in a substituted font, one line per game line advance, each line centred in it. */
static int draw_lines(HDC dc, const wchar_t *w, int n, LPRECT r, UINT fmt, int advance) {
    TEXTMETRICW tm;
    GetTextMetricsW(dc, &tm);
    int lines = 0, width = 0;
    UINT one = (fmt & ~(DT_VCENTER | DT_BOTTOM | DT_CALCRECT)) | DT_SINGLELINE | DT_NOCLIP;
    for (int i = 0; i <= n; lines++) {
        int j = i;
        while (j < n && w[j] != '\n') j++;
        int len = j - i - (j > i && w[j - 1] == '\r');
        RECT lr = {r->left, r->top + lines * advance + (advance - tm.tmHeight) / 2, r->right, 0};
        lr.bottom = lr.top + tm.tmHeight;
        if (fmt & DT_CALCRECT) {
            DrawTextW(dc, w + i, len, &lr, one | DT_CALCRECT);
            if (lr.right - lr.left > width) width = lr.right - lr.left;
        } else {
            DrawTextW(dc, w + i, len, &lr, one);
        }
        i = j + 1;
    }
    if (fmt & DT_CALCRECT) {
        r->right = r->left + width;
        r->bottom = r->top + lines * advance;
    }
    return lines * advance;
}

#ifdef SAN6
/* Figures go in 細明體. Windows draws San6's 9-point text at 18 px on a 150% screen, where 新細明體's 0, 2,
 * 4, 6-9 are 8 px wide with no gap at the right: right-aligned, the last figure lost its right edge. 細明體's
 * figures are 9 px with a pixel each side, and the Chinese of the two faces is the same. Text with a figure
 * and no Latin letter (any with a figure, right-aligned) goes in the fixed face, the size kept, so a dialog
 * shows one kind of figures, wherever it still fits on one line: 細明體's spaces and signs are wider, and
 * 新武將登錄's 「劇本1 (183年) : 」 would not. A dialog's statics and edits get it as their own font while
 * their text is such (fixed_face), and DrawTextA selects it for the call (上陣's number boxes and the lists
 * draw in their dialog's font). Everything else keeps the dialog's 新細明體, whose half-width letters keep
 * buttons' lines in them (a048dc1). */
static int figures(const wchar_t *w, int n, int right) {
    int digit = 0;
    for (int i = 0; i < n && w[i]; i++) {
        if (!right && ((w[i] >= 'A' && w[i] <= 'Z') || (w[i] >= 'a' && w[i] <= 'z'))) return 0;
        if (w[i] >= '0' && w[i] <= '9') digit = 1;
    }
    return digit;
}

/* 1 if w (n characters) fits width on one line in dc's font. */
static int one_line(HDC dc, const wchar_t *w, int n, int width) {
    SIZE sz;
    return !wmemchr(w, '\n', n) && GetTextExtentPoint32W(dc, w, n, &sz) && sz.cx <= width;
}

/* The twin of a font in the proportional face; NULL for any other font. */
static HFONT fixed_twin(HFONT f) {
    static struct { LOGFONTW lf; HFONT f; } twins[16];
    static int n;
    LOGFONTW lf, k = {0};
    if (!f || GetObjectW(f, sizeof lf, &lf) != sizeof lf ||
        (lstrcmpiW(lf.lfFaceName, g_face_prop) && lstrcmpiW(lf.lfFaceName, L"PMingLiU")))
        return NULL;
    memcpy(&k, &lf, offsetof(LOGFONTW, lfFaceName));
    lstrcpynW(k.lfFaceName, g_face, LF_FACESIZE);
    for (int i = 0; i < n; i++)
        if (!memcmp(&twins[i].lf, &k, sizeof k)) return twins[i].f;
    if (n == 16) return NULL;
    HFONT t = CreateFontIndirectW(&k);
    if (!t) return NULL;
    twins[n].lf = k, twins[n++].f = t;
    HDC dc = CreateCompatibleDC(NULL);
    HGDIOBJ prev = SelectObject(dc, t);
    wchar_t got[LF_FACESIZE] = L"";
    GetTextFaceW(dc, LF_FACESIZE, got);
    SelectObject(dc, prev);
    DeleteDC(dc);
    char a[LF_FACESIZE * 3];
    utf8(got, -1, a, sizeof a);
    slog("figures at h=%ld weight=%ld charset=%d in %s", k.lfHeight, k.lfWeight, k.lfCharSet, a);
    return t;
}
#else
static int figures(const wchar_t *w, int n, int right) { (void)w, (void)n, (void)right; return 0; }
static HFONT fixed_twin(HFONT f) { (void)f; return NULL; }
static int one_line(HDC dc, const wchar_t *w, int n, int width) { (void)dc, (void)w, (void)n, (void)width; return 0; }
#endif

static int WINAPI hk_DrawTextA(HDC dc, LPCSTR s, int n, LPRECT r, UINT fmt) {
    wchar_t w[2048];
    if (n < 0) n = (int)strlen(s);
    char fn[64];
    snprintf(fn, sizeof fn, "DrawTextA fmt=%x x=%ld-%ld", fmt, r ? r->left : 0, r ? r->right : 0);
    log_text(fn, s, n);
    note_view(dc, "DrawTextA");
    int k = decode((const unsigned char *)s, n, w, 2048, NULL, NULL);
    unsigned char *choice = choice_dc(dc);
    HGDIOBJ was = choice ? SelectObject(dc, choice_font()) : NULL;
    HFONT font = (HFONT)GetCurrentObject(dc, OBJ_FONT);
    HFONT twin = r && figures(w, k, fmt & DT_RIGHT) ? fixed_twin(font) : NULL;
    int advance = game_advance(font) * g_line_pct / 100;
    if (twin) {
        SelectObject(dc, twin);
        if (!one_line(dc, w, k, r->right - r->left)) SelectObject(dc, font), twin = NULL;
    }
    int h = advance > 0 && !(fmt & (DT_SINGLELINE | DT_WORDBREAK)) && wmemchr(w, '\n', k)
                ? draw_lines(dc, w, k, r, fmt, advance)
                : DrawTextW(dc, w, k, r, fmt);
    if (twin) SelectObject(dc, font);
    if (choice) {
        SelectObject(dc, was);
        if (r && (fmt & DT_CALCRECT)) { /* the question, measured once as the popup is made */
            int *button = (int *)(choice + CHOICE_BUTTON_W);
            if (r->right - r->left < button[0]) r->right = r->left + button[0];
            r->bottom += CHOICE_GAP, h += CHOICE_GAP;
            static int logs;
            if (logs++ < 50)
                slog("choice popup: question %ldx%ld with the gap, buttons %dx%d", r->right - r->left,
                     r->bottom - r->top, button[0], button[1]);
        }
    }
    return h;
}

static BOOL WINAPI hk_GetTextExtentPoint32A(HDC dc, LPCSTR s, int n, LPSIZE sz) {
    wchar_t w[1024];
    return GetTextExtentPoint32W(dc, w, decode((const unsigned char *)s, n, w, 1024, NULL, NULL), sz);
}

static BOOL WINAPI hk_GetTextExtentPointA(HDC dc, LPCSTR s, int n, LPSIZE sz) {
    wchar_t w[1024];
    return GetTextExtentPointW(dc, w, decode((const unsigned char *)s, n, w, 1024, NULL, NULL), sz);
}

static LONG g_width_logs;
static BOOL WINAPI hk_GetCharWidthA(HDC dc, UINT first, UINT last, LPINT buf) {
    if (InterlockedIncrement(&g_width_logs) <= 50) slog("GetCharWidthA %04x-%04x", first, last);
    return GetCharWidthA(dc, first, last, buf);
}

static BOOL WINAPI hk_GrayStringA(HDC dc, HBRUSH br, GRAYSTRINGPROC fn, LPARAM data, int n, int x, int y, int cx, int cy) {
    if (fn || !data) return GrayStringA(dc, br, fn, data, n, x, y, cx, cy);
    Wide w;
    widen(&w, (const char *)data, n > 0 ? n : -1);
    log_ui("GrayStringA", 0, NULL, "W", w.p, w.n);
    BOOL ok = GrayStringW(dc, br, NULL, (LPARAM)w.p, w.n, x, y, cx, cy);
    wfree(&w);
    return ok;
}

/* ---- window text ---------------------------------------------------------------------------- */

static int in_exe(const void *p) {
    return (const unsigned char *)p >= (const unsigned char *)g_exe && (const unsigned char *)p < g_exe_end;
}

static int in_self(const void *p) {
    return (const unsigned char *)p >= (const unsigned char *)g_self && (const unsigned char *)p < g_self_end;
}

#ifdef WHOLE
static WNDPROC whole_inner(HWND h, WNDPROC p);
#else
static WNDPROC whole_inner(HWND h, WNDPROC p) { (void)h; return p; }
#endif

/* The game's own procedure gets the game's bytes. */
static int game_proc(HWND h) { return in_exe((void *)whole_inner(h, (WNDPROC)GetWindowLongA(h, GWL_WNDPROC))); }

static int class_is(HWND h, const char *name) {
    char cls[64];
    return GetClassNameA(h, cls, sizeof cls) && !lstrcmpiA(cls, name);
}

/* Controls that keep their text themselves; the rest keep it in the window, where DefWindowProcW
 * can store it without the system code page. */
static int own_text(HWND h) {
    char cls[64];
    if (!GetClassNameA(h, cls, sizeof cls)) return 1;
    return !lstrcmpiA(cls, "Edit") || !lstrcmpiA(cls, "ComboBox") || !lstrcmpiA(cls, "ListBox") ||
           !lstrcmpiA(cls, "ComboLBox") || !_strnicmp(cls, "RichEdit", 8);
}

/* A static or edit of a dialog in the fixed face while its text has figures and fits on one line in it
 * (figures), else in the dialog's font; a font the game set itself stays. 1 if the fixed face. */
static int fixed_face(HWND h, const wchar_t *w) {
    int stat = class_is(h, "Static");
    if (!stat && !class_is(h, "Edit")) return 0;
    LONG st = GetWindowLongA(h, GWL_STYLE);
    int right = stat ? (st & SS_TYPEMASK) == SS_RIGHT : (st & (ES_CENTER | ES_RIGHT)) == ES_RIGHT;
    HWND p = GetParent(h);
    HFONT base = p ? (HFONT)SendMessageW(p, WM_GETFONT, 0, 0) : NULL, twin = fixed_twin(base);
    HFONT now = (HFONT)SendMessageW(h, WM_GETFONT, 0, 0), want = base;
    if (!twin || (now != base && now != twin)) return 0;
    int n = lstrlenW(w);
    RECT c;
    HDC dc;
    if (figures(w, n, right) && GetClientRect(h, &c) && (dc = GetDC(h))) {
        HGDIOBJ prev = SelectObject(dc, twin);
        if (one_line(dc, w, n, c.right)) want = twin;
        SelectObject(dc, prev);
        ReleaseDC(h, dc);
    }
    if (now != want) SendMessageW(h, WM_SETFONT, (WPARAM)want, TRUE);
    return want == twin;
}

/* An ANSI procedure saw the text in the system code page; store the full text where possible. */
static void store_wide(HWND h, const wchar_t *w) {
    if (IsWindowUnicode(h) || own_text(h)) return;
    DefWindowProcW(h, WM_SETTEXT, 0, (LPARAM)w);
    InvalidateRect(h, NULL, TRUE);
}

static BOOL set_text(const char *fn, HWND h, LPCSTR s) {
    if (!s || !h || game_proc(h)) {
        log_ui(fn, WM_SETTEXT, h, "game", NULL, 0);
        return SetWindowTextA(h, s);
    }
    Wide w;
    widen(&w, s, -1);
    BOOL ok = SetWindowTextW(h, w.p);
    store_wide(h, w.p);
    fixed_face(h, w.p);
    log_ui(fn, WM_SETTEXT, h, IsWindowUnicode(h) ? "W" : own_text(h) ? "W>acp" : "W+store", w.p, w.n);
    wfree(&w);
    return ok;
}

static BOOL WINAPI hk_SetWindowTextA(HWND h, LPCSTR s) { return set_text("SetWindowTextA", h, s); }

static BOOL WINAPI hk_SetDlgItemTextA(HWND dlg, int id, LPCSTR s) { return set_text("SetDlgItemTextA", GetDlgItem(dlg, id), s); }

static BOOL WINAPI hk_SetDlgItemInt(HWND dlg, int id, UINT v, BOOL sign) {
    BOOL ok = SetDlgItemInt(dlg, id, v, sign);
    HWND h = GetDlgItem(dlg, id);
    if (ok && h) fixed_face(h, L"0"); /* figures only */
    return ok;
}

/* The window's text as UTF-16 (caller frees): stored text when the window keeps it, else asked. */
static wchar_t *get_wide(HWND h, int *n) {
    int cap = GetWindowTextLengthW(h) * 2 + 2; /* an ANSI answer may count bytes */
    wchar_t *w = HeapAlloc(GetProcessHeap(), 0, cap * sizeof(wchar_t));
    if (!own_text(h)) *n = (int)DefWindowProcW(h, WM_GETTEXT, cap, (LPARAM)w);
    else *n = GetWindowTextW(h, w, cap);
    if (*n < 0) *n = 0;
    w[*n] = 0;
    return w;
}

static int get_text(const char *fn, HWND h, LPSTR buf, int cap) {
    int n;
    wchar_t *w = get_wide(h, &n);
    int k = narrow(w, n, buf, cap, fn);
    log_ui(fn, WM_GETTEXT, h, own_text(h) ? "ask" : "stored", w, n);
    HeapFree(GetProcessHeap(), 0, w);
    return k;
}

static int get_text_len(HWND h) {
    int n;
    wchar_t *w = get_wide(h, &n);
    int k = narrow_len(w, n);
    HeapFree(GetProcessHeap(), 0, w);
    return k;
}

static int WINAPI hk_GetWindowTextA(HWND h, LPSTR buf, int cap) { return get_text("GetWindowTextA", h, buf, cap); }

static int WINAPI hk_GetWindowTextLengthA(HWND h) { return get_text_len(h); }

static UINT WINAPI hk_GetDlgItemTextA(HWND dlg, int id, LPSTR buf, int cap) {
    return (UINT)get_text("GetDlgItemTextA", GetDlgItem(dlg, id), buf, cap);
}

/* ---- messages that carry text --------------------------------------------------------------- */

/* A message whose text the system converts by itself between A and W windows has a == w. Control
 * messages come in A/W pairs that the system passes through; their structs differ from the W ones
 * only in the type of the text pointer. */
enum { STR_IN, STR_OUT, STR_LEN, STRUCT_IN, STRUCT_OUT };
typedef struct {
    const char *cls;
    UINT a, w;
    BYTE kind, text, cch, back; /* struct offsets of the text pointer and its size; bytes copied back */
    UINT bit;                   /* mask bit (mask at offset 0) that says the text is set, 0 = always */
} Msg;

static const Msg g_msgs[] = {
    {"ComboBox", CB_ADDSTRING, CB_ADDSTRING, STR_IN, 0, 0, 0, 0},
    {"ComboBox", CB_INSERTSTRING, CB_INSERTSTRING, STR_IN, 0, 0, 0, 0},
    {"ComboBox", CB_FINDSTRING, CB_FINDSTRING, STR_IN, 0, 0, 0, 0},
    {"ComboBox", CB_FINDSTRINGEXACT, CB_FINDSTRINGEXACT, STR_IN, 0, 0, 0, 0},
    {"ComboBox", CB_SELECTSTRING, CB_SELECTSTRING, STR_IN, 0, 0, 0, 0},
    {"ComboBox", CB_GETLBTEXT, CB_GETLBTEXT, STR_OUT, 0, 0, 0, 0},
    {"ComboBox", CB_GETLBTEXTLEN, CB_GETLBTEXTLEN, STR_LEN, 0, 0, 0, 0},
    {"ListBox", LB_ADDSTRING, LB_ADDSTRING, STR_IN, 0, 0, 0, 0},
    {"ListBox", LB_INSERTSTRING, LB_INSERTSTRING, STR_IN, 0, 0, 0, 0},
    {"ListBox", LB_FINDSTRING, LB_FINDSTRING, STR_IN, 0, 0, 0, 0},
    {"ListBox", LB_FINDSTRINGEXACT, LB_FINDSTRINGEXACT, STR_IN, 0, 0, 0, 0},
    {"ListBox", LB_SELECTSTRING, LB_SELECTSTRING, STR_IN, 0, 0, 0, 0},
    {"ListBox", LB_GETTEXT, LB_GETTEXT, STR_OUT, 0, 0, 0, 0},
    {"ListBox", LB_GETTEXTLEN, LB_GETTEXTLEN, STR_LEN, 0, 0, 0, 0},
    {"msctls_statusbar32", SB_SETTEXTA, SB_SETTEXTW, STR_IN, 0, 0, 0, 0},
    {"SysListView32", LVM_INSERTCOLUMNA, LVM_INSERTCOLUMNW, STRUCT_IN, 12, 0, 0, LVCF_TEXT},
    {"SysListView32", LVM_SETCOLUMNA, LVM_SETCOLUMNW, STRUCT_IN, 12, 0, 0, LVCF_TEXT},
    {"SysListView32", LVM_INSERTITEMA, LVM_INSERTITEMW, STRUCT_IN, 20, 0, 0, LVIF_TEXT},
    {"SysListView32", LVM_SETITEMA, LVM_SETITEMW, STRUCT_IN, 20, 0, 0, LVIF_TEXT},
    {"SysListView32", LVM_SETITEMTEXTA, LVM_SETITEMTEXTW, STRUCT_IN, 20, 0, 0, 0},
    {"SysListView32", LVM_FINDITEMA, LVM_FINDITEMW, STRUCT_IN, 4, 0, 0, LVFI_STRING | LVFI_PARTIAL},
    {"SysListView32", LVM_GETITEMTEXTA, LVM_GETITEMTEXTW, STRUCT_OUT, 20, 24, 0, 0},
    {"SysListView32", LVM_GETITEMA, LVM_GETITEMW, STRUCT_OUT, 20, 24, 36, LVIF_TEXT},
    {"SysListView32", LVM_GETCOLUMNA, LVM_GETCOLUMNW, STRUCT_OUT, 12, 16, 24, LVCF_TEXT},
    /* Column widths are measured as n+1 copies of 驪: passed as A, Big5 reads half of them. */
    {"SysListView32", LVM_GETSTRINGWIDTHA, LVM_GETSTRINGWIDTHW, STR_IN, 0, 0, 0, 0},
    {"SysHeader32", HDM_INSERTITEMA, HDM_INSERTITEMW, STRUCT_IN, 8, 0, 0, HDI_TEXT},
    {"SysHeader32", HDM_SETITEMA, HDM_SETITEMW, STRUCT_IN, 8, 0, 0, HDI_TEXT},
    {"SysTabControl32", TCM_INSERTITEMA, TCM_INSERTITEMW, STRUCT_IN, 12, 0, 0, TCIF_TEXT},
    {"SysTabControl32", TCM_SETITEMA, TCM_SETITEMW, STRUCT_IN, 12, 0, 0, TCIF_TEXT},
    {"tooltips_class32", TTM_ADDTOOLA, TTM_ADDTOOLW, STRUCT_IN, 36, 0, 0, 0},
    {"tooltips_class32", TTM_SETTOOLINFOA, TTM_SETTOOLINFOW, STRUCT_IN, 36, 0, 0, 0},
    {"tooltips_class32", TTM_UPDATETIPTEXTA, TTM_UPDATETIPTEXTW, STRUCT_IN, 36, 0, 0, 0},
};

static const Msg *find_msg(HWND h, UINT m) {
    for (unsigned i = 0; i < sizeof g_msgs / sizeof g_msgs[0]; i++) {
        const Msg *d = &g_msgs[i];
        if (d->a != m) continue;
        if (class_is(h, d->cls) || (d->cls[0] == 'L' && class_is(h, "ComboLBox"))) return d;
    }
    return NULL;
}

/* List and combo boxes drawn by their owner without CBS/LBS_HASSTRINGS hold item data, not text. */
static int holds_text(HWND h, const Msg *d) {
    LONG st = GetWindowLongA(h, GWL_STYLE);
    if (d->cls[0] == 'C') return !(st & (CBS_OWNERDRAWFIXED | CBS_OWNERDRAWVARIABLE)) || (st & CBS_HASSTRINGS);
    if (d->cls[0] == 'L') return !(st & (LBS_OWNERDRAWFIXED | LBS_OWNERDRAWVARIABLE)) || (st & LBS_HASSTRINGS);
    return 1;
}

/* ---- list-view columns ---------------------------------------------------------------------- */

/* ---- translation of one message ------------------------------------------------------------- */

typedef LRESULT (*Send)(void *ctx, HWND h, UINT m, WPARAM wp, LPARAM lp);

static LRESULT send_w(void *ctx, HWND h, UINT m, WPARAM wp, LPARAM lp) { (void)ctx; return SendMessageW(h, m, wp, lp); }

static LRESULT (WINAPI *g_real_cwp)(WNDPROC, HWND, UINT, WPARAM, LPARAM);
static void watch(HWND h, UINT m);
static LRESULT send_proc(void *ctx, HWND h, UINT m, WPARAM wp, LPARAM lp) { return g_real_cwp((WNDPROC)ctx, h, m, wp, lp); }

/* Translate message m carrying game text and deliver it with send. acp: the receiver is an ANSI
 * procedure and the system will not convert, so text the system converts (a == w) goes in the
 * system code page. Sets *done = 0 if m carries no game text here. */
/* A tooltip tool added through TTM_ADDTOOLW with LPSTR_TEXTCALLBACK asks its window for text with
 * TTN_GETDISPINFOW, which the game (an ANSI program) never answers: the tip shows blank. The tool's
 * window is subclassed to ask the game in A and hand the tooltip the decoded text. */
static int WINAPI hk_LoadStringA(HINSTANCE h, UINT id, LPSTR buf, int cap);
static LRESULT CALLBACK tip_owner(HWND h, UINT m, WPARAM wp, LPARAM lp, UINT_PTR id, DWORD_PTR ref) {
    (void)id; (void)ref;
    if (m == WM_NOTIFYFORMAT && lp == NF_QUERY) {
        char cls[32] = "";
        GetClassNameA((HWND)wp, cls, sizeof cls);
        if (!lstrcmpiA(cls, "tooltips_class32")) return NFR_UNICODE; /* so the tip asks with TTN_GETDISPINFOW */
    }
    if (m == WM_NOTIFY && lp && (int)((NMHDR *)lp)->code <= (int)TTN_FIRST && (int)((NMHDR *)lp)->code >= (int)TTN_LAST)
        slog("tooltip notify %d to %p", (int)((NMHDR *)lp)->code, (void *)h);
    if (m == WM_NOTIFY && lp && ((NMHDR *)lp)->code == TTN_SHOW) { /* above the cursor, not under it */
        HWND tip = ((NMHDR *)lp)->hwndFrom;
        DefSubclassProc(h, m, wp, lp);
        RECT r;
        POINT pt;
        if (!GetWindowRect(tip, &r) || !GetCursorPos(&pt)) return 0;
        int w = r.right - r.left, ht = r.bottom - r.top;
        MONITORINFO mi = {sizeof mi};
        GetMonitorInfoW(MonitorFromPoint(pt, MONITOR_DEFAULTTONEAREST), &mi);
        int x = pt.x, y = pt.y - ht - 2;
        if (y < mi.rcWork.top) y = pt.y + GetSystemMetrics(SM_CYCURSOR);
        if (x + w > mi.rcWork.right) x = mi.rcWork.right - w;
        if (x < mi.rcWork.left) x = mi.rcWork.left;
        SetWindowPos(tip, NULL, x, y, 0, 0, SWP_NOSIZE | SWP_NOZORDER | SWP_NOACTIVATE);
        return TRUE;
    }
    if (m != WM_NOTIFY || !lp || ((NMHDR *)lp)->code != TTN_GETDISPINFOW) return DefSubclassProc(h, m, wp, lp);
    NMTTDISPINFOW *w = (NMTTDISPINFOW *)lp;
    NMTTDISPINFOA a;
    memset(&a, 0, sizeof a);
    a.hdr = w->hdr;
    a.hdr.code = TTN_GETDISPINFOA;
    a.uFlags = w->uFlags;
    a.lParam = w->lParam;
    a.lpszText = a.szText;
    LRESULT r = DefSubclassProc(h, m, wp, (LPARAM)&a);
    static char res[1024];
    static wchar_t text[1024];
    const char *t = a.lpszText;
    if (t && IS_INTRESOURCE(t)) t = hk_LoadStringA(a.hinst, (UINT)(UINT_PTR)t, res, sizeof res) > 0 ? res : "";
    int n = t ? decode((const unsigned char *)t, lstrlenA(t), text, 1023, NULL, NULL) : 0;
    text[n < 0 ? 0 : n] = 0;
    w->lpszText = text;
    w->hinst = NULL;
    w->uFlags = a.uFlags;
    log_ui("TTN_GETDISPINFO", m, h, "W", text, n < 0 ? 0 : n);
    return r;
}

static LRESULT translate(const char *fn, HWND h, UINT m, WPARAM wp, LPARAM lp, Send send, void *ctx, int acp, int *done) {
    const Msg *d = find_msg(h, m);
    *done = 0;
    if (!d || !holds_text(h, d)) return 0;
    if (d->a == d->w && d->kind != STR_IN && acp) return 0; /* sources are translated where the game asks */
    *done = 1;
    if (d->kind == STR_IN) {
        if (!lp) return send(ctx, h, d->w, wp, lp);
        Wide w;
        widen(&w, (const char *)lp, -1);
        LRESULT r;
        if (acp && d->a == d->w) {
            char *a = to_acp(w.p);
            r = send(ctx, h, d->a, wp, (LPARAM)a);
            HeapFree(GetProcessHeap(), 0, a);
        } else {
            r = send(ctx, h, d->w, wp, (LPARAM)w.p);
        }
        log_ui(fn, m, h, acp && d->a == d->w ? "acp" : "W", w.p, w.n);
        wfree(&w);
        return r;
    }
    if (d->kind == STR_LEN || d->kind == STR_OUT) { /* combo and list box items, asked through W */
        int combo = d->cls[0] == 'C';
        LRESULT n = SendMessageW(h, combo ? CB_GETLBTEXTLEN : LB_GETTEXTLEN, wp, 0);
        if (n < 0) return n;
        wchar_t *w = HeapAlloc(GetProcessHeap(), 0, (n + 1) * sizeof(wchar_t));
        LRESULT got = SendMessageW(h, combo ? CB_GETLBTEXT : LB_GETTEXT, wp, (LPARAM)w);
        if (got < 0) got = 0;
        w[got] = 0;
        int k = narrow_len(w, (int)got);
        if (d->kind == STR_OUT) k = narrow(w, (int)got, (char *)lp, k + 1, fn); /* caller sized it by our STR_LEN */
        log_ui(fn, m, h, "W", w, (int)got);
        HeapFree(GetProcessHeap(), 0, w);
        return k;
    }
    unsigned char s[64];
    memcpy(s, (const void *)lp, sizeof s);
    char *text = *(char **)(s + d->text);
    int has = !d->bit || (*(UINT *)s & d->bit);
    if (d->kind == STRUCT_IN) {
        if (!has || !text || text == LPSTR_TEXTCALLBACKA || IS_INTRESOURCE(text)) {
            if (d->a == TTM_ADDTOOLA || d->a == TTM_SETTOOLINFOA) {
                HWND owner = *(HWND *)(s + 8); /* TOOLINFO.hwnd gets TTN_GETDISPINFO */
                if (owner && IsWindow(owner)) SetWindowSubclass(owner, tip_owner, 0x5336, 0);
                HWND parent = GetParent(h);
                if (parent && parent != owner) SetWindowSubclass(parent, tip_owner, 0x5336, 0);
                slog("tooltip tool: tip %p owner %p parent %p flags %x", (void *)h, (void *)owner, (void *)parent, *(UINT *)(s + 4));
            }
            log_ui(fn, m, h, text == LPSTR_TEXTCALLBACKA ? "W callback" : "W no text", NULL, 0);
            return send(ctx, h, d->w, wp, (LPARAM)s);
        }
        Wide w;
        widen(&w, text, -1);
        *(wchar_t **)(s + d->text) = w.p;
        LRESULT r = send(ctx, h, d->w, wp, (LPARAM)s);
        log_ui(fn, m, h, "W", w.p, w.n);
        wfree(&w);
        return r;
    }
    /* STRUCT_OUT: the text comes back into the caller's buffer of cch bytes */
    int cch = *(int *)(s + d->cch);
    if (!has || !text || cch <= 0) return send(ctx, h, d->w, wp, lp); /* no text: same layout, answer in place */
    wchar_t *w = HeapAlloc(GetProcessHeap(), 0, cch * sizeof(wchar_t));
    w[0] = 0;
    *(wchar_t **)(s + d->text) = w;
    LRESULT r = send(ctx, h, d->w, wp, (LPARAM)s);
    const wchar_t *got = *(wchar_t **)(s + d->text);
    int k = narrow(got, lstrlenW(got), text, cch, fn);
    if (d->back) {
        memcpy((void *)lp, s, d->back);
        *(char **)((char *)lp + d->text) = text;
        *(int *)((char *)lp + d->cch) = cch;
    } else {
        r = k;
    }
    log_ui(fn, m, h, "W", got, lstrlenW(got));
    HeapFree(GetProcessHeap(), 0, w);
    return r;
}

#include "pace.h"
#ifdef WHOLE
#include "whole.c"
#endif

static LRESULT send_text(const char *fn, HWND h, UINT m, WPARAM wp, LPARAM lp) {
    if (h && IsWindow(h)) {
        if (m == WM_GETTEXT) return get_text(fn, h, (LPSTR)lp, (int)wp);
        if (m == WM_GETTEXTLENGTH) return get_text_len(h);
        if (m == WM_SETTEXT) return set_text(fn, h, (LPCSTR)lp);
        const Msg *d = find_msg(h, m);
        int sink = d && (d->kind == STR_IN || d->kind == STRUCT_IN);
        if (sink && game_proc(h)) {
            log_ui(fn, m, h, "game", NULL, 0); /* the game's procedure reads its own text, then CallWindowProcA */
        } else if (d) {
            int done;
            LRESULT r = translate(fn, h, m, wp, lp, send_w, NULL, 0, &done);
            if (done) return r;
        }
    }
    return SendMessageA(h, m, wp, lp);
}

/* Sizes and points multiplied on the way out of the game (whole.c), text in the game's bytes. */
static LRESULT send_a(const char *fn, HWND h, UINT m, WPARAM wp, LPARAM lp) {
#ifdef WHOLE
    Xl x;
    xl_up(h, m, wp, lp, &x);
    LRESULT r = send_text(fn, h, x.m, x.wp, x.lp);
    xl_up_done(h, &x, &r);
    return r;
#else
    return send_text(fn, h, m, wp, lp);
#endif
}

static LRESULT WINAPI hk_SendMessageA(HWND h, UINT m, WPARAM wp, LPARAM lp) { return send_a("SendMessageA", h, m, wp, lp); }

static LRESULT WINAPI hk_SendDlgItemMessageA(HWND dlg, int id, UINT m, WPARAM wp, LPARAM lp) {
    HWND h = GetDlgItem(dlg, id);
    return h ? send_a("SendDlgItemMessageA", h, m, wp, lp) : SendDlgItemMessageA(dlg, id, m, wp, lp);
}

/* The game's procedure hands a message to the procedure it subclassed. MFC registers its classes
 * with the DefWindowProcA it imports, which is hk_DefWindowProcA: that one translates by itself. */
static LRESULT cwp_text(WNDPROC proc, HWND h, UINT m, WPARAM wp, LPARAM lp) {
    if (!in_exe((void *)proc) && !in_self((void *)proc) && h && lp) {
        if (m == WM_SETTEXT) {
            Wide w;
            widen(&w, (const char *)lp, -1);
            char *a = to_acp(w.p);
            LRESULT r = g_real_cwp(proc, h, m, wp, (LPARAM)a);
            store_wide(h, w.p);
            fixed_face(h, w.p);
            log_ui("CallWindowProcA", m, h, own_text(h) ? "acp" : "acp+store", w.p, w.n);
            HeapFree(GetProcessHeap(), 0, a);
            wfree(&w);
            return r;
        }
        int done;
        LRESULT r = translate("CallWindowProcA", h, m, wp, lp, send_proc, (void *)proc, 1, &done);
        if (done) return r;
    }
    return g_real_cwp(proc, h, m, wp, lp);
}

static LRESULT def_text(HWND h, UINT m, WPARAM wp, LPARAM lp) {
    if (m == WM_SETTEXT && lp) {
        Wide w;
        widen(&w, (const char *)lp, -1);
        LRESULT r = DefWindowProcW(h, m, wp, (LPARAM)w.p);
        log_ui("DefWindowProcA", m, h, "W", w.p, w.n);
        wfree(&w);
        return r;
    }
    return DefWindowProcA(h, m, wp, lp);
}

static LRESULT dlg_text(HWND h, UINT m, WPARAM wp, LPARAM lp) {
    if (m == WM_SETTEXT && lp) {
        Wide w;
        widen(&w, (const char *)lp, -1);
        char *a = to_acp(w.p);
        LRESULT r = DefDlgProcA(h, m, wp, (LPARAM)a);
        store_wide(h, w.p);
        log_ui("DefDlgProcA", m, h, "acp+store", w.p, w.n);
        HeapFree(GetProcessHeap(), 0, a);
        wfree(&w);
        return r;
    }
    return DefDlgProcA(h, m, wp, lp);
}

/* The game hands a message on to Windows' procedures: sizes and points multiplied (whole.c). */
#ifdef WHOLE
#define TO_WINDOWS(call)                                                                                               \
    do {                                                                                                               \
        Xl x;                                                                                                          \
        xl_up(h, m, wp, lp, &x);                                                                                       \
        wp = x.wp, lp = x.lp;                                                                                          \
        LRESULT r = call;                                                                                              \
        xl_up_done(h, &x, &r);                                                                                         \
        return r;                                                                                                      \
    } while (0)
#else
#define TO_WINDOWS(call) return call
#endif

static LRESULT WINAPI hk_CallWindowProcA(WNDPROC proc, HWND h, UINT m, WPARAM wp, LPARAM lp) {
    watch(h, m);
    if (in_exe((void *)proc) || in_self((void *)proc)) return cwp_text(proc, h, m, wp, lp);
    TO_WINDOWS(cwp_text(proc, h, m, wp, lp));
}

static LRESULT WINAPI hk_DefWindowProcA(HWND h, UINT m, WPARAM wp, LPARAM lp) {
    watch(h, m);
    TO_WINDOWS(def_text(h, m, wp, lp));
}

static LRESULT WINAPI hk_DefDlgProcA(HWND h, UINT m, WPARAM wp, LPARAM lp) {
    watch(h, m);
    TO_WINDOWS(dlg_text(h, m, wp, lp));
}

#ifdef SAN6
static void san6_code(void);
#endif

/* Creation text passes as the A call has it; non-ASCII names are then set through set_text. */
static int ours(HMODULE h, LPCSTR name, LPCSTR type);

/* A window class whose menu (lpszMenuName) this DLL has translated: Windows would load that menu from
 * the exe by itself, past every hook, so the class is registered without it and each top-level window
 * of the class gets ours. */
static struct { char cls[64]; char menu[64]; WORD id; } g_class_menu[8];
static LONG g_nclass_menu;

static int same_class(LPCSTR a, const char *b) {
    return a && !IS_INTRESOURCE(a) && !lstrcmpiA(a, b);
}

static ATOM WINAPI hk_RegisterClassA(const WNDCLASSA *wc) {
    WNDCLASSA c = *wc;
    LPCSTR m = wc->lpszMenuName;
    if (m && wc->lpszClassName && !IS_INTRESOURCE(wc->lpszClassName) && ours(wc->hInstance, m, (LPCSTR)RT_MENU)) {
        LONG i = InterlockedIncrement(&g_nclass_menu) - 1;
        if (i < 8) {
            lstrcpynA(g_class_menu[i].cls, wc->lpszClassName, sizeof g_class_menu[i].cls);
            if (IS_INTRESOURCE(m)) g_class_menu[i].id = (WORD)(UINT_PTR)m;
            else lstrcpynA(g_class_menu[i].menu, m, sizeof g_class_menu[i].menu);
            c.lpszMenuName = NULL;
            slog("class %s: menu served from the patch", wc->lpszClassName);
        }
    }
#ifdef WHOLE
    return wh_register(&c);
#else
    return RegisterClassA(&c);
#endif
}

/* A dialog box the patch has translated comes from the patch (San5's version box). */
static INT_PTR WINAPI hk_DialogBoxParamA(HINSTANCE inst, LPCSTR name, HWND parent, DLGPROC proc, LPARAM lp) {
    if (ours(inst, name, (LPCSTR)RT_DIALOG)) inst = g_self;
#ifdef WHOLE
    return wh_dialog_box(inst, name, parent, proc, lp);
#else
    return DialogBoxParamA(inst, name, parent, proc, lp);
#endif
}

static HMENU class_menu(LPCSTR cls) {
    for (LONG i = 0; i < g_nclass_menu && i < 8; i++)
        if (same_class(cls, g_class_menu[i].cls))
            return LoadMenuA(g_self, g_class_menu[i].id ? MAKEINTRESOURCEA(g_class_menu[i].id) : g_class_menu[i].menu);
    return NULL;
}

#ifdef VIEW
/* ---- the picture enlarged by a whole number (San4, San5, San6's map) ------------------------------
 * The game draws at 640x480 or 800x600 into a bitmap and copies it to its window (BitBlt). The process is
 * DPI-aware, so Windows no longer blurs it up; the window instead gets g_scale times the game's size and
 * every copy to it is stretched by that. The game keeps seeing its own size: its window's client and
 * frame are reported divided, and points and rectangles cross between the two sizes here.
 * San6 (VIEW_PANE): what is enlarged is the map pane inside the game's frame, and the frame keeps the size
 * the player gives it; the pane's client is reported divided, so the game shows less of the map, larger.
 * The toolbars, panels and dialogs stay at their own size. */
static HWND g_main; /* the window enlarged: San4's and San5's main window, San6's map pane */
#ifdef VIEW_PANE
static HWND g_frame; /* San6's frame, with the 畫面 menu */
static WNDPROC g_frame_proc;
#endif
static const char *caller(void *a);
static int g_scale = 1; /* the scale in use: g_want, or less when the window would not fit its screen */
static int g_den = 1;   /* the scale is g_scale / g_den; whole but for San6's map (below) */
static int g_want = 1;  /* the scale picked (畫面 menu, ini, San5's size list) */
static WNDPROC g_main_proc;
static int g_filters; /* F_* of filter.h, from the 畫面 menu, kept in <tag>.ini [view] filters */
#define MAX_SCALE 4

static void write_code(unsigned char *p, const void *b, unsigned n) {
    DWORD old;
    VirtualProtect(p, n, PAGE_EXECUTE_READWRITE, &old);
    memcpy(p, b, n);
    VirtualProtect(p, n, old, &old);
    FlushInstructionCache(GetCurrentProcess(), p, n);
}

#if defined(SAN4) || defined(SAN5)
#include "zhuyin.h"
#endif

#ifdef SAN5
#define RVA_SIZE_ROWS 0x9180E   /* push 2: the list's rows shown */
#define RVA_SIZE_ITEMS 0x91812  /* push 0x4C5220: the window-size list's two strings */
#define RVA_SIZE_COUNT 0x91817  /* push 2: their count */
#define RVA_SIZE_CALL 0x91819   /* call 0x40F290: the list chooser, returning the line picked */
#define RVA_CHOOSER 0x0F290

static const struct { const wchar_t *text; int base, scale; } g_sizes[] = {
    {L"\u8996\u7A97\u5927\u5C0F\u3000\u3000640 \u00D7  480", 0, 1},
    {L"\u8996\u7A97\u5927\u5C0F\u3000\u3000800 \u00D7  600", 1, 1},
    {L"\u8996\u7A97\u5927\u5C0F\u3000 1280 \u00D7  960", 0, 2},
    {L"\u8996\u7A97\u5927\u5C0F\u3000 1600 \u00D7 1200", 1, 2},
    {L"\u8996\u7A97\u5927\u5C0F\u3000 1920 \u00D7 1440", 0, 3},
    {L"\u8996\u7A97\u5927\u5C0F\u3000 2400 \u00D7 1800", 1, 3},
    {L"\u8996\u7A97\u5927\u5C0F\u3000 2560 \u00D7 1920", 0, 4},
    {L"\u8996\u7A97\u5927\u5C0F\u3000 3200 \u00D7 2400", 1, 4},
};
#define NSIZES (int)(sizeof g_sizes / sizeof *g_sizes)
static char g_size_text[NSIZES][48];
static const char *g_size_items[NSIZES];

/* The list's line picked becomes the game's own answer (0: 640x480, 1: 800x600) and the scale. */
static int __cdecl size_choose(int n, const char **items, int a, int b, int c) {
    int r = ((int(__cdecl *)(int, const char **, int, int, int))((unsigned char *)g_exe + RVA_CHOOSER))(n, items, a, b, c);
    if (r < 0 || r >= NSIZES) return r;
    g_want = g_scale = g_sizes[r].scale;
    slog("window size: line %d, scale %d", r, g_scale);
    return g_sizes[r].base;
}

static void san5_code(void) {
    static LONG done;
    unsigned char *p = (unsigned char *)g_exe + RVA_SIZE_ITEMS, *rows = (unsigned char *)g_exe + RVA_SIZE_ROWS;
    if (done || !readable(rows, 16)) return;
    static const unsigned char jp[8] = {0x68, 0x20, 0x52, 0x4C, 0x00, 0x6A, 0x02, 0xE8};
    if (memcmp(p, jp, 8) || rows[0] != 0x6A || rows[1] != 2) return; /* not decrypted yet, or another exe */
    for (int i = 0; i < NSIZES; i++) {
        narrow(g_sizes[i].text, lstrlenW(g_sizes[i].text), g_size_text[i], sizeof g_size_text[i], "window size");
        g_size_items[i] = g_size_text[i];
    }
    unsigned char push[5] = {0x68}, count[2] = {0x6A, NSIZES}, call[5] = {0xE8};
    *(const char ***)(push + 1) = g_size_items;
    *(LONG *)(call + 1) = (LONG)((unsigned char *)size_choose - (p + 7 + 5));
    write_code(p, push, 5);
    write_code(p + 5, count, 2);
    write_code(p + 7, call, 5);
    write_code(rows + 1, &count[1], 1);
    /* An item's effect, "政治up Sランク": 上升 is two cells where up was one, so the rank and 等級 move one
     * cell right (the line is cleared to x 200, where 等級 now ends). */
    unsigned char *rank = (unsigned char *)g_exe + 0x99D92, *grade = (unsigned char *)g_exe + 0x99DA4;
    static const unsigned char rank_jp[5] = {0x68, 0x88, 0, 0, 0}, grade_jp[5] = {0x68, 0x98, 0, 0, 0};
    if (!memcmp(rank, rank_jp, 5) && !memcmp(grade, grade_jp, 5)) {
        unsigned char rank_x = 0x98, grade_x = 0xA8;
        write_code(rank + 1, &rank_x, 1);
        write_code(grade + 1, &grade_x, 1);
    }
    done = 1;
    slog("san5 code: window size list of %d", NSIZES);
}
#endif

static int up(int v) { return v >= 0 ? v * g_scale / g_den : -((-v * g_scale + g_den - 1) / g_den); }
static int down(int v) { return v >= 0 ? v * g_den / g_scale : -((-v * g_den + g_scale - 1) / g_scale); }
static int down_ceil(int v) { return -down(-v); }
static int up_len(int at, int n) { return up(at + n) - up(at); } /* the edges enlarged: no gaps at 4/3 */
static int rescaled(void) { return g_scale != g_den; }
static int scaled(HWND h) { return rescaled() && h && h == g_main; }

/* The frame's width and height around the real client. */
static void frame(HWND h, int *fw, int *fh) {
    RECT w, c;
    GetWindowRect(h, &w);
    GetClientRect(h, &c);
    *fw = (w.right - w.left) - c.right;
    *fh = (w.bottom - w.top) - c.bottom;
}

static int view_command(HWND h, WPARAM wp);
static void view_popup(HMENU m);

/* The work area of the screen the game's window is on (or the main screen before there is one). */
static void work_area(RECT *wa) {
    MONITORINFO mi = {sizeof mi};
    if (g_main && GetMonitorInfoA(MonitorFromWindow(g_main, MONITOR_DEFAULTTONEAREST), &mi)) *wa = mi.rcWork;
    else SystemParametersInfoA(SPI_GETWORKAREA, 0, wa, 0);
}

/* The largest scale, at most want, whose window of a w x h client fits the work area. */
static int fitting(int want, int w, int h, int fw, int fh) {
    RECT wa;
    work_area(&wa);
    while (want > 1 && (w * want + fw > wa.right - wa.left || h * want + fh > wa.bottom - wa.top)) want--;
    return want;
}

#if defined(VIEW) && defined(PROXY_DDRAW)
static void present_all(void);
#endif
static LRESULT CALLBACK main_proc(HWND h, UINT m, WPARAM wp, LPARAM lp) {
    if (m == WM_COMMAND && view_command(h, wp)) return 0;
#if defined(SAN4) || defined(SAN5)
    if (zy_key(m, wp)) return 0;
#endif
    if (m == WM_INITMENUPOPUP) view_popup((HMENU)wp), pace_popup((HMENU)wp);
    if (m == WM_GETMINMAXINFO && scaled(h)) {
        /* San4 pins its window to its own size here: the sizes it gives are scaled like the window. */
        LRESULT r = CallWindowProcA(g_main_proc, h, m, wp, lp);
        MINMAXINFO *mm = (MINMAXINFO *)lp;
        int fw, fh;
        frame(h, &fw, &fh);
        POINT *pts[3] = {&mm->ptMaxSize, &mm->ptMinTrackSize, &mm->ptMaxTrackSize};
        for (int i = 0; i < 3; i++)
            if (pts[i]->x > fw && pts[i]->y > fh && pts[i]->x < 4096) pts[i]->x = up(pts[i]->x - fw) + fw, pts[i]->y = up(pts[i]->y - fh) + fh;
        return r;
    }
#if defined(VIEW) && defined(PROXY_DDRAW)
    if (m == WM_PAINT) {
        LRESULT r = CallWindowProcA(g_main_proc, h, m, wp, lp);
        present_all(); /* the whole picture again: after the 畫面 menu, or the window uncovered */
        return r;
    }
#endif
    if (scaled(h) && ((m >= WM_MOUSEFIRST && m <= WM_MOUSELAST && m != WM_MOUSEWHEEL && m != 0x020E /* WM_MOUSEHWHEEL */) || m == WM_SIZE))
        lp = MAKELPARAM(down((short)LOWORD(lp)), down((short)HIWORD(lp)));
    return CallWindowProcA(g_main_proc, h, m, wp, lp);
}

static BOOL WINAPI hk_GetClientRect(HWND h, LPRECT r) {
    BOOL ok = GetClientRect(h, r);
    if (ok && scaled(h)) r->right = down(r->right), r->bottom = down(r->bottom);
    return ok;
}

static BOOL WINAPI hk_GetWindowRect(HWND h, LPRECT r) {
    BOOL ok = GetWindowRect(h, r);
#ifdef VIEW_PANE
    return ok; /* the frame places the pane on its real size */
#endif
    if (ok && scaled(h)) {
        RECT c;
        GetClientRect(h, &c);
        r->right -= c.right - down(c.right);
        r->bottom -= c.bottom - down(c.bottom);
    }
    return ok;
}

#ifdef VIEW_PANE
/* San6 fits its frame to the map, as a size and as the frame's largest (WM_GETMINMAXINFO): the frame's
 * borders, bars and edges plus the map's size in the game's points, which the enlarged map gives as a k-th
 * of its own. The map's part is made k times again, the frame kept inside the work area (what does not fit
 * scrolls). */
static void frame_to_map(POINT *p) {
    if (!g_main || !rescaled()) return;
    RECT f, m;
    GetWindowRect(g_frame, &f);
    GetClientRect(g_main, &m);
    int bw = f.right - f.left - m.right, bh = f.bottom - f.top - m.bottom;
    p->x = bw + up(p->x - bw);
    p->y = bh + up(p->y - bh);
    MONITORINFO mi = {sizeof mi};
    if (GetMonitorInfoA(MonitorFromWindow(g_frame, MONITOR_DEFAULTTONEAREST), &mi)) {
        p->x = min(p->x, mi.rcWork.right - mi.rcWork.left);
        p->y = min(p->y, mi.rcWork.bottom - mi.rcWork.top);
    }
}
#endif

static BOOL WINAPI hk_SetWindowPos(HWND h, HWND after, int x, int y, int cx, int cy, UINT fl) {
#ifdef VIEW_PANE
    if (h == g_frame && !(fl & SWP_NOSIZE)) {
        POINT p = {cx, cy};
        frame_to_map(&p);
        if (p.x != cx || p.y != cy) slog("frame fitted to the map: %dx%d asked, %ldx%ld at scale %d", cx, cy, p.x, p.y, g_scale);
        cx = p.x, cy = p.y;
    }
    return SetWindowPos(h, after, x, y, cx, cy, fl);
#endif
    if (h && h == g_main && !(fl & SWP_NOSIZE)) {
        int fw, fh;
        frame(h, &fw, &fh);
        g_scale = fitting(g_want, cx - fw, cy - fh, fw, fh);
        slog("SetWindowPos %dx%d: scale %d of %d", cx - fw, cy - fh, g_scale, g_want);
    }
    if (g_scale > 1 && !(fl & SWP_NOSIZE)) {
        if (h == g_main) {
            int fw, fh;
            frame(h, &fw, &fh);
            int rw = up(cx - fw) + fw, rh = up(cy - fh) + fh;
            if (!(fl & SWP_NOMOVE)) {
                /* San4 sizes its window after centring it by its own size (0x433C9F, 0x430AD9): the enlarged
                 * window keeps the centre the game meant, inside the work area. */
                RECT wa;
                work_area(&wa);
                x -= (rw - cx) / 2, y -= (rh - cy) / 2;
                if (x + rw > wa.right) x = wa.right - rw;
                if (y + rh > wa.bottom) y = wa.bottom - rh;
                if (x < wa.left) x = wa.left;
                if (y < wa.top) y = wa.top;
            }
            cx = rw, cy = rh;
        } else if (h && GetAncestor(h, GA_ROOTOWNER) == g_main) {
            cx = up(cx), cy = up(cy); /* the movie window, placed in screen points from ClientToScreen */
        }
    }
    return SetWindowPos(h, after, x, y, cx, cy, fl);
}

/* The game centres its window in the work area by its own size: centred again by the real one. */
#if defined(VIEW) && defined(PROXY_DDRAW)
/* San4's opening movie: Windows' player draws the film at its own size in the window San4 gives it. The window
 * is enlarged with the picture (hk_MoveWindow) and the film stretched to it here. */
static MCIDEVICEID g_movie;
static MCIERROR mci(MCIDEVICEID id, UINT m, DWORD_PTR fl, DWORD_PTR p) {
    static MCIERROR(WINAPI * f)(MCIDEVICEID, UINT, DWORD_PTR, DWORD_PTR);
    if (!f) f = (void *)GetProcAddress(GetModuleHandleA("winmm.dll"), "mciSendCommandA");
    return f(id, m, fl, p);
}
static MCIERROR WINAPI hk_mciSendCommandA(MCIDEVICEID id, UINT m, DWORD_PTR fl, DWORD_PTR p) {
    MCIERROR r = mci(id, m, fl, p);
    if (!r && m == MCI_OPEN && (fl & MCI_DGV_OPEN_PARENT)) g_movie = ((MCI_OPEN_PARMSA *)p)->wDeviceID;
    else if (m == MCI_CLOSE && id == g_movie) g_movie = 0;
    return r;
}
static void movie_fill(HWND h) {
    RECT c;
    if (!g_movie || !GetClientRect(h, &c)) return;
    MCI_DGV_PUT_PARMS put = {0, {0, 0, c.right, c.bottom}}; /* MCI's rects: left, top, width, height */
    MCIERROR e = mci(g_movie, MCI_PUT, MCI_DGV_PUT_DESTINATION | MCI_DGV_RECT, (DWORD_PTR)&put);
    slog("movie: film stretched to %ldx%ld (%lu)", c.right, c.bottom, e);
}
#endif

static BOOL WINAPI hk_MoveWindow(HWND h, int x, int y, int cx, int cy, BOOL paint) {
#ifdef VIEW_PANE
    if (h == g_frame) slog("MoveWindow frame %dx%d from %s", cx, cy, caller(__builtin_return_address(0)));
    return MoveWindow(h, x, y, cx, cy, paint);
#endif
    if (h && h == g_main) {
        int fw, fh;
        frame(h, &fw, &fh);
        g_scale = fitting(g_want, cx - fw, cy - fh, fw, fh);
    }
#if defined(VIEW) && defined(PROXY_DDRAW)
    /* The opening movie's window, placed by San4 in its client: enlarged with the picture, the film with it */
    if (h && g_main && GetParent(h) == g_main && (GetWindowLongA(h, GWL_STYLE) & WS_CHILD)) {
        BOOL r = MoveWindow(h, up(x), up(y), up_len(x, cx), up_len(y, cy), paint);
        movie_fill(h);
        return r;
    }
#endif
    if (scaled(h)) {
        int fw, fh;
        frame(h, &fw, &fh);
        int rw = up(cx - fw) + fw, rh = up(cy - fh) + fh;
        RECT wa;
        work_area(&wa);
        x -= (rw - cx) / 2, y -= (rh - cy) / 2;
        if (x < wa.left) x = wa.left;
        if (y < wa.top) y = wa.top;
        cx = rw, cy = rh;
    }
    return MoveWindow(h, x, y, cx, cy, paint);
}

static int window_dc(HDC dc) { return (rescaled() || g_filters) && g_main && WindowFromDC(dc) == g_main; }

/* The game's pixels (8 bits with a palette, 16 as 5-6-5, or 32), cx x cy from sx, sy of a W x H picture,
 * enlarged s times through the filters. */
static const uint32_t *scale_pixels(int cx, int cy, const unsigned char *bits, int stride, int bottom_up, int W, int H,
                                     int bpp, const RGBQUAD *pal, int sx, int sy, int s) {
    static uint32_t *buf, *tmp, *out;
    static long nbuf, ntmp, nout;
    if ((bpp != 8 && bpp != 16 && bpp != 32) || sx < 0 || sy < 0 || cx <= 0 || cy <= 0 || sx + cx > W || sy + cy > H) return NULL;
    int bx = sx > FILTER_MARGIN ? sx - FILTER_MARGIN : 0, by = sy > FILTER_MARGIN ? sy - FILTER_MARGIN : 0;
    int bx1 = sx + cx + FILTER_MARGIN < W ? sx + cx + FILTER_MARGIN : W, by1 = sy + cy + FILTER_MARGIN < H ? sy + cy + FILTER_MARGIN : H;
    int bw = bx1 - bx, bh = by1 - by;
    long need[3] = {(long)bw * bh, filter_tmp(bw, bh), (long)cx * s * cy * s};
    uint32_t **bufs[3] = {&buf, &tmp, &out};
    long *have[3] = {&nbuf, &ntmp, &nout};
    for (int i = 0; i < 3; i++)
        if (*have[i] < need[i]) {
            HeapFree(GetProcessHeap(), 0, *bufs[i]);
            *bufs[i] = HeapAlloc(GetProcessHeap(), 0, need[i] * 4);
            *have[i] = *bufs[i] ? need[i] : 0;
            if (!*bufs[i]) return NULL;
        }
    for (int j = 0; j < bh; j++) {
        int row = by + j;
        const unsigned char *r = bits + (long)(bottom_up ? H - 1 - row : row) * stride;
        uint32_t *o = buf + (long)j * bw;
        if (bpp == 8)
            for (int i = 0; i < bw; i++) {
                RGBQUAD q = pal[r[bx + i]];
                o[i] = (uint32_t)q.rgbRed << 16 | (uint32_t)q.rgbGreen << 8 | q.rgbBlue;
            }
        else if (bpp == 16)
            for (int i = 0; i < bw; i++) {
                unsigned v = ((const uint16_t *)r)[bx + i], R = v >> 11, G = v >> 5 & 63, B = v & 31;
                o[i] = (R << 3 | R >> 2) << 16 | (G << 2 | G >> 4) << 8 | (B << 3 | B >> 2);
            }
        else
            for (int i = 0; i < bw; i++) o[i] = ((const uint32_t *)r)[bx + i] & 0xFFFFFF;
    }
    filter_rect(buf, bw, bh, sx - bx, sy - by, cx, cy, s, g_filters, out, tmp);
    return out;
}

static BOOL draw_scaled(HDC dc, int x, int y, int cx, int cy, const unsigned char *bits, int stride, int bottom_up,
                        int W, int H, int bpp, const RGBQUAD *pal, int sx, int sy) {
    int s = (g_scale + g_den - 1) / g_den; /* the filters enlarge by whole numbers: at 4/3, 2 and then down */
    const uint32_t *out = scale_pixels(cx, cy, bits, stride, bottom_up, W, H, bpp, pal, sx, sy, s);
    if (!out) return FALSE;
    BITMAPINFO bi = {{sizeof(BITMAPINFOHEADER), cx * s, -cy * s, 1, 32, BI_RGB, 0, 0, 0, 0, 0}, {{0}}};
    if (g_den == 1)
        return SetDIBitsToDevice(dc, up(x), up(y), cx * s, cy * s, 0, 0, 0, cy * s, out, &bi, DIB_RGB_COLORS) > 0;
    int was = SetStretchBltMode(dc, HALFTONE);
    POINT org;
    SetBrushOrgEx(dc, 0, 0, &org);
    int r = StretchDIBits(dc, up(x), up(y), up_len(x, cx), up_len(y, cy), 0, 0, cx * s, cy * s, out, &bi, DIB_RGB_COLORS, SRCCOPY);
    SetStretchBltMode(dc, was);
    SetBrushOrgEx(dc, org.x, org.y, NULL);
    return r > 0;
}

/* The copy through the filters when the game's picture is a DIB section (San5); FALSE when it is not. */
static BOOL filtered_blt(HDC dc, int x, int y, int cx, int cy, HDC src, int sx, int sy) {
    DIBSECTION ds;
    HBITMAP bm = (HBITMAP)GetCurrentObject(src, OBJ_BITMAP);
    if (GetObjectA(bm, sizeof ds, &ds) != sizeof ds || !ds.dsBm.bmBits) return FALSE;
    int bpp = ds.dsBm.bmBitsPixel;
    if (bpp != 8 && bpp != 32) return FALSE;
    RGBQUAD pal[256];
    if (bpp == 8 && !GetDIBColorTable(src, 0, 256, pal)) return FALSE;
    GdiFlush();
    return draw_scaled(dc, x, y, cx, cy, ds.dsBm.bmBits, ds.dsBm.bmWidthBytes, ds.dsBmih.biHeight > 0,
                       ds.dsBm.bmWidth, ds.dsBm.bmHeight, bpp, pal, sx, sy);
}

static BOOL WINAPI hk_BitBlt(HDC dc, int x, int y, int cx, int cy, HDC src, int sx, int sy, DWORD rop) {
    if (!window_dc(dc)) return BitBlt(dc, x, y, cx, cy, src, sx, sy, rop);
    if (g_filters && rop == SRCCOPY) {
        if (filtered_blt(dc, x, y, cx, cy, src, sx, sy)) return TRUE;
        static LONG told;
        if (!InterlockedExchange(&told, 1)) slog("filters: the picture is not an 8 or 32 bit DIB section, copied plain");
    }
    SetStretchBltMode(dc, COLORONCOLOR);
    return StretchBlt(dc, up(x), up(y), up_len(x, cx), up_len(y, cy), src, sx, sy, cx, cy, rop);
}

/* The 畫面 menu: the scale (1-4 times, those that fit the screen) and each filter on or off, kept in
 * <tag>.ini [view]. */
#define ID_SCALE 0x7F20 /* + scale */
#define ID_FILTER 0x7F10
static const struct { int flag; const wchar_t *text; } g_filter_items[] = {
    {F_BLEND, L"\u7DB2\u9EDE\u6DF7\u8272(&B)"},          /* 網點混色 */
    {F_SMOOTH, L"\u5E73\u6ED1\u653E\u5927(&S)"},         /* 平滑放大 */
    {F_CRT, L"CRT \u6383\u63CF\u7DDA(&C)"},               /* CRT 掃描線 */
};
#define NFILTERS (int)(sizeof g_filter_items / sizeof *g_filter_items)

static HMENU g_view;

static void view_menu(HMENU bar) {
    HMENU m = g_view = CreatePopupMenu();
    static const wchar_t *const times[MAX_SCALE] = {L"1 \u500D(&1)", L"2 \u500D(&2)", L"3 \u500D(&3)", L"4 \u500D(&4)"}; /* 倍 */
    for (int k = 1; k <= MAX_SCALE; k++)
        AppendMenuW(m, MF_STRING | MFT_RADIOCHECK | (k == g_want ? MF_CHECKED : 0), ID_SCALE + k, times[k - 1]);
    AppendMenuW(m, MF_SEPARATOR, 0, NULL);
    for (int i = 0; i < NFILTERS; i++)
        AppendMenuW(m, MF_STRING | (g_filters & g_filter_items[i].flag ? MF_CHECKED : 0), ID_FILTER + i, g_filter_items[i].text);
    AppendMenuW(bar, MF_POPUP, (UINT_PTR)m, L"\u756B\u9762(&V)"); /* 畫面 */
    pace_menu(bar);
}

#ifndef VIEW_PANE
/* The game's own client size: the real one divided by the scale. */
static void base_size(HWND h, int *w, int *hh) {
    RECT c;
    GetClientRect(h, &c);
    *w = c.right / g_scale, *hh = c.bottom / g_scale;
}
#endif

#ifdef VIEW_PANE
/* The screen's scale (dots per inch, 96 = 100%) where the frame is. San6 is enlarged by Windows to it
 * (GDI scaling) and knows only 96; asked as a DPI-aware thread for the moment. */
static int screen_dpi(void) {
    typedef HANDLE(WINAPI * SetCtx)(HANDLE);
    typedef HRESULT(WINAPI * MonDpi)(HMONITOR, int, UINT *, UINT *);
    SetCtx set = (SetCtx)(void *)GetProcAddress(GetModuleHandleA("user32.dll"), "SetThreadDpiAwarenessContext");
    HMODULE sh = LoadLibraryA("shcore.dll");
    MonDpi get = sh ? (MonDpi)(void *)GetProcAddress(sh, "GetDpiForMonitor") : NULL;
    UINT x = 96, y = 96;
    if (set && get) {
        HANDLE was = set((HANDLE)-4 /* per monitor, v2 */);
        HMONITOR mon = g_frame ? MonitorFromWindow(g_frame, MONITOR_DEFAULTTONEAREST) : MonitorFromPoint((POINT){0, 0}, MONITOR_DEFAULTTOPRIMARY);
        if (FAILED(get(mon, 0 /* MDT_EFFECTIVE_DPI */, &x, &y)) || x < 48) x = 96;
        set(was);
    }
    return (int)x;
}

/* The 畫面 menu's n times are n of the screen's dots to one of the game's: the map's own scale is n less
 * what Windows already gives (at 150%: 1 is 2/3, 2 is 4/3, 3 is 2). */
static void pane_ratio(int n) {
    int a = n * 96, b = screen_dpi(), x = a, y = b;
    while (y) { int t = x % y; x = y; y = t; }
    g_scale = a / x, g_den = b / x;
    slog("scale %d: the map %d/%d of Windows' size (screen %d%%)", n, g_scale, g_den, b * 100 / 96);
}

/* Each item enabled (the frame greys commands it has no handler for) and checked as it stands. The map
 * goes up to three times: San6's window is about 1024 x 768 of its own points, and the pane is only small
 * before a game is under way (the opening screen), so its size at the moment does not decide. */
#define PANE_MAX_SCALE 3
static void view_popup(HMENU m) {
    if (m != g_view) return;
    for (int k = 1; k <= MAX_SCALE; k++) {
        BOOL fits = k <= PANE_MAX_SCALE;
        EnableMenuItem(m, ID_SCALE + k, MF_BYCOMMAND | (fits ? MF_ENABLED : MF_GRAYED));
        CheckMenuItem(m, ID_SCALE + k, MF_BYCOMMAND | (k == g_want ? MF_CHECKED : MF_UNCHECKED));
    }
    for (int i = 0; i < NFILTERS; i++) {
        EnableMenuItem(m, ID_FILTER + i, MF_BYCOMMAND | MF_ENABLED);
        CheckMenuItem(m, ID_FILTER + i, MF_BYCOMMAND | (g_filters & g_filter_items[i].flag ? MF_CHECKED : MF_UNCHECKED));
    }
}
#else
/* Scales that would not fit the screen are greyed when the menu opens. */
static void view_popup(HMENU m) {
    if (m != g_view || !g_main) return;
    int w, hh, fw, fh;
    base_size(g_main, &w, &hh);
    frame(g_main, &fw, &fh);
    int most = fitting(MAX_SCALE, w, hh, fw, fh);
    for (int k = 1; k <= MAX_SCALE; k++) {
        EnableMenuItem(m, ID_SCALE + k, MF_BYCOMMAND | (k <= most ? MF_ENABLED : MF_GRAYED));
        CheckMenuItem(m, ID_SCALE + k, MF_BYCOMMAND | (k == g_scale ? MF_CHECKED : MF_UNCHECKED));
    }
}
#endif

#ifdef VIEW_PANE
/* The pane keeps its size and the game is told its new one (WM_SIZE, divided on the way in). */
static void set_scale(HWND h, int k) {
    (void)h;
    if (k == g_want || !g_main) return;
    g_want = k;
    pane_ratio(k);
    ini_save_view(L"scale", k);
    RECT c;
    GetClientRect(g_main, &c);
    SendMessageA(g_main, WM_SIZE, SIZE_RESTORED, MAKELPARAM(c.right, c.bottom));
    InvalidateRect(g_main, NULL, FALSE);
    /* As large as the screen allows: the frame's largest (the game's, made k times) decides. */
    MONITORINFO mi = {sizeof mi};
    if (g_frame && !IsZoomed(g_frame) && GetMonitorInfoA(MonitorFromWindow(g_frame, MONITOR_DEFAULTTONEAREST), &mi))
        SetWindowPos(g_frame, NULL, 0, 0, mi.rcWork.right - mi.rcWork.left, mi.rcWork.bottom - mi.rcWork.top,
                     SWP_NOMOVE | SWP_NOZORDER | SWP_NOACTIVATE);
    slog("scale %d (map %dx%d of the game's points)", k, down(c.right), down(c.bottom));
}
#else
/* The window grows or shrinks about its centre, kept inside the work area. */
static void set_scale(HWND h, int k) {
    int w, hh, fw, fh;
    base_size(h, &w, &hh);
    frame(h, &fw, &fh);
    if (k == g_scale || k > fitting(MAX_SCALE, w, hh, fw, fh)) return;
    RECT r, wa;
    GetWindowRect(h, &r);
    work_area(&wa);
    int nw = w * k + fw, nh = hh * k + fh;
    int x = (r.left + r.right - nw) / 2, y = (r.top + r.bottom - nh) / 2;
    if (x + nw > wa.right) x = wa.right - nw;
    if (y + nh > wa.bottom) y = wa.bottom - nh;
    if (x < wa.left) x = wa.left;
    if (y < wa.top) y = wa.top;
    g_want = g_scale = k;
    SetWindowPos(h, NULL, x, y, nw, nh, SWP_NOZORDER | SWP_NOACTIVATE);
    ini_save_view(L"scale", k);
    slog("scale %d (%dx%d)", k, w * k, hh * k);
    InvalidateRect(h, NULL, FALSE);
}
#endif

static int view_command(HWND h, WPARAM wp) {
    if (HIWORD(wp)) return 0;
    if (pace_command(wp)) return 1;
    int k = LOWORD(wp) - ID_SCALE;
    if (k >= 1 && k <= MAX_SCALE) {
        set_scale(h, k);
        return 1;
    }
    int i = LOWORD(wp) - ID_FILTER;
    if (i < 0 || i >= NFILTERS) return 0;
    g_filters ^= g_filter_items[i].flag;
    CheckMenuItem(GetMenu(h), ID_FILTER + i, MF_BYCOMMAND | (g_filters & g_filter_items[i].flag ? MF_CHECKED : MF_UNCHECKED));
    ini_save_view(L"filters", g_filters);
    slog("filters %d", g_filters);
    InvalidateRect(g_main ? g_main : h, NULL, FALSE);
    return 1;
}

static BOOL WINAPI hk_PatBlt(HDC dc, int x, int y, int cx, int cy, DWORD rop) {
    if (window_dc(dc)) cx = up_len(x, cx), cy = up_len(y, cy), x = up(x), y = up(y);
    return PatBlt(dc, x, y, cx, cy, rop);
}

static RECT up_rect(const RECT *r) { return (RECT){up(r->left), up(r->top), up(r->right), up(r->bottom)}; }

static int WINAPI hk_FillRect(HDC dc, const RECT *r, HBRUSH b) {
    if (!r || !window_dc(dc)) return FillRect(dc, r, b);
    RECT u = up_rect(r);
    return FillRect(dc, &u, b);
}

static BOOL WINAPI hk_InvertRect(HDC dc, const RECT *r) {
    if (!r || !window_dc(dc)) return InvertRect(dc, r);
    RECT u = up_rect(r);
    return InvertRect(dc, &u);
}

static BOOL WINAPI hk_DrawFocusRect(HDC dc, const RECT *r) {
    if (!r || !window_dc(dc)) return DrawFocusRect(dc, r);
    RECT u = up_rect(r);
    return DrawFocusRect(dc, &u);
}

static int WINAPI hk_StretchDIBits(HDC dc, int x, int y, int w, int h, int sx, int sy, int sw, int sh, const void *bits,
                                   const BITMAPINFO *bi, UINT usage, DWORD rop) {
    if (window_dc(dc)) {
        note_view(dc, "StretchDIBits");
        SetStretchBltMode(dc, COLORONCOLOR);
        w = up_len(x, w), h = up_len(y, h), x = up(x), y = up(y);
    }
    return StretchDIBits(dc, x, y, w, h, sx, sy, sw, sh, bits, bi, usage, rop);
}

/* A shift that is not a whole number of pixels once enlarged (at 4/3) cannot be copied: all is repainted. */
static int whole_shift(int dx, int dy) { return dx * g_scale % g_den == 0 && dy * g_scale % g_den == 0; }

static BOOL WINAPI hk_ScrollWindow(HWND h, int dx, int dy, const RECT *r, const RECT *clip) {
    if (!scaled(h)) return ScrollWindow(h, dx, dy, r, clip);
    if (!whole_shift(dx, dy)) return InvalidateRect(h, NULL, FALSE);
    RECT ur, uc;
    if (r) ur = up_rect(r);
    if (clip) uc = up_rect(clip);
    return ScrollWindow(h, up(dx), up(dy), r ? &ur : NULL, clip ? &uc : NULL);
}

static int WINAPI hk_ScrollWindowEx(HWND h, int dx, int dy, const RECT *r, const RECT *clip, HRGN rgn, LPRECT upd, UINT fl) {
    if (!scaled(h)) return ScrollWindowEx(h, dx, dy, r, clip, rgn, upd, fl);
    if (!whole_shift(dx, dy)) {
        RECT c;
        GetClientRect(h, &c);
        if (rgn) SetRectRgn(rgn, 0, 0, c.right, c.bottom);
        if (upd) *upd = (RECT){0, 0, down_ceil(c.right), down_ceil(c.bottom)};
        if (fl & SW_INVALIDATE) InvalidateRect(h, NULL, (fl & SW_ERASE) != 0);
        return SIMPLEREGION;
    }
    RECT ur, uc;
    if (r) ur = up_rect(r);
    if (clip) uc = up_rect(clip);
    int k = ScrollWindowEx(h, up(dx), up(dy), r ? &ur : NULL, clip ? &uc : NULL, rgn, upd, fl);
    if (upd) *upd = (RECT){down(upd->left), down(upd->top), down_ceil(upd->right), down_ceil(upd->bottom)};
    return k;
}

static BOOL WINAPI hk_ValidateRect(HWND h, const RECT *r) {
    if (!r || !scaled(h)) return ValidateRect(h, r);
    RECT u = up_rect(r);
    return ValidateRect(h, &u);
}

static BOOL WINAPI hk_RedrawWindow(HWND h, const RECT *r, HRGN rgn, UINT fl) {
    if (!r || !scaled(h)) return RedrawWindow(h, r, rgn, fl);
    RECT u = up_rect(r);
    return RedrawWindow(h, &u, rgn, fl);
}

/* The window's DC in the game's points: its origin (San6's map, a scroll view, moves it by the scroll
 * position), clipping and conversions are enlarged on the way in and divided on the way out. */
static BOOL WINAPI hk_SetViewportOrgEx(HDC dc, int x, int y, LPPOINT prev) {
    if (!window_dc(dc)) return SetViewportOrgEx(dc, x, y, prev);
    BOOL ok = SetViewportOrgEx(dc, up(x), up(y), prev);
    if (ok && prev) prev->x = down(prev->x), prev->y = down(prev->y);
    return ok;
}

static BOOL WINAPI hk_OffsetViewportOrgEx(HDC dc, int x, int y, LPPOINT prev) {
    if (!window_dc(dc)) return OffsetViewportOrgEx(dc, x, y, prev);
    BOOL ok = OffsetViewportOrgEx(dc, up(x), up(y), prev);
    if (ok && prev) prev->x = down(prev->x), prev->y = down(prev->y);
    return ok;
}

static int WINAPI hk_GetClipBox(HDC dc, LPRECT r) {
    int k = GetClipBox(dc, r);
    if (k != ERROR && r && window_dc(dc))
        *r = (RECT){down(r->left), down(r->top), down_ceil(r->right), down_ceil(r->bottom)};
    return k;
}

static int WINAPI hk_IntersectClipRect(HDC dc, int l, int t, int r, int b) {
    if (window_dc(dc)) l = up(l), t = up(t), r = up(r), b = up(b);
    return IntersectClipRect(dc, l, t, r, b);
}

static int WINAPI hk_ExcludeClipRect(HDC dc, int l, int t, int r, int b) {
    if (window_dc(dc)) l = up(l), t = up(t), r = up(r), b = up(b);
    return ExcludeClipRect(dc, l, t, r, b);
}

static BOOL WINAPI hk_RectVisible(HDC dc, const RECT *r) {
    if (!r || !window_dc(dc)) return RectVisible(dc, r);
    RECT u = up_rect(r);
    return RectVisible(dc, &u);
}

static BOOL WINAPI hk_PtVisible(HDC dc, int x, int y) {
    if (window_dc(dc)) x = up(x), y = up(y);
    return PtVisible(dc, x, y);
}

static BOOL convert_points(HDC dc, LPPOINT pts, int n, BOOL (WINAPI *f)(HDC, LPPOINT, int)) {
    if (!window_dc(dc)) return f(dc, pts, n);
    for (int i = 0; i < n; i++) pts[i].x = up(pts[i].x), pts[i].y = up(pts[i].y);
    BOOL ok = f(dc, pts, n);
    for (int i = 0; i < n; i++) pts[i].x = down(pts[i].x), pts[i].y = down(pts[i].y);
    return ok;
}
static BOOL WINAPI hk_DPtoLP(HDC dc, LPPOINT pts, int n) { return convert_points(dc, pts, n, DPtoLP); }
static BOOL WINAPI hk_LPtoDP(HDC dc, LPPOINT pts, int n) { return convert_points(dc, pts, n, LPtoDP); }

/* A clipping region, in the game's device points, selected as a copy enlarged. */
static int WINAPI hk_SelectClipRgn(HDC dc, HRGN rgn) {
    if (!rgn || !window_dc(dc)) return SelectClipRgn(dc, rgn);
    DWORD n = GetRegionData(rgn, 0, NULL);
    RGNDATA *d = n ? HeapAlloc(GetProcessHeap(), 0, n) : NULL;
    HRGN big = NULL;
    if (d && GetRegionData(rgn, n, d)) {
        RECT *r = (RECT *)d->Buffer;
        for (DWORD i = 0; i < d->rdh.nCount; i++) r[i] = up_rect(&r[i]);
        d->rdh.rcBound = up_rect(&d->rdh.rcBound);
        big = ExtCreateRegion(NULL, n, d);
    }
    if (d) HeapFree(GetProcessHeap(), 0, d);
    if (!big) return SelectClipRgn(dc, rgn);
    int k = SelectClipRgn(dc, big);
    DeleteObject(big);
    return k;
}

/* Points from the enlarged window are enlarged first, points into it divided after. */
static int WINAPI hk_MapWindowPoints(HWND from, HWND to, LPPOINT pts, UINT n) {
    if (scaled(from))
        for (UINT i = 0; i < n; i++) pts[i].x = up(pts[i].x), pts[i].y = up(pts[i].y);
    int r = MapWindowPoints(from, to, pts, n);
    if (scaled(to))
        for (UINT i = 0; i < n; i++) pts[i].x = down(pts[i].x), pts[i].y = down(pts[i].y);
    return r;
}

static void where(void *a, char *out, int cap);
/* "module+offset" of a, for the log (one at a time). */
static const char *caller(void *a) {
    static char buf[96];
    where(a, buf, sizeof buf);
    return buf;
}

/* Drawing on the enlarged window that is not enlarged, logged once per kind (for finding what to add). */
static void note_view(HDC dc, const char *fn) {
    static const char *seen[16];
    static int n;
    if (!window_dc(dc) || !rescaled()) return;
    for (int i = 0; i < n; i++)
        if (seen[i] == fn) return;
    if (n < 16) seen[n++] = fn;
    slog("view: %s on the enlarged window, not enlarged", fn);
}

#ifdef VIEW_PANE
static LRESULT CALLBACK frame_proc(HWND h, UINT m, WPARAM wp, LPARAM lp) {
    if (m == WM_COMMAND && view_command(h, wp)) return 0;
    if (m == WM_WINDOWPOSCHANGED) {
        static int told;
        const WINDOWPOS *p = (const WINDOWPOS *)lp;
        if (!(p->flags & SWP_NOSIZE) && told++ < 12) {
            RECT c;
            GetClientRect(h, &c);
            slog("frame size %dx%d (client %ldx%ld) from %s", p->cx, p->cy, c.right, c.bottom,
                 caller(__builtin_return_address(0)));
        }
    }
    LRESULT r = CallWindowProcA(g_frame_proc, h, m, wp, lp);
    if (m == WM_GETMINMAXINFO) {
        MINMAXINFO *mm = (MINMAXINFO *)lp;
        frame_to_map(&mm->ptMaxSize);
        frame_to_map(&mm->ptMaxTrackSize);
    }
    if (m == WM_INITMENUPOPUP) view_popup((HMENU)wp), pace_popup((HMENU)wp);
    return r;
}
#endif

static BOOL WINAPI hk_InvalidateRect(HWND h, const RECT *r, BOOL erase) {
    if (!r || !scaled(h)) return InvalidateRect(h, r, erase);
    RECT u = {up(r->left), up(r->top), up(r->right), up(r->bottom)};
    return InvalidateRect(h, &u, erase);
}

static HDC WINAPI hk_BeginPaint(HWND h, LPPAINTSTRUCT ps) {
    HDC dc = BeginPaint(h, ps);
    if (dc && scaled(h)) {
        RECT *r = &ps->rcPaint;
        r->left = down(r->left), r->top = down(r->top);
        r->right = down_ceil(r->right), r->bottom = down_ceil(r->bottom);
    }
    return dc;
}

static BOOL WINAPI hk_ScreenToClient(HWND h, LPPOINT pt) {
    BOOL ok = ScreenToClient(h, pt);
    if (ok && scaled(h)) pt->x = down(pt->x), pt->y = down(pt->y);
    return ok;
}

#ifdef SAN4
/* San4 sizes its window (0x4309A0-0x430A0D) from its client's corners turned into screen points: those stay
 * the game's own size, which SetWindowPos then enlarges once. */
#define RVA_SIZING 0x309A0
#define RVA_SIZING_END 0x30A0D
#endif

static BOOL WINAPI hk_ClientToScreen(HWND h, LPPOINT pt) {
    int keep = 0;
#ifdef SAN4
    unsigned ra = (unsigned)((unsigned char *)__builtin_return_address(0) - (unsigned char *)g_exe);
    keep = ra >= RVA_SIZING && ra < RVA_SIZING_END;
#endif
    if (scaled(h) && !keep) pt->x = up(pt->x), pt->y = up(pt->y);
    return ClientToScreen(h, pt);
}

/* Before any window: Windows then leaves the game's pixels alone and draws dialogs and message boxes
 * at the screen's own scale. */
static void dpi_aware(void) {
    typedef BOOL(WINAPI * SetCtx)(HANDLE);
    typedef BOOL(WINAPI * SetAware)(void);
    HMODULE u = GetModuleHandleA("user32.dll");
    SetCtx f = (SetCtx)(void *)GetProcAddress(u, "SetProcessDpiAwarenessContext");
    SetAware g = (SetAware)(void *)GetProcAddress(u, "SetProcessDPIAware");
#ifdef VIEW_PANE
    /* San6's frame, toolbars, panels and dialogs are too small at the screen's own scale: Windows enlarges
     * the whole game by the screen's scale, drawing its GDI text and lines at that size (GDI scaling), and
     * the map pane is enlarged again from the 畫面 menu. */
    BOOL ok = f && f((HANDLE)-5 /* DPI_AWARENESS_CONTEXT_UNAWARE_GDISCALED */);
    (void)g;
    slog("DPI: enlarged by Windows with GDI scaling: %s", ok ? "yes" : "no");
#else
    BOOL ok = f ? f((HANDLE)-2 /* DPI_AWARENESS_CONTEXT_SYSTEM_AWARE */) : g && g();
    slog("DPI aware: %s", ok ? "yes" : "no");
#endif
}
#endif /* VIEW */

#ifdef SAN3
static int crt_cp932(void);

/* Bytes of .text changed: {rva, length, Steam bytes, ours}, each written only while the Steam bytes are
 * there (after SteamStub has decrypted .text). */
typedef struct { DWORD rva; unsigned n; unsigned char jp[5], tc[5]; } CodeSite;
static const CodeSite g_san3_code[] = {
    /* 新武將登錄 enables 決定 when the name and the 読み仮名 are filled (0x454470); the reading takes only
     * half-width kana, which a Chinese player has no way to type, and the patch clears every officer's
     * reading: the name alone enables it. */
    {0x54480, 2, {0x74, 0x14}, {0x90, 0x90}},
};

static void san3_code(void) {
    static LONG done;
    if (done) return;
    unsigned ok = 0, n = sizeof g_san3_code / sizeof *g_san3_code;
    for (unsigned i = 0; i < n; i++) {
        const CodeSite *c = &g_san3_code[i];
        unsigned char *p = (unsigned char *)g_exe + c->rva;
        if (!readable(p, c->n)) continue;
        if (!memcmp(p, c->tc, c->n)) { ok++; continue; }
        if (memcmp(p, c->jp, c->n)) continue;
        DWORD old;
        VirtualProtect(p, c->n, PAGE_EXECUTE_READWRITE, &old);
        memcpy(p, c->tc, c->n);
        VirtualProtect(p, c->n, old, &old);
        FlushInstructionCache(GetCurrentProcess(), p, c->n);
        ok++;
    }
    if (ok == n && crt_cp932()) {
        done = 1;
        slog("san3 code: %u sites changed", ok);
    }
}
#endif

static HWND WINAPI hk_CreateWindowExA(DWORD ex, LPCSTR cls, LPCSTR name, DWORD st, int x, int y, int cx, int cy,
                                      HWND parent, HMENU menu, HINSTANCE inst, LPVOID param) {
    patch_relocs("window");
#ifdef SAN6
    san6_code();
#endif
#ifdef SAN3
    san3_code();
#endif
#ifdef SAN5
    san5_code();
#endif
#if defined(SAN4) || defined(SAN5)
    zy_patch();
#endif
    HMENU served = !menu && !(st & WS_CHILD) ? class_menu(cls) : NULL;
    if (served) menu = served;
#ifdef WHOLE
    wh_create(ex, st, menu, &x, &y, &cx, &cy);
#endif
    HWND h = CreateWindowExA(ex, cls, name, st, x, y, cx, cy, parent, menu, inst, param);
#ifdef WHOLE
    wh_created(h, cls, st, parent);
#endif
#ifdef SAN6
    if (h && (st & WS_CHILD) && choice_of(parent)) SendMessageW(h, WM_SETFONT, (WPARAM)choice_font(), FALSE);
#endif
#ifdef VIEW
    if (h && served && !g_main) {
        g_main = h;
        view_menu(served);
        DrawMenuBar(h);
        g_main_proc = (WNDPROC)SetWindowLongPtrA(h, GWLP_WNDPROC, (LONG_PTR)main_proc);
    }
#endif
#ifdef VIEW_PANE
    /* San6's frame (with its menu) and its map pane (MFC's first pane, id 0xE900), both of class SAN6WINDOW;
     * the pane is made while the frame is being made. */
    if (h && same_class(cls, "SAN6WINDOW")) {
        if (!(st & WS_CHILD) && menu && !g_frame) {
            g_frame = h;
            view_menu(menu);
            DrawMenuBar(h);
            g_frame_proc = (WNDPROC)SetWindowLongPtrA(h, GWLP_WNDPROC, (LONG_PTR)frame_proc);
            /* San6 remembers the map's size (x 0x77FCA8, y 0x77FCAC) whenever the frame changes, and fits the
             * frame to it for the next picture. While the frame is being built the map is a sliver (about
             * 457 x 25), that is remembered, and the opening fits the frame to it: a window of menus and
             * buttons only, which stays so. Forgotten here, the opening fits the frame to its picture. */
            int *map = (int *)0x77FCA8;
            slog("frame: 畫面 menu added; the map's remembered %dx%d forgotten", map[0], map[1]);
            map[0] = map[1] = 0;
        } else if ((st & WS_CHILD) && (UINT_PTR)menu == 0xE900 && !g_main) {
            g_main = h;
            g_main_proc = (WNDPROC)SetWindowLongPtrA(h, GWLP_WNDPROC, (LONG_PTR)main_proc);
            pane_ratio(g_want);
            slog("map pane: %dx%d, scale %d", cx, cy, g_scale);
        }
    }
#endif
    if (h && name && !IS_INTRESOURCE(name)) {
        for (const unsigned char *p = (const unsigned char *)name; *p; p++)
            if (*p >= 0x80) { set_text("CreateWindowExA", h, name); break; }
    }
    return h;
}

static int WINAPI hk_MessageBoxA(HWND h, LPCSTR text, LPCSTR cap, UINT type) {
    Wide t, c;
    widen(&t, text ? text : "", -1);
    widen(&c, cap ? cap : "", -1);
    log_ui("MessageBoxA", 0, h, "W", t.p, t.n);
    int r = MessageBoxW(h, t.p, cap ? c.p : NULL, type);
    wfree(&t);
    wfree(&c);
    return r;
}

/* ---- menus ---------------------------------------------------------------------------------- */

static int menu_text(UINT flags, LPCSTR item) {
    return !(flags & (MF_BITMAP | MF_OWNERDRAW | MF_SEPARATOR)) && item && !IS_INTRESOURCE(item);
}

static BOOL WINAPI hk_AppendMenuA(HMENU m, UINT flags, UINT_PTR id, LPCSTR item) {
    if (!menu_text(flags, item)) return AppendMenuA(m, flags, id, item);
    Wide w;
    widen(&w, item, -1);
    log_ui("AppendMenuA", 0, NULL, "W", w.p, w.n);
    BOOL ok = AppendMenuW(m, flags, id, w.p);
    wfree(&w);
    return ok;
}

static BOOL WINAPI hk_InsertMenuA(HMENU m, UINT pos, UINT flags, UINT_PTR id, LPCSTR item) {
    if (!menu_text(flags, item)) return InsertMenuA(m, pos, flags, id, item);
    Wide w;
    widen(&w, item, -1);
    log_ui("InsertMenuA", 0, NULL, "W", w.p, w.n);
    BOOL ok = InsertMenuW(m, pos, flags, id, w.p);
    wfree(&w);
    return ok;
}

static BOOL WINAPI hk_ModifyMenuA(HMENU m, UINT pos, UINT flags, UINT_PTR id, LPCSTR item) {
    if (!menu_text(flags, item)) return ModifyMenuA(m, pos, flags, id, item);
    Wide w;
    widen(&w, item, -1);
    log_ui("ModifyMenuA", 0, NULL, "W", w.p, w.n);
    BOOL ok = ModifyMenuW(m, pos, flags, id, w.p);
    wfree(&w);
    return ok;
}

static int WINAPI hk_GetMenuStringA(HMENU m, UINT id, LPSTR buf, int cap, UINT flags) {
    int n = GetMenuStringW(m, id, NULL, 0, flags);
    if (n <= 0) return GetMenuStringA(m, id, buf, cap, flags);
    wchar_t *w = HeapAlloc(GetProcessHeap(), 0, (n + 1) * sizeof(wchar_t));
    n = GetMenuStringW(m, id, w, n + 1, flags);
    int k = buf && cap > 0 ? narrow(w, n, buf, cap, "GetMenuStringA") : narrow_len(w, n);
    log_ui("GetMenuStringA", 0, NULL, "W", w, n);
    HeapFree(GetProcessHeap(), 0, w);
    return k;
}

/* ---- translated resources ------------------------------------------------------------------- */

/* The exe's MENU, DIALOG and STRINGTABLE resources, rebuilt with Chinese text, live in this DLL
 * (tools/build_rsrc.py). A lookup in the exe that this DLL can answer is answered from here; MFC
 * loads dialogs with FindResource + LoadResource, so a handle from here must load from here too. */
static int ours(HMODULE h, LPCSTR name, LPCSTR type) {
    return (!h || h == g_exe) && FindResourceA(g_self, name, type);
}

/* Which dialog a template is: FindResource gives the id for its HRSRC, LoadResource its bytes. */
static struct { const void *key; int id; } g_tpl[32];
static LONG g_ntpl;

static void tpl_note(const void *key, int id) {
    if (!key) return;
    LONG i = InterlockedIncrement(&g_ntpl) - 1;
    g_tpl[i % 32].key = key;
    g_tpl[i % 32].id = id;
}

static int tpl_id(const void *key) {
    for (int i = 0; i < 32; i++)
        if (g_tpl[i].key == key) return g_tpl[i].id;
    return 0;
}

/* Pictures made from the exe's own (San6's toolbars and 登錄 icons with their Japanese lettering erased, San3's
 * brush labels) are not in this DLL: the installer writes them from the player's exe to <TAG>\bmp\<id>.bmp or
 * .ico, the bytes the resource would have (a .bmp is a BITMAPFILEHEADER and the resource, an .ico one image).
 * Read on first use, and lettered then if g_labels has labels for them; a missing or broken file leaves the
 * exe's own (Japanese) picture, and is logged once. A lookup answered from a file gets the entry's address as
 * its HRSRC and the bytes from LoadResource (LockResource returns its argument). */
typedef struct { LPCSTR type; WORD id; LONG state; const unsigned char *data; DWORD size; HICON icon; } Derived;
static Derived g_derived[] = {
#ifdef SAN6
    {RT_BITMAP, 125}, {RT_BITMAP, 146}, {RT_BITMAP, 147}, {RT_BITMAP, 148}, {RT_BITMAP, 151}, {RT_BITMAP, 170},
    {RT_BITMAP, 175}, {RT_BITMAP, 215}, {RT_BITMAP, 291}, {RT_BITMAP, 293}, {RT_BITMAP, 375},
    {RT_GROUP_ICON, 299}, {RT_GROUP_ICON, 300}, {RT_GROUP_ICON, 304}, {RT_GROUP_ICON, 324},
#endif
#ifdef SAN3
    {RT_BITMAP, 1661}, {RT_BITMAP, 1662}, {RT_BITMAP, 1663}, {RT_BITMAP, 1664},
#endif
    {NULL, 0}};

/* Labels drawn on an erased 4-bit picture (tools/san6_toolbars.py, san6_icons.py): the box the lettering may
 * take, twice the old lettering's centre, and the style: a black face with a 808080 shadow right and below, or
 * a white face with a black ring all round. Every label of a picture is drawn at one size: the largest of
 * 16-12 px at which each fits its box with its shadow or ring, in the game's text face (g_face, 細明體) without
 * smoothing, so from its bitmap strikes. Each is centred on the old lettering (floored), then moved inside
 * its box. The colours are the palette's own entries, so MFC's system-colour mapping still applies. */
typedef struct { LPCSTR type; WORD id; short x0, y0, x1, y1, cx2, cy2; BYTE white; const wchar_t *text; } Label;
#ifdef SAN6
#include "toolbar_labels.h"
#include "icon_labels.h"
#endif
static const Label g_labels[] = {
#ifdef SAN6
    TOOLBAR_LABELS ICON_LABELS
#endif
    {NULL, 0, 0, 0, 0, 0, 0, 0, 0, NULL}};

#define MASK_W 96
#define MASK_H 48
typedef struct { BYTE on[MASK_H][MASK_W]; int w, h; } Mask;

/* The ink of text at px, from its box's corner. */
static int ink_mask(const wchar_t *text, int px, Mask *m) {
    BITMAPINFO bi = {{sizeof(BITMAPINFOHEADER), MASK_W, -MASK_H, 1, 32, BI_RGB, 0, 0, 0, 0, 0}, {{0}}};
    void *bits = NULL;
    HDC dc = CreateCompatibleDC(NULL);
    HBITMAP bm = dc ? CreateDIBSection(dc, &bi, DIB_RGB_COLORS, &bits, NULL, 0) : NULL;
    HFONT f = CreateFontW(-px, 0, 0, 0, FW_NORMAL, 0, 0, 0, CHINESEBIG5_CHARSET, OUT_DEFAULT_PRECIS, CLIP_DEFAULT_PRECIS,
                          NONANTIALIASED_QUALITY, FIXED_PITCH | FF_MODERN, g_face);
    int ok = 0;
    if (bm && bits && f) {
        HGDIOBJ ob = SelectObject(dc, bm), of = SelectObject(dc, f);
        memset(bits, 0, MASK_W * MASK_H * 4);
        SetBkMode(dc, TRANSPARENT);
        SetTextColor(dc, RGB(255, 255, 255));
        TextOutW(dc, px / 2, px / 2, text, lstrlenW(text));
        GdiFlush();
        const DWORD *p = bits;
        int x0 = MASK_W, y0 = MASK_H, x1 = -1, y1 = -1;
        for (int y = 0; y < MASK_H; y++)
            for (int x = 0; x < MASK_W; x++)
                if (p[y * MASK_W + x] & 0xffffff) {
                    if (x < x0) x0 = x;
                    if (x > x1) x1 = x;
                    if (y < y0) y0 = y;
                    if (y > y1) y1 = y;
                }
        if (x1 >= 0) {
            memset(m->on, 0, sizeof m->on);
            for (int y = y0; y <= y1; y++)
                for (int x = x0; x <= x1; x++) m->on[y - y0][x - x0] = (p[y * MASK_W + x] & 0xffffff) != 0;
            m->w = x1 - x0 + 1, m->h = y1 - y0 + 1;
            ok = 1;
        }
        SelectObject(dc, of);
        SelectObject(dc, ob);
    }
    if (f) DeleteObject(f);
    if (bm) DeleteObject(bm);
    if (dc) DeleteDC(dc);
    return ok;
}

static int floor_half(int v) { return v >= 0 ? v / 2 : -((1 - v) / 2); }

static int palette_index(const RGBQUAD *pal, BYTE r, BYTE g, BYTE b) {
    for (int i = 0; i < 16; i++)
        if (pal[i].rgbRed == r && pal[i].rgbGreen == g && pal[i].rgbBlue == b) return i;
    return -1;
}

static int has_labels(LPCSTR type, WORD id) {
    for (const Label *l = g_labels; l->type; l++)
        if (l->type == type && l->id == id) return 1;
    return 0;
}

/* A copy of the 4-bit image dib (an icon's when icon: XOR rows then the AND mask) with its labels drawn; NULL if
 * it has none or they cannot be drawn. */
static unsigned char *letter(LPCSTR type, WORD id, const unsigned char *dib, DWORD size) {
    const Label *first = NULL;
    int n = 0;
    for (const Label *l = g_labels; l->type; l++)
        if (l->type == type && l->id == id) first = first ? first : l, n++;
    if (!n) return NULL;
    const BITMAPINFOHEADER *bh = (const BITMAPINFOHEADER *)dib;
    int icon = type == RT_GROUP_ICON, w = bh->biWidth, h = icon ? bh->biHeight / 2 : bh->biHeight;
    int stride = (w * 4 + 31) / 32 * 4, astride = (w + 31) / 32 * 4;
    if (bh->biBitCount != 4 || (bh->biClrUsed && bh->biClrUsed != 16) || h <= 0 ||
        bh->biSize + 64 + (DWORD)(stride + (icon ? astride : 0)) * h > size) {
        slog("picture %u: not a 4-bit image, left without lettering", id);
        return NULL;
    }
    const RGBQUAD *pal = (const RGBQUAD *)(dib + bh->biSize);
    int black = palette_index(pal, 0, 0, 0), grey = palette_index(pal, 128, 128, 128),
        white = palette_index(pal, 255, 255, 255);
    Mask *masks = HeapAlloc(GetProcessHeap(), HEAP_ZERO_MEMORY, n * sizeof *masks);
    unsigned char *out = HeapAlloc(GetProcessHeap(), 0, size);
    int px = 16;
    for (; masks && out && px >= 12; px--) {
        int fits = 1;
        for (int k = 0; k < n && fits; k++) {
            const Label *l = first + k;
            fits = ink_mask(l->text, px, &masks[k]) && masks[k].w + 1 + l->white <= l->x1 - l->x0 &&
                   masks[k].h + 1 + l->white <= l->y1 - l->y0;
        }
        if (fits) break;
    }
    if (px < 12 || black < 0 || white < 0 || (grey < 0 && !first->white)) {
        slog("picture %u: labels not drawn (%s)", id, px < 12 ? "no size fits" : "colours not in its palette");
        if (masks) HeapFree(GetProcessHeap(), 0, masks);
        if (out) HeapFree(GetProcessHeap(), 0, out);
        return NULL;
    }
    memcpy(out, dib, size);
    unsigned char *bits = out + bh->biSize + 64, *and = icon ? bits + stride * h : NULL;
    static const signed char shadow[3][2] = {{1, 0}, {0, 1}, {1, 1}};
    static const signed char ring[8][2] = {{-1, -1}, {0, -1}, {1, -1}, {-1, 0}, {1, 0}, {-1, 1}, {0, 1}, {1, 1}};
    for (int k = 0; k < n; k++) {
        const Label *l = first + k;
        const Mask *m = &masks[k];
        int ox = floor_half(l->cx2 - (m->w - 1)), oy = floor_half(l->cy2 - (m->h - 1));
        if (ox < l->x0 + l->white) ox = l->x0 + l->white;
        if (ox > l->x1 - 1 - m->w) ox = l->x1 - 1 - m->w;
        if (oy < l->y0 + l->white) oy = l->y0 + l->white;
        if (oy > l->y1 - 1 - m->h) oy = l->y1 - 1 - m->h;
        int nd = l->white ? 8 : 3;
        for (int pass = 0; pass < 2; pass++)
            for (int y = 0; y < m->h; y++)
                for (int x = 0; x < m->w; x++) {
                    if (!m->on[y][x]) continue;
                    for (int d = 0; d < (pass ? 1 : nd); d++) {
                        int dx = pass ? 0 : l->white ? ring[d][0] : shadow[d][0];
                        int dy = pass ? 0 : l->white ? ring[d][1] : shadow[d][1];
                        int mx = x + dx, my = y + dy, X = ox + mx, Y = oy + my;
                        if (!pass && mx >= 0 && my >= 0 && mx < m->w && my < m->h && m->on[my][mx]) continue;
                        if (X < 0 || Y < 0 || X >= w || Y >= h) continue;
                        int c = pass ? (l->white ? white : black) : (l->white ? black : grey);
                        unsigned char *b = bits + (h - 1 - Y) * stride + X / 2;
                        *b = X % 2 ? (*b & 0xf0) | c : (*b & 0x0f) | c << 4;
                        if (and) and[(h - 1 - Y) * astride + X / 8] &= ~(0x80 >> (X % 8));
                    }
                }
    }
    HeapFree(GetProcessHeap(), 0, masks);
    slog("picture %u: %d labels drawn at %d px", id, n, px);
    return out;
}

static int derived_parse(Derived *d, const unsigned char *f, DWORD n) {
    if (d->type == RT_BITMAP) {
        if (n < 14 + sizeof(BITMAPINFOHEADER) || f[0] != 'B' || f[1] != 'M' || *(DWORD *)(f + 14) != sizeof(BITMAPINFOHEADER))
            return 0;
        const BITMAPINFOHEADER *h = (const BITMAPINFOHEADER *)(f + 14);
        DWORD colours = h->biClrUsed ? h->biClrUsed : h->biBitCount <= 8 ? 1u << h->biBitCount : 0;
        unsigned long long need = sizeof *h + 4ull * colours +
            ((unsigned long long)h->biWidth * h->biBitCount + 31) / 32 * 4 * (h->biHeight < 0 ? -(long long)h->biHeight : h->biHeight);
        if (h->biWidth <= 0 || h->biCompression != BI_RGB || colours > 256 || need > n - 14) return 0;
        d->data = f + 14, d->size = n - 14;
        return 1;
    }
    if (n < 22 || *(WORD *)(f + 2) != 1 || *(WORD *)(f + 4) < 1) return 0; /* ICONDIR, then the first entry */
    DWORD size = *(DWORD *)(f + 14), off = *(DWORD *)(f + 18);
    if (off < 22 || off > n || size > n - off) return 0;
    d->data = f + off, d->size = size;
    return 1;
}

static Derived *derived(HMODULE h, LPCSTR name, LPCSTR type) {
    if ((h && h != g_exe) || !IS_INTRESOURCE(name)) return NULL;
    Derived *d = g_derived;
    while (d->type && !(d->type == type && d->id == (WORD)(UINT_PTR)name)) d++;
    if (!d->type) return NULL;
    EnterCriticalSection(&g_lock);
    if (!d->state) {
        const char *kind = type == RT_BITMAP ? "bmp" : "ico";
        wchar_t path[MAX_PATH];
        game_path(path, WTAG(TAG) L"\\bmp\\%u.%hs", d->id, kind);
        FILE *f = _wfopen(path, L"rb");
        unsigned char *buf = NULL;
        long n = -1;
        if (f && !fseek(f, 0, SEEK_END) && (n = ftell(f)) > 0 && !fseek(f, 0, SEEK_SET) &&
            (buf = HeapAlloc(GetProcessHeap(), 0, n)) && fread(buf, 1, n, f) == (size_t)n && derived_parse(d, buf, n)) {
            d->state = 1;
            slog("picture %u.%s: %ld bytes", d->id, kind, n);
            if (has_labels(d->type, d->id)) { /* blank buttons would be worse than the Japanese */
                const unsigned char *lettered = letter(d->type, d->id, d->data, d->size);
                if (lettered) d->data = lettered;
                else d->state = -1, slog("picture %u.%s: the game's own is used", d->id, kind);
            }
        } else {
            d->state = -1;
            if (buf) HeapFree(GetProcessHeap(), 0, buf);
            slog("picture %u.%s: %s; the game's own is used", d->id, kind, f ? "unreadable" : "missing");
        }
        if (f) fclose(f);
    }
    LeaveCriticalSection(&g_lock);
    return d->state > 0 ? d : NULL;
}

static Derived *derived_rsrc(HRSRC r) {
    Derived *d = (Derived *)r;
    return d >= g_derived && d < g_derived + sizeof g_derived / sizeof *g_derived && d->state > 0 ? d : NULL;
}

static HRSRC WINAPI hk_FindResourceA(HMODULE h, LPCSTR name, LPCSTR type) {
    Derived *d = derived(h, name, type);
    if (d) return (HRSRC)d;
    HRSRC r = FindResourceA(ours(h, name, type) ? g_self : h, name, type);
    if (type == (LPCSTR)RT_DIALOG && IS_INTRESOURCE(name)) tpl_note(r, (int)(UINT_PTR)name);
    return r;
}

static HGLOBAL WINAPI hk_LoadResource(HMODULE h, HRSRC r) {
    Derived *d = derived_rsrc(r);
    if (d) return (HGLOBAL)d->data;
    HGLOBAL g = LoadResource(in_self(r) ? g_self : h, r);
    int id = tpl_id(r);
    if (id) tpl_note(g, id);
    return g;
}

static DWORD WINAPI hk_SizeofResource(HMODULE h, HRSRC r) {
    Derived *d = derived_rsrc(r);
    return d ? d->size : SizeofResource(in_self(r) ? g_self : h, r);
}

/* LoadIcon's icons are shared and never destroyed, so one per id. */
static HICON WINAPI hk_LoadIconA(HINSTANCE h, LPCSTR name) {
    Derived *d = derived(h, name, (LPCSTR)RT_GROUP_ICON);
    if (d && !d->icon)
        d->icon = CreateIconFromResourceEx((BYTE *)d->data, d->size, TRUE, 0x00030000, 0, 0, LR_DEFAULTSIZE);
    if (d && d->icon) return d->icon;
    return LoadIconA(ours(h, name, (LPCSTR)RT_GROUP_ICON) ? g_self : h, name);
}

/* As LoadBitmap: a bitmap compatible with the screen. */
static HBITMAP WINAPI hk_LoadBitmapA(HINSTANCE h, LPCSTR name) {
    Derived *d = derived(h, name, (LPCSTR)RT_BITMAP);
    if (d) {
        const BITMAPINFO *bi = (const BITMAPINFO *)d->data;
        DWORD colours = bi->bmiHeader.biClrUsed ? bi->bmiHeader.biClrUsed
                        : bi->bmiHeader.biBitCount <= 8 ? 1u << bi->bmiHeader.biBitCount : 0;
        HDC dc = GetDC(NULL);
        HBITMAP bm = CreateDIBitmap(dc, &bi->bmiHeader, CBM_INIT, d->data + bi->bmiHeader.biSize + 4 * colours, bi,
                                    DIB_RGB_COLORS);
        ReleaseDC(NULL, dc);
        if (bm) return bm;
    }
    return LoadBitmapA(ours(h, name, (LPCSTR)RT_BITMAP) ? g_self : h, name);
}

static HMENU WINAPI hk_LoadMenuA(HINSTANCE h, LPCSTR name) {
    return LoadMenuA(ours(h, name, (LPCSTR)RT_MENU) ? g_self : h, name);
}

/* Strings reach the game in the inside encoding, like every other string it holds. */
static int WINAPI hk_LoadStringA(HINSTANCE h, UINT id, LPSTR buf, int cap) {
    LPCSTR block = MAKEINTRESOURCEA(id / 16 + 1);
    if (!ours(h, block, (LPCSTR)RT_STRING) || !buf || cap <= 0) return LoadStringA(h, id, buf, cap);
    const wchar_t *w;
    int n = LoadStringW(g_self, id, (LPWSTR)&w, 0);
    if (n <= 0) return LoadStringA(h, id, buf, cap);
    return narrow(w, n, buf, cap, "LoadStringA");
}

/* ---- dialog margins ------------------------------------------------------------------------- */

/* The width a dialog shows is Windows' and MFC's to decide, not the template's: a dialog bar floats in a
 * frame that hides some of its right edge. So once a dialog has been laid out, its margins are measured
 * as drawn: from the left of the area it shows to its leftmost control, and from its rightmost control to
 * the right of that area (controls at x <= 1 or reaching the right edge are pictures and frames, not
 * content). A dialog bar of ours whose right margin comes out narrower grows by the difference, through
 * MFC's own size for it, so every later layout keeps it. Every dialog's margins go to the log.
 * docs/notes/dialog-margins.md. */

typedef struct {
    HWND h;
    int id;      /* template resource id; 0 if not looked up through FindResource */
    int ours;    /* template served from this DLL */
    SIZE made;   /* window size at creation: what CDialogBar::Create keeps as m_sizeDefault */
    int pending; /* laid out since last measured */
    int grown;   /* grown once already */
    int logged[3]; /* client width and margins last logged */
} Dlg;
static Dlg g_dlgs[64];
static UINT_PTR g_fit_timer;
static VOID CALLBACK fit_all(HWND w, UINT m, UINT_PTR id, DWORD t);

/* San6WPK.exe's MFC 4.2: CWnd::FromHandlePermanent, and CControlBar's m_hWnd and m_sizeDefault. */
#define FROM_HANDLE_PERMANENT 0x2dd13e
static const unsigned char k_from_handle[] = {0x6a, 0x00, 0xe8, 0x60, 0xff, 0xff, 0xff, 0x8b, 0xc8, 0x33, 0xc0,
                                              0x85, 0xc9, 0x74, 0x0c, 0xff, 0x74, 0x24, 0x04, 0x83, 0xc1, 0x04};
#define CWND_HWND 0x1c
#define BAR_SIZE_DEFAULT 0x78

#ifdef SAN6
#define RVA_CHOICE_VTABLE 0x323888 /* the question-and-buttons popup's class */

/* The question-and-buttons popup's object if h is one, else NULL (from WM_INITDIALOG on: MFC attaches the
 * window to its object as it is made). */
static unsigned char *choice_of(HWND h) {
    unsigned char *f = (unsigned char *)g_exe + FROM_HANDLE_PERMANENT;
    if (!h || !class_is(h, "#32770") || !readable(f, sizeof k_from_handle) ||
        memcmp(f, k_from_handle, sizeof k_from_handle))
        return NULL;
    unsigned char *o = ((void *(WINAPI *)(HWND))f)(h);
    return o && readable(o, CHOICE_BUTTON_W + 8) && *(unsigned char **)o == (unsigned char *)g_exe + RVA_CHOICE_VTABLE
               ? o
               : NULL;
}
#endif

/* The dialog's statics and edits as their text stands once it is made (fixed_face). */
static void faces_of(HWND d, int id) {
    int n = 0;
    for (HWND k = GetWindow(d, GW_CHILD); k; k = GetWindow(k, GW_HWNDNEXT)) {
        if (!class_is(k, "Static") && !class_is(k, "Edit")) continue; /* the game's own controls are not asked */
        wchar_t w[256];
        w[GetWindowTextW(k, w, 256)] = 0;
        n += fixed_face(k, w);
    }
    static int logs;
    if (n && logs++ < 100) slog("dialog %d: %d statics and edits with figures in the fixed face", id, n);
}

static HWND WINAPI hk_CreateDialogIndirectParamA(HINSTANCE inst, LPCDLGTEMPLATEA t, HWND parent, DLGPROC proc, LPARAM lp) {
#ifdef WHOLE
    HWND h = wh_create_dialog(inst, t, parent, proc, lp);
#else
    HWND h = CreateDialogIndirectParamA(inst, t, parent, proc, lp);
#endif
    if (!h) return h;
    faces_of(h, tpl_id(t));
    Dlg *d = NULL;
    for (int i = 0; i < 64 && !d; i++)
        if (!g_dlgs[i].h || !IsWindow(g_dlgs[i].h)) d = &g_dlgs[i];
    if (!d) return h;
    RECT r;
    GetWindowRect(h, &r);
    *d = (Dlg){h, tpl_id(t), in_self(t), {r.right - r.left, r.bottom - r.top}, 1, 0, {-1}};
    if (!g_fit_timer) g_fit_timer = SetTimer(NULL, 0, 0, fit_all);
    return h;
}

/* A CDialogBar in a dock bar, floating or docked, grows by dx: its m_sizeDefault, then the frame lays
 * its bars out again. 0 if h is not one (code or object not as expected). */
static int grow_bar(Dlg *d, int dx) {
    HWND dock = GetParent(d->h), frame = dock ? GetParent(dock) : NULL;
    unsigned char *f = (unsigned char *)g_exe + FROM_HANDLE_PERMANENT;
    if (!frame || !class_is(dock, "AfxControlBar42s") || !readable(f, sizeof k_from_handle) ||
        memcmp(f, k_from_handle, sizeof k_from_handle))
        return 0;
    unsigned char *bar = ((void *(WINAPI *)(HWND))f)(d->h);
    if (!bar || !readable(bar, BAR_SIZE_DEFAULT + 8) || *(HWND *)(bar + CWND_HWND) != d->h) return 0;
    SIZE *size = (SIZE *)(bar + BAR_SIZE_DEFAULT);
    if (size->cx != d->made.cx || size->cy != d->made.cy) return 0;
    size->cx += dx;
    RECT c;
    GetClientRect(frame, &c);
    SendMessageA(frame, WM_SIZE, SIZE_RESTORED, MAKELPARAM(c.right, c.bottom)); /* CFrameWnd::OnSize: RecalcLayout */
    return 1;
}

static void fit(Dlg *d) {
    HWND h = d->h;
    LONG st = GetWindowLongA(h, GWL_STYLE);
    RECT c;
    if (!(st & WS_VISIBLE) || !GetClientRect(h, &c) || c.right <= 0) return;
    RECT shown = c; /* in h's client coordinates: what its ancestors leave visible */
    for (HWND w = h; GetWindowLongA(w, GWL_STYLE) & WS_CHILD;) {
        HWND p = GetParent(w);
        if (!p) break;
        RECT pc;
        GetClientRect(p, &pc);
        MapWindowPoints(p, h, (POINT *)&pc, 2);
        IntersectRect(&shown, &shown, &pc);
        w = p;
    }
    int left = c.right, right = 0;
    for (HWND k = GetWindow(h, GW_CHILD); k; k = GetWindow(k, GW_HWNDNEXT)) {
        RECT r;
        if (!(GetWindowLongA(k, GWL_STYLE) & WS_VISIBLE) || !GetWindowRect(k, &r)) continue;
        MapWindowPoints(NULL, h, (POINT *)&r, 2);
        if (r.left <= 1 || r.right >= c.right - 1 || r.right <= r.left) continue;
        if (r.left < left) left = r.left;
        if (r.right > right) right = r.right;
    }
    if (left >= right) return;
    int ml = left - shown.left, mr = shown.right - right, dx = ml - mr;
    char parent[64] = "";
    if (st & WS_CHILD) GetClassNameA(GetParent(h), parent, sizeof parent);
    const char *what = "";
    if (dx > 0 && d->ours && (st & WS_CHILD) && !d->grown) {
        d->grown = 1;
        what = grow_bar(d, dx) ? "; grows" : "; not a dialog bar in a dock bar, left as is";
    }
    int now[3] = {c.right, ml, mr};
    static int logs;
    if (memcmp(now, d->logged, sizeof now) && logs++ < 400)
        slog("dialog %d%s%s%s: client %ld wide, shows %ld..%ld, controls %d..%d, margins %d/%d%s", d->id,
             d->ours ? "" : " (template not from the DLL)", *parent ? " in " : "", parent, c.right, shown.left,
             shown.right, left, right, ml, mr, what);
    memcpy(d->logged, now, sizeof now);
}

static VOID CALLBACK fit_all(HWND w, UINT m, UINT_PTR id, DWORD t) {
    (void)w; (void)m; (void)t;
    KillTimer(NULL, id);
    g_fit_timer = 0;
    for (int i = 0; i < 64; i++) {
        Dlg *d = &g_dlgs[i];
        if (!d->h || !d->pending) continue;
        d->pending = 0;
        if (IsWindow(d->h)) fit(d);
        else d->h = NULL;
    }
}

/* Every message a game dialog hands on passes here: measure once the layout has settled. */
static void watch(HWND h, UINT m) {
    if (m != WM_WINDOWPOSCHANGED && m != WM_NCDESTROY) return;
    for (int i = 0; i < 64; i++) {
        if (g_dlgs[i].h != h) continue;
        if (m == WM_NCDESTROY) {
            g_dlgs[i].h = NULL;
            return;
        }
        g_dlgs[i].pending = 1;
        if (!g_fit_timer) g_fit_timer = SetTimer(NULL, 0, 0, fit_all);
        return;
    }
}

/* ---- file paths ----------------------------------------------------------------------------- */

/* Paths are game text too: the save folder 三國志Ⅵ with パワーアップキット sits in the exe as Shift-JIS,
 * which cp950 cannot read. Paths the game hands to an A file function are decoded and go to the W
 * function; paths Windows hands back are encoded, with run-time codes for characters that have no
 * inside code (codec_reserve), so they go out again unchanged. docs/notes/save-path.md. */

#define WPATH 1024
static LONG g_path_logs, g_recent_n;
static char g_recent[8][WPATH * 3 + 32]; /* the last paths, past the log's first 300, for on_fault */

static void log_path(const char *fn, const wchar_t *w, int n) {
    char u[WPATH * 3];
    utf8(w, n, u, sizeof u);
    if (InterlockedIncrement(&g_path_logs) <= 300) {
        slog("path %s %s", fn, u);
        return;
    }
    LONG k = InterlockedIncrement(&g_recent_n) & 7;
    snprintf(g_recent[k], sizeof g_recent[k], "%s %s", fn, u);
}

static wchar_t *wide_or_null(Wide *w, const char *s) {
    if (!s) return w->p = NULL;
    return widen(w, s, -1);
}

/* A path from the game as UTF-16; NULL stays NULL. */
static wchar_t *path_in(Wide *w, const char *fn, const char *s) {
    if (wide_or_null(w, s)) log_path(fn, w->p, w->n);
    return w->p;
}

/* Frees and keeps the W call's last error for the game. */
static void path_free(Wide *w) {
    DWORD e = GetLastError();
    if (w->p) wfree(w);
    SetLastError(e);
}

/* A path from Windows into a game buffer of cap bytes, written only if it fits with its NUL. Returns
 * its length in bytes without the NUL. */
static int path_out(const char *fn, const wchar_t *w, int n, char *out, int cap) {
    DWORD e = GetLastError();
    EnterCriticalSection(&g_lock);
    int full = codec_reserve((const u16 *)w, n) < 0;
    LeaveCriticalSection(&g_lock);
    if (full) slog("%s: run-time codes used up", fn);
    int need = narrow_len(w, n);
    if (out && cap > need) narrow(w, n, out, cap, fn);
    log_path(fn, w, n);
    SetLastError(e);
    return need;
}

/* The answer of a function that returns the length on success and, when the buffer is short, the
 * size it needs with the NUL. */
static DWORD path_answer(const char *fn, const wchar_t *w, DWORD n, char *buf, DWORD cap) {
    if (!n || n >= WPATH) return 0;
    DWORD need = (DWORD)path_out(fn, w, (int)n, buf, (int)cap);
    return need < cap ? need : need + 1;
}

/* <game>\<TAG>\<name> when the game opens <name> for reading from its own folder (or by a bare name)
 * and the patch has a replaced copy there (San3's SCEDATA*.S3); 0 otherwise. */
static int redirect(const wchar_t *name, DWORD acc, DWORD disp, wchar_t *out) {
    if (!name || (acc & (GENERIC_WRITE | GENERIC_ALL)) || disp != OPEN_EXISTING) return 0;
    const wchar_t *base = name;
    for (const wchar_t *p = name; *p; p++)
        if (*p == '\\' || *p == '/' || *p == ':') base = p + 1;
    if (!*base) return 0;
    int dl = lstrlenW(g_dir);
    if (dl <= 0) return 0;
    if (base != name && ((int)(base - name) - 1 != dl || _wcsnicmp(name, g_dir, dl))) return 0;
    _snwprintf(out, WPATH, L"%ls\\" WTAG(TAG) L"\\%ls", g_dir, base);
    out[WPATH - 1] = 0;
    DWORD at = GetFileAttributesW(out);
    return at != INVALID_FILE_ATTRIBUTES && !(at & FILE_ATTRIBUTE_DIRECTORY);
}

static HANDLE WINAPI hk_CreateFileA(LPCSTR name, DWORD acc, DWORD share, LPSECURITY_ATTRIBUTES sa, DWORD disp, DWORD fl,
                                   HANDLE tmpl) {
    Wide w;
    wchar_t alt[WPATH];
    path_in(&w, "CreateFileA", name);
    int moved = redirect(w.p, acc, disp, alt);
    HANDLE h = CreateFileW(moved ? alt : w.p, acc, share, sa, disp, fl, tmpl);
    if (moved) {
        char u[WPATH * 3];
        utf8(alt, -1, u, sizeof u);
        slog("CreateFileA redirected to %s: %s", u, h == INVALID_HANDLE_VALUE ? "FAILED" : "ok");
    }
    path_free(&w);
    return h;
}

static BOOL WINAPI hk_CreateDirectoryA(LPCSTR name, LPSECURITY_ATTRIBUTES sa) {
    Wide w;
    BOOL ok = CreateDirectoryW(path_in(&w, "CreateDirectoryA", name), sa);
    path_free(&w);
    return ok;
}

static DWORD WINAPI hk_GetFileAttributesA(LPCSTR name) {
    Wide w;
    DWORD r = GetFileAttributesW(path_in(&w, "GetFileAttributesA", name));
    path_free(&w);
    return r;
}

static BOOL WINAPI hk_DeleteFileA(LPCSTR name) {
    Wide w;
    BOOL ok = DeleteFileW(path_in(&w, "DeleteFileA", name));
    path_free(&w);
    return ok;
}

static BOOL WINAPI hk_MoveFileA(LPCSTR from, LPCSTR to) {
    Wide f, t;
    path_in(&f, "MoveFileA", from);
    BOOL ok = MoveFileW(f.p, path_in(&t, "MoveFileA", to));
    path_free(&f);
    path_free(&t);
    return ok;
}

static BOOL WINAPI hk_GetDiskFreeSpaceA(LPCSTR root, LPDWORD spc, LPDWORD bps, LPDWORD nfree, LPDWORD total) {
    Wide w;
    BOOL ok = GetDiskFreeSpaceW(path_in(&w, "GetDiskFreeSpaceA", root), spc, bps, nfree, total);
    path_free(&w);
    return ok;
}

static BOOL WINAPI hk_GetVolumeInformationA(LPCSTR root, LPSTR vol, DWORD nvol, LPDWORD serial, LPDWORD maxlen,
                                            LPDWORD flags, LPSTR fs, DWORD nfs) {
    Wide w;
    wchar_t wvol[MAX_PATH + 1], wfs[MAX_PATH + 1];
    BOOL ok = GetVolumeInformationW(path_in(&w, "GetVolumeInformationA", root), vol ? wvol : NULL, vol ? MAX_PATH + 1 : 0,
                                    serial, maxlen, flags, fs ? wfs : NULL, fs ? MAX_PATH + 1 : 0);
    path_free(&w);
    if (ok && ((vol && path_out("GetVolumeInformationA", wvol, lstrlenW(wvol), vol, (int)nvol) >= (int)nvol) ||
               (fs && path_out("GetVolumeInformationA", wfs, lstrlenW(wfs), fs, (int)nfs) >= (int)nfs))) {
        SetLastError(ERROR_BAD_LENGTH);
        ok = FALSE;
    }
    return ok;
}

/* The game has no FindNextFileA: only the first match comes back through here. */
static HANDLE WINAPI hk_FindFirstFileA(LPCSTR name, LPWIN32_FIND_DATAA fd) {
    Wide w;
    WIN32_FIND_DATAW fw;
    HANDLE h = FindFirstFileW(path_in(&w, "FindFirstFileA", name), &fw);
    path_free(&w);
    if (h == INVALID_HANDLE_VALUE) return h;
    memcpy(fd, &fw, offsetof(WIN32_FIND_DATAA, cFileName));
    fd->cAlternateFileName[0] = 0;
    path_out("FindFirstFileA", fw.cAlternateFileName, lstrlenW(fw.cAlternateFileName), fd->cAlternateFileName,
             sizeof fd->cAlternateFileName);
    if (path_out("FindFirstFileA", fw.cFileName, lstrlenW(fw.cFileName), fd->cFileName, MAX_PATH) >= MAX_PATH)
        lstrcpyA(fd->cFileName, fd->cAlternateFileName);
    return h;
}

static DWORD WINAPI hk_GetFullPathNameA(LPCSTR name, DWORD cap, LPSTR buf, LPSTR *part) {
    Wide in;
    wchar_t w[WPATH], *wpart = NULL;
    DWORD n = GetFullPathNameW(path_in(&in, "GetFullPathNameA", name), WPATH, w, &wpart);
    path_free(&in);
    DWORD r = path_answer("GetFullPathNameA", w, n, buf, cap);
    if (part && r && r < cap) *part = wpart ? buf + narrow_len(w, (int)(wpart - w)) : NULL;
    return r;
}

static DWORD WINAPI hk_GetShortPathNameA(LPCSTR name, LPSTR buf, DWORD cap) {
    Wide in;
    wchar_t w[WPATH];
    DWORD n = GetShortPathNameW(path_in(&in, "GetShortPathNameA", name), w, WPATH);
    path_free(&in);
    return path_answer("GetShortPathNameA", w, n, buf, cap);
}

static DWORD WINAPI hk_GetCurrentDirectoryA(DWORD cap, LPSTR buf) {
    wchar_t w[WPATH];
    return path_answer("GetCurrentDirectoryA", w, GetCurrentDirectoryW(WPATH, w), buf, cap);
}

static DWORD WINAPI hk_GetModuleFileNameA(HMODULE h, LPSTR buf, DWORD cap) {
    wchar_t w[WPATH];
    DWORD n = GetModuleFileNameW(h, w, WPATH);
    if (!n || n >= WPATH) return 0;
    DWORD need = (DWORD)path_out("GetModuleFileNameA", w, (int)n, buf, (int)cap);
    if (need < cap) return need;
    narrow(w, (int)n, buf, (int)cap, "GetModuleFileNameA"); /* truncated, as the A function does */
    SetLastError(ERROR_INSUFFICIENT_BUFFER);
    return cap;
}

static UINT WINAPI hk_GetTempFileNameA(LPCSTR dir, LPCSTR prefix, UINT unique, LPSTR buf) {
    Wide d, p;
    wchar_t w[MAX_PATH];
    path_in(&d, "GetTempFileNameA", dir);
    UINT r = GetTempFileNameW(d.p, wide_or_null(&p, prefix), unique, w);
    path_free(&d);
    path_free(&p);
    if (r) path_out("GetTempFileNameA", w, lstrlenW(w), buf, MAX_PATH);
    return r;
}

/* The game's 文件 (My Documents) folder; the save folder is built on it. */
static BOOL WINAPI hk_SHGetPathFromIDListA(PCIDLIST_ABSOLUTE id, LPSTR buf) {
    wchar_t w[MAX_PATH];
    if (!SHGetPathFromIDListW(id, w)) return FALSE;
    return path_out("SHGetPathFromIDListA", w, lstrlenW(w), buf, MAX_PATH) < MAX_PATH;
}

/* The CRT's system(): the game makes its save folder with mkdir "<文件>\KOEI\35th\三國志Ⅵ with ...\". */
static BOOL WINAPI hk_CreateProcessA(LPCSTR app, LPSTR cmd, LPSECURITY_ATTRIBUTES pa, LPSECURITY_ATTRIBUTES ta,
                                     BOOL inherit, DWORD fl, LPVOID env, LPCSTR dir, LPSTARTUPINFOA si,
                                     LPPROCESS_INFORMATION pi) {
    Wide a, c, d, desk, title;
    STARTUPINFOW sw;
    memcpy(&sw, si, sizeof sw); /* the same layout: only the string pointers differ */
    sw.cb = sizeof sw;
    sw.lpReserved = NULL;
    sw.lpDesktop = wide_or_null(&desk, si->lpDesktop);
    sw.lpTitle = wide_or_null(&title, si->lpTitle);
    path_in(&a, "CreateProcessA", app);
    path_in(&c, "CreateProcessA", cmd);
    BOOL ok = CreateProcessW(a.p, c.p, pa, ta, inherit, fl, env, path_in(&d, "CreateProcessA", dir), &sw, pi);
    path_free(&a);
    path_free(&c);
    path_free(&d);
    path_free(&desk);
    path_free(&title);
    return ok;
}

/* ---- San6: Japanese-only assumptions of the game -------------------------------------------- */
#if defined(SAN6) || defined(SAN3)
/* The game's C library takes its multibyte code page from GetACP at start-up (_setmbcp(-3)), and its
 * _ismbcl1/_ismbcl2/_ismbchira/_ismbckata and _ismbslead/_ismbstrail answer as for 932 only under 932:
 * on a Chinese system (950) San6 refused every character of a new officer's name (RVA
 * 0x195F37..0x59607E, 名前には漢字・ひらがな・カタカナのみ), San3 put the name back (0x440330: each byte
 * a lead or trail byte, else the last good name). The games were written for 932, as on a Japanese
 * Windows. */
static UINT WINAPI hk_GetACP(void) { return 932; }

#ifdef SAN6
#define RVA_SETMBCP 0x2CDF88
#define RVA_MBCODEPAGE 0x41F55C
static const unsigned char SETMBCP_HEAD[] = {0x55, 0x8B, 0xEC, 0x83, 0xEC, 0x18, 0x53, 0x56, 0x57, 0x6A, 0x19};
#else
#define RVA_SETMBCP 0xA01A3
#define RVA_MBCODEPAGE 0x109768
static const unsigned char SETMBCP_HEAD[] = {0x6A, 0x14, 0x68, 0x68, 0x92, 0x4D, 0x00, 0xE8};
#endif

/* Once .text is decrypted: if the library started before the GetACP hook took, set 932 again. */
static int crt_cp932(void) {
    unsigned char *f = (unsigned char *)g_exe + RVA_SETMBCP;
    int *cp = (int *)((unsigned char *)g_exe + RVA_MBCODEPAGE);
    if (!readable(f, sizeof SETMBCP_HEAD) || memcmp(f, SETMBCP_HEAD, sizeof SETMBCP_HEAD)) return 0;
    int was = *cp;
    if (was != 932) ((int(__cdecl *)(int))f)(932);
    slog("C library code page %d (was %d)", *cp, was);
    return 1;
}
#endif

#ifdef SAN6

/* The name check's last test (RVA 0x196051, call _ismbckata) also accepts a 字碼表 code that stands for
 * a Han character, so names with characters cp932 lacks (黃 吳 …) pass like cp932 kanji. */
#define RVA_NAME_KATA_CALL 0x196051
#define RVA_ISMBCKATA 0x2CE3F4
static int __cdecl name_char_ok(unsigned c) {
    if (((int(__cdecl *)(unsigned))((unsigned char *)g_exe + RVA_ISMBCKATA))(c)) return 1;
    unsigned char b[2] = {(unsigned char)(c >> 8), (unsigned char)c};
    u16 w[4];
    int n = codec_decode(b, 2, w, 4, NULL, NULL);
    return n == 1 && ((w[0] >= 0x3400 && w[0] <= 0x9FFF) || (w[0] >= 0xF900 && w[0] <= 0xFAFF));
}

static void patch_name_check(void) {
    static LONG done;
    unsigned char *p = (unsigned char *)g_exe + RVA_NAME_KATA_CALL;
    if (done || !readable(p, 5) || p[0] != 0xE8) return;
    unsigned char *to = p + 5 + *(LONG *)(p + 1);
    if (to == (unsigned char *)name_char_ok) { done = 1; return; }
    if (to != (unsigned char *)g_exe + RVA_ISMBCKATA) return;  /* not decrypted yet, or another exe */
    DWORD old;
    VirtualProtect(p, 5, PAGE_EXECUTE_READWRITE, &old);
    *(LONG *)(p + 1) = (LONG)((unsigned char *)name_char_ok - (p + 5));
    VirtualProtect(p, 5, old, &old);
    FlushInstructionCache(GetCurrentProcess(), p, 5);
    done = 1;
    slog("name check: 字碼表 Han characters accepted");
}

/* Three selection lists show a ﾙﾋﾞ column (the kana reading). Each keeps its column ids in a dword array on
 * the list object, read by its column setup, its cell filler and its click sort; the setup's two calls go
 * through a wrapper that first drops the reading id from the array, so the three agree without it. */
static const struct { DWORD call[2], setup, at; unsigned max; LONG end, ruby; } g_ruby_lists[] = {
    {{0x16B8B, 0x16E20}, 0x174F0, 0x1F4, 0x5F, -1, 4},      /* 武將選擇 */
    {{0x23B49B, 0x23B730}, 0x23BAC0, 0x100, 0x22, 0x23, 2}, /* 將軍位選擇 */
    {{0x27C60B, 0x27C8A0}, 0x27CC30, 0x1A8, 0x4C, 0x4D, 2}, /* 都市選擇 */
};

/* a without id; the ids after it move down and the end mark stays. */
static void drop_id(LONG *a, unsigned max, LONG end, LONG id) {
    unsigned j = 0;
    for (unsigned i = 0; i < max; i++) {
        LONG v = a[i];
        if (v != id) a[j++] = v;
        if (v == end) return;
    }
    if (j < max) a[j] = end;
}

static int ruby_dropped(unsigned k, void *list) {
    drop_id((LONG *)((char *)list + g_ruby_lists[k].at), g_ruby_lists[k].max, g_ruby_lists[k].end,
            g_ruby_lists[k].ruby);
    return ((int(__fastcall *)(void *, void *))((unsigned char *)g_exe + g_ruby_lists[k].setup))(list, NULL);
}

static int __fastcall bsel_columns(void *list, void *edx) { (void)edx; return ruby_dropped(0, list); }
static int __fastcall sgsel_columns(void *list, void *edx) { (void)edx; return ruby_dropped(1, list); }
static int __fastcall tsel_columns(void *list, void *edx) { (void)edx; return ruby_dropped(2, list); }
static int(__fastcall *const g_ruby_wrap[])(void *, void *) = {bsel_columns, sgsel_columns, tsel_columns};

/* Sends the call at rva to wrap if it goes to the game's function at rva to; 1 if it goes to wrap now. */
static unsigned call_through(DWORD rva, DWORD to, void *wrap) {
    unsigned char *p = (unsigned char *)g_exe + rva;
    if (!readable(p, 5) || p[0] != 0xE8) return 0;
    unsigned char *was = p + 5 + *(LONG *)(p + 1);
    if (was == (unsigned char *)wrap) return 1;
    if (was != (unsigned char *)g_exe + to) return 0;
    DWORD old;
    VirtualProtect(p, 5, PAGE_EXECUTE_READWRITE, &old);
    *(LONG *)(p + 1) = (LONG)((unsigned char *)wrap - (p + 5));
    VirtualProtect(p, 5, old, &old);
    FlushInstructionCache(GetCurrentProcess(), p, 5);
    return 1;
}

/* How many of the 6 setup calls go through the wrappers now. */
static unsigned patch_ruby_columns(void) {
    unsigned n = 0;
    for (unsigned k = 0; k < 3; k++)
        for (unsigned c = 0; c < 2; c++)
            n += call_through(g_ruby_lists[k].call[c], g_ruby_lists[k].setup, (void *)g_ruby_wrap[k]);
    return n;
}

#include "strokes.h"

/* A click on a column header sorts the list by its cells: numbers as numbers (ids too), other text with strcmp
 * (0x6CDA80). Columns of names (officers, rulers, cities, places, items, units) went in code or id order; they
 * go by strokes instead. Columns of ranks the game compares as text go by rank instead: a rank's 番号 is its
 * id, 0 the highest (大將軍, 皇帝), so they go as 番号 reversed, the order the game gives the ranks it compares
 * as numbers (武將's 將軍位 0x38 - id, 勢力's 官爵 0x15 - id). Each list's compare, called once from its
 * ListView callback, goes through name_order, which leaves the other columns to the game.
 * {call, compare, cell text, name ids, rank ids (0 for none: no list ranks its column 0)}; each id is a
 * column id of the list, named by its header. */
static const struct { DWORD call, compare, text; signed char names[10], ranks[2]; } g_name_sorts[] = {
    {0x16AB2, 0x173F0, 0x0DECE, {1, 3, 37, 38, -1}},         /* 武將: 名前, 字, 所在, 所屬 */
    {0x23B3C2, 0x23B9C0, 0x24AB7C, {5, -1}, {1, 33}},        /* 將軍位: 武將; ranks 名前, 名前 with 將軍 */
    {0x27C532, 0x27CB30, 0x2768A5, {1, 22, 25, -1}},         /* 都市: 名前, 所屬, 太守 */
    {0x554AC, 0x55A70, 0x5664C, {1, 3, -1}},                 /* 皇帝: 名前, 所在 */
    /* 軍團: 軍團長, 參軍, the 4 武將, 所屬, 出陣都市, 遠征先 */
    {0x7384C, 0x73E50, 0x7D25F, {2, 3, 4, 5, 6, 7, 10, 11, 12, -1}},
    /* 部隊: 部隊長, 軍團長, 參軍, 所在, 所屬, 所屬軍團, and 41, an officer's name under no header */
    {0x8A702, 0x8ACC0, 0x98C81, {0, 1, 2, 3, 4, 16, 41, -1}},
    {0x10AE8C, 0x10B490, 0xE2E0A, {1, 7, -1}},               /* 寶物: 名前, 所有 */
    /* 勢力: 群雄名, 軍師, 本據, 討伐相手, 從屬先, 皇帝, 勢力名, 所在 */
    {0x153172, 0x153770, 0x14A2EA, {1, 9, 13, 14, 17, 31, 93, 94, -1}},
    {0x2163CC, 0x2169D0, 0x1B6F5B, {2, -1}, {1}},            /* 官爵: 群雄名; rank 名前 */
    {0x24C1BC, 0x24C790, 0x238599, {1, -1}},                 /* 港、關、戰場: 名前 */
};
#define NAME_SORTS (sizeof g_name_sorts / sizeof *g_name_sorts)

typedef const char *(__attribute__((thiscall)) *CellText)(void *row, int column);
typedef int(__cdecl *Compare)(void *a, void *b, int column);

static int __cdecl name_order(void *a, void *b, int column) {
    DWORD from = (DWORD)((unsigned char *)__builtin_return_address(0) - 5 - (unsigned char *)g_exe);
    unsigned k = 0;
    while (g_name_sorts[k].call != from) k++; /* only the table's calls come here */
    unsigned char *exe = (unsigned char *)g_exe;
    Compare compare = (Compare)(exe + g_name_sorts[k].compare);
    const signed char *rank = g_name_sorts[k].ranks;
    if (column && (rank[0] == column || rank[1] == column)) return -compare(a, b, 0);
    const signed char *id = g_name_sorts[k].names;
    while (*id >= 0 && *id != column) id++;
    if (*id < 0) return compare(a, b, column);
    CellText text = (CellText)(exe + g_name_sorts[k].text);
    char sa[32], sb[32];
    lstrcpynA(sa, text(a, column), sizeof sa); /* copied first: some cells are written in one shared buffer */
    lstrcpynA(sb, text(b, column), sizeof sb);
    return by_strokes(sa, sb);
}

/* How many of the lists sort names by strokes now. */
static unsigned patch_name_sorts(void) {
    unsigned n = 0;
    for (unsigned k = 0; k < NAME_SORTS; k++)
        n += call_through(g_name_sorts[k].call, g_name_sorts[k].compare, (void *)name_order);
    return n;
}

/* Bytes of .text changed as the 繁中光碟版 has them: {rva, length, Steam bytes, ours}. Each is written only
 * while the Steam bytes are there (after SteamStub has decrypted .text). */
static const struct { DWORD rva; unsigned n; unsigned char jp[5], tc[5]; } g_san6_code[] = {
    /* the city panel's territory arrows: the CD puts them right against the 8 command buttons (-24 and
     * +256 from the buttons' left), Steam 8 px further out (-32, +264), past the panel's edges at its
     * CD width (dialog 277) */
    {0x10F1AE, 3, {0x83, 0xE8, 0x20}, {0x83, 0xE8, 0x18}},
    {0x10F1F6, 5, {0x05, 0x08, 0x01, 0x00, 0x00}, {0x05, 0x00, 0x01, 0x00, 0x00}},
};

/* The choice popup's widest-label loop (0x635BD3) asks each label's length (CString::GetLength): a translated
 * label answers its Japanese label's, so the button is as wide as the Japanese made it. */
#define RVA_CHOICE_LABEL_LENGTH 0x235C04
#define RVA_CSTRING_LENGTH 0x3970
static int __fastcall choice_label_length(const char *const *label, void *edx) {
    (void)edx;
    int n = lstrlenA(*label);
    for (unsigned i = 0; i < sizeof g_choice_labels / sizeof *g_choice_labels; i++)
        if (!strcmp(*label, g_choice_labels[i].tc)) return g_choice_labels[i].jp > n ? g_choice_labels[i].jp : n;
    return n;
}

static void san6_code(void) {
    static LONG done;
    if (done) return;
    patch_name_check();
    unsigned ruby = patch_ruby_columns(), sorts = patch_name_sorts(), ok = 0;
    unsigned labels = call_through(RVA_CHOICE_LABEL_LENGTH, RVA_CSTRING_LENGTH, (void *)choice_label_length);
    for (unsigned i = 0; i < sizeof g_san6_code / sizeof *g_san6_code; i++) {
        unsigned char *p = (unsigned char *)g_exe + g_san6_code[i].rva;
        unsigned n = g_san6_code[i].n;
        if (!readable(p, n)) continue;
        if (!memcmp(p, g_san6_code[i].tc, n)) { ok++; continue; }
        if (memcmp(p, g_san6_code[i].jp, n)) continue;
        DWORD old;
        VirtualProtect(p, n, PAGE_EXECUTE_READWRITE, &old);
        memcpy(p, g_san6_code[i].tc, n);
        VirtualProtect(p, n, old, &old);
        FlushInstructionCache(GetCurrentProcess(), p, n);
        ok++;
    }
    if (ok == sizeof g_san6_code / sizeof *g_san6_code) {
        InterlockedExchange(&done, 1);
        crt_cp932();
        slog("san6 code: %u sites as the CD; reading columns dropped at %u of 6 list setups; names by strokes in "
             "%u of %u lists; choice buttons by the Japanese labels: %u", ok, ruby, sorts, (unsigned)NAME_SORTS,
             labels);
    }
}

/* The name boxes (an Edit subclass, vtable RVA 0x3196F0) get an input context of the game's own
 * (ImmCreateContext) to switch the Japanese IME on and off; Chinese IMEs of today (TSF) work only in
 * the window's default context, so they could not be switched on there. The default context stays,
 * and the game's NULL association on detach is dropped too. */
/* The game opens and closes its own context on focus (WM_SETFOCUS/WM_KILLFOCUS of the box); that
 * context is no longer the box's, so each call on it goes to the context of the box it was made for. */
static struct { HIMC game; HWND box; } g_ctx[16];

static HIMC box_ctx(HIMC c, HWND *box) {
    for (int i = 0; i < 16; i++)
        if (c && g_ctx[i].game == c && IsWindow(g_ctx[i].box)) {
            *box = g_ctx[i].box;
            return ImmGetContext(*box);
        }
    return NULL;
}

static BOOL WINAPI hk_ImmSetOpenStatus(HIMC c, BOOL open) {
    HWND box;
    HIMC b = box_ctx(c, &box);
    if (!b) return ImmSetOpenStatus(c, open);
    BOOL ok = ImmSetOpenStatus(b, open);
    ImmReleaseContext(box, b);
    return ok;
}

static BOOL WINAPI hk_ImmSetCompositionWindow(HIMC c, LPCOMPOSITIONFORM f) {
    HWND box;
    HIMC b = box_ctx(c, &box);
    if (!b) return ImmSetCompositionWindow(c, f);
    BOOL ok = ImmSetCompositionWindow(b, f);
    ImmReleaseContext(box, b);
    return ok;
}

static HIMC WINAPI hk_ImmAssociateContext(HWND h, HIMC c) {
    if (c) {
        int free = -1, i;
        for (i = 0; i < 16; i++) {
            if (g_ctx[i].box == h) break;
            if (free < 0 && (!g_ctx[i].box || !IsWindow(g_ctx[i].box))) free = i;
        }
        if (i == 16) i = free;
        if (i >= 0) { g_ctx[i].game = c; g_ctx[i].box = h; }
    }
    BOOL ok = ImmAssociateContextEx(h, NULL, IACE_DEFAULT);
    slog("ime: associate hwnd=%p game ctx=%p -> default (%d), now ctx=%p", (void *)h, (void *)c, ok, (void *)ImmGetContext(h));
    return NULL;
}

/* The game asks whether its own context is open; the answer is the name box's. */
static BOOL WINAPI hk_ImmGetOpenStatus(HIMC c) {
    HWND box;
    HIMC b = box_ctx(c, &box);
    if (!b) return ImmGetOpenStatus(c);
    BOOL open = ImmGetOpenStatus(b);
    ImmReleaseContext(box, b);
    return open;
}
#endif

/* ---- import table patch --------------------------------------------------------------------- */

#ifdef PROXY_DDRAW
DWORD WINAPI px_timeGetTime(void);
#endif
typedef struct { const char *dll, *name; void *hook; void *orig; } Hook;
static Hook g_hooks[] = {
#ifdef PROXY_DDRAW
    /* As ddraw.dll the proxy is not the exe's winmm: reach timeGetTime through the import table. */
    {"winmm.dll", "timeGetTime", px_timeGetTime},
#endif
#if defined(VIEW) && defined(PROXY_DDRAW)
    {"winmm.dll", "mciSendCommandA", hk_mciSendCommandA},
#endif
    {"kernel32.dll", "GetTickCount", hk_GetTickCount},
    {"kernel32.dll", "Sleep", hk_Sleep},
    {"kernel32.dll", "SleepEx", hk_SleepEx},
    {"kernel32.dll", "WaitForSingleObject", hk_WaitForSingleObject},
    {"user32.dll", "SetTimer", hk_SetTimer},
    {"user32.dll", "KillTimer", hk_KillTimer},
#if defined(SAN6) || defined(SAN3)
    {"kernel32.dll", "GetACP", hk_GetACP},
#endif
#ifdef SAN6
    {"imm32.dll", "ImmAssociateContext", hk_ImmAssociateContext},
    {"imm32.dll", "ImmGetOpenStatus", hk_ImmGetOpenStatus},
    {"imm32.dll", "ImmSetOpenStatus", hk_ImmSetOpenStatus},
    {"imm32.dll", "ImmSetCompositionWindow", hk_ImmSetCompositionWindow},
#endif
    {"gdi32.dll", "CreateFontA", hk_CreateFontA},
    {"gdi32.dll", "CreateFontIndirectA", hk_CreateFontIndirectA},
    {"gdi32.dll", "TextOutA", hk_TextOutA},
    {"gdi32.dll", "ExtTextOutA", hk_ExtTextOutA},
    {"gdi32.dll", "GetTextExtentPoint32A", hk_GetTextExtentPoint32A},
    {"gdi32.dll", "GetTextExtentPointA", hk_GetTextExtentPointA},
    {"gdi32.dll", "GetCharWidthA", hk_GetCharWidthA},
    {"user32.dll", "TabbedTextOutA", hk_TabbedTextOutA},
    {"user32.dll", "DrawTextA", hk_DrawTextA},
    {"user32.dll", "RegisterClassA", hk_RegisterClassA},
    {"user32.dll", "DialogBoxParamA", hk_DialogBoxParamA},
#ifdef VIEW
    {"user32.dll", "GetClientRect", hk_GetClientRect},
    {"user32.dll", "GetWindowRect", hk_GetWindowRect},
    {"user32.dll", "SetWindowPos", hk_SetWindowPos},
    {"user32.dll", "MoveWindow", hk_MoveWindow},
    {"user32.dll", "InvalidateRect", hk_InvalidateRect},
    {"user32.dll", "BeginPaint", hk_BeginPaint},
    {"user32.dll", "ScreenToClient", hk_ScreenToClient},
    {"user32.dll", "ClientToScreen", hk_ClientToScreen},
    {"gdi32.dll", "BitBlt", hk_BitBlt},
    {"gdi32.dll", "PatBlt", hk_PatBlt},
    {"gdi32.dll", "StretchDIBits", hk_StretchDIBits},
    {"user32.dll", "FillRect", hk_FillRect},
    {"user32.dll", "InvertRect", hk_InvertRect},
    {"user32.dll", "DrawFocusRect", hk_DrawFocusRect},
    {"user32.dll", "ScrollWindow", hk_ScrollWindow},
    {"user32.dll", "ScrollWindowEx", hk_ScrollWindowEx},
    {"user32.dll", "ValidateRect", hk_ValidateRect},
    {"user32.dll", "RedrawWindow", hk_RedrawWindow},
    {"user32.dll", "MapWindowPoints", hk_MapWindowPoints},
    {"gdi32.dll", "SetViewportOrgEx", hk_SetViewportOrgEx},
    {"gdi32.dll", "OffsetViewportOrgEx", hk_OffsetViewportOrgEx},
    {"gdi32.dll", "GetClipBox", hk_GetClipBox},
    {"gdi32.dll", "IntersectClipRect", hk_IntersectClipRect},
    {"gdi32.dll", "ExcludeClipRect", hk_ExcludeClipRect},
    {"gdi32.dll", "RectVisible", hk_RectVisible},
    {"gdi32.dll", "PtVisible", hk_PtVisible},
    {"gdi32.dll", "DPtoLP", hk_DPtoLP},
    {"gdi32.dll", "LPtoDP", hk_LPtoDP},
    {"gdi32.dll", "SelectClipRgn", hk_SelectClipRgn},
#endif
#if defined(SAN5) || defined(SAN6)
    {"gdi32.dll", "GetTextMetricsA", hk_GetTextMetricsA},
#endif
#ifdef WHOLE
    {"user32.dll", "GetClientRect", wh_GetClientRect},
    {"user32.dll", "GetWindowRect", wh_GetWindowRect},
    {"user32.dll", "SetWindowPos", wh_SetWindowPos},
    {"user32.dll", "MoveWindow", wh_MoveWindow},
    {"user32.dll", "DeferWindowPos", wh_DeferWindowPos},
    {"user32.dll", "ScreenToClient", wh_ScreenToClient},
    {"user32.dll", "ClientToScreen", wh_ClientToScreen},
    {"user32.dll", "MapWindowPoints", wh_MapWindowPoints},
    {"user32.dll", "GetCursorPos", wh_GetCursorPos},
    {"user32.dll", "GetMessagePos", wh_GetMessagePos},
    {"user32.dll", "ChildWindowFromPoint", wh_ChildWindowFromPoint},
    {"user32.dll", "GetWindowPlacement", wh_GetWindowPlacement},
    {"user32.dll", "SetWindowPlacement", wh_SetWindowPlacement},
    {"user32.dll", "AdjustWindowRectEx", wh_AdjustWindowRectEx},
    {"user32.dll", "GetSystemMetrics", wh_GetSystemMetrics},
    {"user32.dll", "SystemParametersInfoA", wh_SystemParametersInfoA},
    {"user32.dll", "InvalidateRect", wh_InvalidateRect},
    {"user32.dll", "ValidateRect", wh_ValidateRect},
    {"user32.dll", "RedrawWindow", wh_RedrawWindow},
    {"user32.dll", "ScrollWindow", wh_ScrollWindow},
    {"user32.dll", "ScrollWindowEx", wh_ScrollWindowEx},
    {"user32.dll", "BeginPaint", wh_BeginPaint},
    {"user32.dll", "GetDC", wh_GetDC},
    {"user32.dll", "GetWindowDC", wh_GetWindowDC},
    {"user32.dll", "SetWindowLongA", wh_SetWindowLongA},
    {"user32.dll", "GetWindowLongA", wh_GetWindowLongA},
    {"user32.dll", "GetClassLongA", wh_GetClassLongA},
    {"user32.dll", "GetClassInfoA", wh_GetClassInfoA},
    {"user32.dll", "GetClassInfoExA", wh_GetClassInfoExA},
    {"user32.dll", "PostMessageA", wh_PostMessageA},
    {"user32.dll", "TrackPopupMenu", wh_TrackPopupMenu},
    {"gdi32.dll", "SelectClipRgn", wh_SelectClipRgn},
    {"gdi32.dll", "ExtSelectClipRgn", wh_ExtSelectClipRgn},
    {"gdi32.dll", "SetViewportOrgEx", wh_SetViewportOrgEx},
    {"gdi32.dll", "OffsetViewportOrgEx", wh_OffsetViewportOrgEx},
    {"gdi32.dll", "DPtoLP", wh_DPtoLP},
    {"gdi32.dll", "LPtoDP", wh_LPtoDP},
    {"gdi32.dll", "GetDeviceCaps", wh_GetDeviceCaps},
    {"gdi32.dll", "DeleteObject", wh_DeleteObject},
#endif
    {"user32.dll", "GrayStringA", hk_GrayStringA},
    {"user32.dll", "SetWindowTextA", hk_SetWindowTextA},
    {"user32.dll", "SetDlgItemTextA", hk_SetDlgItemTextA},
    {"user32.dll", "SetDlgItemInt", hk_SetDlgItemInt},
    {"user32.dll", "GetWindowTextA", hk_GetWindowTextA},
    {"user32.dll", "GetWindowTextLengthA", hk_GetWindowTextLengthA},
    {"user32.dll", "GetDlgItemTextA", hk_GetDlgItemTextA},
    {"user32.dll", "SendMessageA", hk_SendMessageA},
    {"user32.dll", "SendDlgItemMessageA", hk_SendDlgItemMessageA},
    {"user32.dll", "CallWindowProcA", hk_CallWindowProcA},
    {"user32.dll", "DefWindowProcA", hk_DefWindowProcA},
    {"user32.dll", "DefDlgProcA", hk_DefDlgProcA},
    {"user32.dll", "CreateWindowExA", hk_CreateWindowExA},
    {"user32.dll", "CreateDialogIndirectParamA", hk_CreateDialogIndirectParamA},
    {"user32.dll", "MessageBoxA", hk_MessageBoxA},
    {"user32.dll", "AppendMenuA", hk_AppendMenuA},
    {"user32.dll", "InsertMenuA", hk_InsertMenuA},
    {"user32.dll", "ModifyMenuA", hk_ModifyMenuA},
    {"user32.dll", "GetMenuStringA", hk_GetMenuStringA},
    {"kernel32.dll", "FindResourceA", hk_FindResourceA},
    {"kernel32.dll", "LoadResource", hk_LoadResource},
    {"kernel32.dll", "SizeofResource", hk_SizeofResource},
    {"user32.dll", "LoadMenuA", hk_LoadMenuA},
    {"user32.dll", "LoadBitmapA", hk_LoadBitmapA},
    {"user32.dll", "LoadIconA", hk_LoadIconA},
    {"user32.dll", "LoadStringA", hk_LoadStringA},
    {"kernel32.dll", "CreateFileA", hk_CreateFileA},
    {"kernel32.dll", "CreateDirectoryA", hk_CreateDirectoryA},
    {"kernel32.dll", "GetFileAttributesA", hk_GetFileAttributesA},
    {"kernel32.dll", "DeleteFileA", hk_DeleteFileA},
    {"kernel32.dll", "MoveFileA", hk_MoveFileA},
    {"kernel32.dll", "GetDiskFreeSpaceA", hk_GetDiskFreeSpaceA},
    {"kernel32.dll", "GetVolumeInformationA", hk_GetVolumeInformationA},
    {"kernel32.dll", "FindFirstFileA", hk_FindFirstFileA},
    {"kernel32.dll", "GetFullPathNameA", hk_GetFullPathNameA},
    {"kernel32.dll", "GetShortPathNameA", hk_GetShortPathNameA},
    {"kernel32.dll", "GetCurrentDirectoryA", hk_GetCurrentDirectoryA},
    {"kernel32.dll", "GetModuleFileNameA", hk_GetModuleFileNameA},
    {"kernel32.dll", "GetTempFileNameA", hk_GetTempFileNameA},
    {"kernel32.dll", "CreateProcessA", hk_CreateProcessA},
    {"shell32.dll", "SHGetPathFromIDListA", hk_SHGetPathFromIDListA},
};
#define NHOOKS (sizeof g_hooks / sizeof g_hooks[0])

/* Idempotent: an entry already pointing at our hook no longer matches orig and is left alone. */
static int patch_iat(HMODULE mod) {
    unsigned char *base = (unsigned char *)mod;
    IMAGE_NT_HEADERS *nt = (IMAGE_NT_HEADERS *)(base + ((IMAGE_DOS_HEADER *)base)->e_lfanew);
    IMAGE_DATA_DIRECTORY dir = nt->OptionalHeader.DataDirectory[IMAGE_DIRECTORY_ENTRY_IMPORT];
    if (!dir.VirtualAddress) return 0;
    int patched = 0;
    for (IMAGE_IMPORT_DESCRIPTOR *d = (void *)(base + dir.VirtualAddress); d->Name; d++) {
        for (IMAGE_THUNK_DATA *t = (void *)(base + d->FirstThunk); t->u1.Function; t++) {
            for (unsigned i = 0; i < NHOOKS; i++) {
                if ((void *)t->u1.Function != g_hooks[i].orig) continue;
                DWORD old;
                VirtualProtect(&t->u1.Function, sizeof(void *), PAGE_READWRITE, &old);
                t->u1.Function = (ULONG_PTR)g_hooks[i].hook;
                VirtualProtect(&t->u1.Function, sizeof(void *), old, &old);
                patched++;
            }
        }
    }
    return patched;
}

static void install(void) {
    for (unsigned i = 0; i < NHOOKS; i++)
        g_hooks[i].orig = (void *)GetProcAddress(GetModuleHandleA(g_hooks[i].dll), g_hooks[i].name);
    g_real_cwp = (void *)GetProcAddress(GetModuleHandleA("user32.dll"), "CallWindowProcA");
    int n = patch_iat(g_exe);
    slog("import table: %d entries hooked", n);
    patch_strings("load");
    patch_relocs("load");
}

/* ---- winmm forwarding ----------------------------------------------------------------------- */

static LONG g_late_patch;
static int g_active; /* set only inside San6WPK.exe */

/* The system copy of a DLL this proxy stands in for. */
static FARPROC sys_proc(HMODULE *m, const char *dll, const char *name) {
    if (!*m) {
        char path[MAX_PATH];
        GetSystemDirectoryA(path, MAX_PATH);
        lstrcatA(path, "\\");
        lstrcatA(path, dll);
        *m = LoadLibraryA(path);
    }
    return GetProcAddress(*m, name);
}

static FARPROC real(const char *name) {
    static HMODULE m;
    return sys_proc(&m, "winmm.dll", name);
}

#ifdef PROXY_DDRAW
#define PROXY_NAME "ddraw"
static FARPROC real_proxy(const char *name) {
    static HMODULE m;
    return sys_proc(&m, "ddraw.dll", name);
}

/* The game asks for DirectDraw once SteamStub has unpacked it: a second chance for the import patch. */
#if defined(VIEW) && defined(PROXY_DDRAW)
#include "dd8.h"
#endif

HRESULT WINAPI px_DirectDrawCreate(GUID *guid, void **dd, void *outer) {
    if (g_active && InterlockedExchange(&g_late_patch, 2) < 2) {
        int n = patch_iat(g_exe);
        slog("DirectDrawCreate: %d import entries patched again", n);
        patch_strings("late");
        patch_relocs("late");
    }
#ifdef VIEW
    /* San4's own (through Windows' compatibility layer, so the exe is somewhere up the calls): others, as Steam's
       overlay looking for DirectDraw's functions from its own thread, get the system's. */
    if (g_active && dd) {
        void *calls[16];
        USHORT n = RtlCaptureStackBackTrace(0, 16, calls, NULL);
        for (USHORT i = 0; i < n; i++)
            if (in_exe(calls[i])) return dd8_create(dd);
    }
#endif
    static HRESULT(WINAPI * f)(GUID *, void **, void *);
    if (!f) f = (void *)real_proxy("DirectDrawCreate");
    return f(guid, dd, outer);
}
#else
#define PROXY_NAME "winmm"
#define real_proxy real
#endif

DWORD WINAPI px_timeGetTime(void) {
    /* San5 sizes its message buffer early in WinMain, right after a timeGetTime: patch the code at once. */
    if (g_active && !g_code_done) patch_code("time");
    /* SteamStub may restore the import table while unpacking; re-patch once after start-up. */
    if (g_active && g_late_patch < 2 && InterlockedIncrement(&g_late_patch) == 2) {
        int n = patch_iat(g_exe);
        slog("late import patch: %d entries", n);
        patch_strings("late");
        patch_relocs("late");
    }
    /* The game's clock at its 速度; others (Windows' sound) keep the real one. */
    return in_exe(__builtin_return_address(0)) ? pace_now() : real_ms();
}

static MCIERROR mci_open(MCIDEVICEID id, DWORD_PTR flags, MCI_OPEN_PARMSA *p) {
    static MCIERROR(WINAPI * f)(MCIDEVICEID, UINT, DWORD_PTR, DWORD_PTR);
    if (!f) f = (void *)real("mciSendCommandW");
    int named_type = (flags & MCI_OPEN_TYPE) && !(flags & MCI_OPEN_TYPE_ID), named_alias = (flags & MCI_OPEN_ALIAS) != 0;
    LPCSTR type = p->lpstrDeviceType, element = p->lpstrElementName, alias = p->lpstrAlias;
    Wide wide_type, wide_element, wide_alias;
    path_in(&wide_element, "mciSendCommandA open", element);
    p->lpstrElementName = (LPCSTR)wide_element.p;
    if (named_type) p->lpstrDeviceType = (LPCSTR)wide_or_null(&wide_type, type);
    if (named_alias) p->lpstrAlias = (LPCSTR)wide_or_null(&wide_alias, alias);
    MCIERROR r = f(id, MCI_OPEN, flags, (DWORD_PTR)p);
    p->lpstrDeviceType = type, p->lpstrElementName = element, p->lpstrAlias = alias;
    path_free(&wide_element);
    if (named_type) path_free(&wide_type);
    if (named_alias) path_free(&wide_alias);
    if (r) slog("mciSendCommandA open failed: %lu", r);
    return r;
}

MCIERROR WINAPI px_mciSendCommandA(MCIDEVICEID id, UINT msg, DWORD_PTR a, DWORD_PTR b) {
    static MCIERROR(WINAPI * f)(MCIDEVICEID, UINT, DWORD_PTR, DWORD_PTR);
    if (!f) f = (void *)real("mciSendCommandA");
    MCIERROR r = msg == MCI_OPEN && (a & MCI_OPEN_ELEMENT) && !(a & MCI_OPEN_ELEMENT_ID) ? mci_open(id, a, (void *)b) : f(id, msg, a, b);
#ifdef SAN6
    /* San6 plays its movies at their own size (320 x 240) in a window of that size, inside a view of 1008 x 720
     * at the top left of the frame's client. The view is made that client's size, and the film as large as it allows
     * at its own proportions, centred. */
    static HWND movie;
    if (!r && msg == MCI_WINDOW && (a & MCI_DGV_WINDOW_HWND)) movie = ((MCI_DGV_WINDOW_PARMSA *)b)->hWnd;
    if (!r && msg == MCI_PLAY && movie && IsWindow(movie)) {
        HWND view = GetParent(movie);
        RECT v, c;
        HWND around = GetParent(view);
        GetClientRect(movie, &c);
        if (around && GetClientRect(around, &v)) MoveWindow(view, 0, 0, v.right, v.bottom, TRUE);
        GetClientRect(view, &v);
        if (c.right > 0 && c.bottom > 0 && v.right > c.right && v.bottom > c.bottom) {
            int w = v.right, h = (int)((long)v.right * c.bottom / c.right);
            if (h > v.bottom) h = v.bottom, w = (int)((long)v.bottom * c.right / c.bottom);
            MoveWindow(movie, (v.right - w) / 2, (v.bottom - h) / 2, w, h, TRUE);
            MCI_DGV_PUT_PARMS put = {0, {0, 0, w, h}}; /* MCI's rects: left, top, width, height */
            MCIERROR e = f(id, MCI_PUT, MCI_DGV_PUT_DESTINATION | MCI_DGV_RECT, (DWORD_PTR)&put);
            slog("movie: %ldx%ld made %dx%d in %ldx%ld (%lu)", c.right, c.bottom, w, h, v.right, v.bottom, e);
        }
    }
#endif
    return r;
}

MCIERROR WINAPI px_mciSendStringA(LPCSTR cmd, LPSTR ret, UINT n, HWND cb) {
    static MCIERROR(WINAPI * f)(LPCWSTR, LPWSTR, UINT, HWND);
    if (!f) f = (void *)real("mciSendStringW");
    Wide w;
    wchar_t answer[256] = L"";
    MCIERROR r = f(wide_or_null(&w, cmd), answer, 256, cb);
    if (r) log_path("mciSendStringA failed:", w.p ? w.p : L"", -1);
    path_free(&w);
    if (ret && n) narrow(answer, lstrlenW(answer), ret, (int)n, "mciSendStringA");
    return r;
}

MMRESULT WINAPI px_waveOutOpen(LPHWAVEOUT h, UINT dev, LPCWAVEFORMATEX fmt, DWORD_PTR cb, DWORD_PTR inst, DWORD fl) {
    static MMRESULT(WINAPI * f)(LPHWAVEOUT, UINT, LPCWAVEFORMATEX, DWORD_PTR, DWORD_PTR, DWORD);
    if (!f) f = (void *)real("waveOutOpen");
    return f(h, dev, fmt, cb, inst, fl);
}

/* Everything else the system winmm exports: stubs in forwards.S jump through g_fw. */
extern FARPROC g_fw[];
extern const char *const g_fw_names[];

static int resolve_forwards(void) {
    int miss = 0;
    for (int i = 0; g_fw_names[i]; i++)
        if (!(g_fw[i] = real_proxy(g_fw_names[i]))) miss++;
    return miss;
}

BOOL WINAPI px_PlaySoundA(LPCSTR s, HMODULE m, DWORD fl) {
    static BOOL(WINAPI * f)(LPCSTR, HMODULE, DWORD);
    if (!f) f = (void *)real("PlaySoundA");
    return f(s, m, fl);
}

/* ---- entry ---------------------------------------------------------------------------------- */

static void read_ini(void) {
    ini_face(L"face_utf8", g_face);
    ini_face(L"face_prop_utf8", g_face_prop);
    g_line_pct = ini_int(L"font", L"line_height_percent", 100);
    pace_load();
    if (g_line_pct < 50 || g_line_pct > 300) g_line_pct = 100;
    char a[LF_FACESIZE * 3], b[LF_FACESIZE * 3];
    utf8(g_face, -1, a, sizeof a);
    utf8(g_face_prop, -1, b, sizeof b);
    NONCLIENTMETRICSW ncm = {sizeof ncm};
    if (SystemParametersInfoW(SPI_GETNONCLIENTMETRICS, sizeof ncm, &ncm, 0))
        lstrcpynW(g_ui_face, ncm.lfMessageFont.lfFaceName, LF_FACESIZE);
    slog("fonts: fixed %s, proportional %s, line height %d%%", a, b, g_line_pct);
#ifdef VIEW
    g_filters = ini_int(L"view", L"filters", 0) & (F_BLEND | F_SMOOTH | F_CRT);
#ifndef SAN5 /* San5 takes the scale from its own window-size list at every start */
#ifdef VIEW_PANE
#define DEFAULT_SCALE 2 /* San6's map: twice, the game's window being free in size */
#else
#define DEFAULT_SCALE MAX_SCALE /* as large as fits the screen */
#endif
    g_scale = ini_int(L"view", L"scale", DEFAULT_SCALE);
    if (g_scale < 1 || g_scale > MAX_SCALE) g_scale = DEFAULT_SCALE;
#ifdef VIEW_PANE
    if (g_scale > PANE_MAX_SCALE) g_scale = PANE_MAX_SCALE;
#endif
    g_want = g_scale;
#endif
#endif
}

/* ---- crashes -------------------------------------------------------------------------------- */

/* "module+offset" of a, or the bare address outside any module. */
static void where(void *a, char *out, int cap) {
    HMODULE m;
    char path[MAX_PATH];
    if (GetModuleHandleExA(GET_MODULE_HANDLE_EX_FLAG_FROM_ADDRESS | GET_MODULE_HANDLE_EX_FLAG_UNCHANGED_REFCOUNT,
                           (LPCSTR)a, &m) && GetModuleFileNameA(m, path, MAX_PATH)) {
        const char *base = strrchr(path, '\\');
        snprintf(out, cap, "%s+%lX", base ? base + 1 : path, (unsigned long)((char *)a - (char *)m));
    } else {
        snprintf(out, cap, "%p", a);
    }
}

/* Every fault the game raises (first chance: one the game handles itself shows up too, followed by more
 * log), with its place, registers and the code addresses on the stack, so a crash in the field says where
 * it happened. The log is written without its lock, which the faulting thread may hold. */
static LONG CALLBACK on_fault(EXCEPTION_POINTERS *e) {
    static LONG n;
    DWORD code = e->ExceptionRecord->ExceptionCode;
    if (!g_log || (code & 0xF0000000) != 0xC0000000 || InterlockedIncrement(&n) > 16) return EXCEPTION_CONTINUE_SEARCH;
    CONTEXT *c = e->ContextRecord;
    char at[MAX_PATH + 16], s[MAX_PATH + 16];
    where(e->ExceptionRecord->ExceptionAddress, at, sizeof at);
    fprintf(g_log, "[%lu] FAULT %08lX at %s", GetTickCount(), code, at);
    if (code == EXCEPTION_ACCESS_VIOLATION && e->ExceptionRecord->NumberParameters >= 2)
        fprintf(g_log, " (%s %08lX)", e->ExceptionRecord->ExceptionInformation[0] ? "writing" : "reading",
                (unsigned long)e->ExceptionRecord->ExceptionInformation[1]);
    fprintf(g_log, "\n  eax=%08lX ebx=%08lX ecx=%08lX edx=%08lX esi=%08lX edi=%08lX ebp=%08lX esp=%08lX\n  stack:",
            c->Eax, c->Ebx, c->Ecx, c->Edx, c->Esi, c->Edi, c->Ebp, c->Esp);
    DWORD *sp = (DWORD *)c->Esp;
    for (int i = 0, shown = 0; i < 256 && shown < 16 && !IsBadReadPtr(sp + i, 4); i++) {
        HMODULE m;
        if (GetModuleHandleExA(GET_MODULE_HANDLE_EX_FLAG_FROM_ADDRESS | GET_MODULE_HANDLE_EX_FLAG_UNCHANGED_REFCOUNT,
                               (LPCSTR)sp[i], &m)) {
            where((void *)sp[i], s, sizeof s);
            fprintf(g_log, " %s", s);
            shown++;
        }
    }
    fputc('\n', g_log);
    for (LONG k = g_recent_n - 7; k <= g_recent_n; k++)
        if (k > 0 && g_recent[k & 7][0]) fprintf(g_log, "  recent path %s\n", g_recent[k & 7]);
    fflush(g_log);
    return EXCEPTION_CONTINUE_SEARCH;
}

BOOL WINAPI DllMain(HINSTANCE inst, DWORD reason, LPVOID reserved) {
    (void)reserved;
    if (reason != DLL_PROCESS_ATTACH) return TRUE;
    g_self = inst;
    g_exe = GetModuleHandleA(NULL);
    IMAGE_NT_HEADERS *nt = (IMAGE_NT_HEADERS *)((unsigned char *)inst + ((IMAGE_DOS_HEADER *)inst)->e_lfanew);
    g_self_end = (unsigned char *)inst + nt->OptionalHeader.SizeOfImage;
    nt = (IMAGE_NT_HEADERS *)((unsigned char *)g_exe + ((IMAGE_DOS_HEADER *)g_exe)->e_lfanew);
    g_exe_end = (unsigned char *)g_exe + nt->OptionalHeader.SizeOfImage;
    InitializeCriticalSection(&g_lock);
    GetModuleFileNameW(NULL, g_dir, MAX_PATH);
    wchar_t *slash = wcsrchr(g_dir, L'\\');
    if (slash) *slash = 0;
    int miss = resolve_forwards();
    /* The launcher loads this DLL too; only the game itself gets hooked. */
    if (!slash || lstrcmpiW(slash + 1, WTAG(GAME_EXE)) != 0) return TRUE;
    wchar_t path[MAX_PATH];
    char dir[MAX_PATH * 3];
    /* Everything the user brings back for a spike goes into <game>\\result. */
    game_path(path, L"result");
    CreateDirectoryW(path, NULL);
    game_path(path, L"result\\" WTAG(TAG) L".log");
    g_log = _wfopen(path, L"w");
    utf8(g_dir, -1, dir, sizeof dir);
    slog(TAG " loaded into %s; " PROXY_NAME " forwards missing: %d", dir, miss);
    AddVectoredExceptionHandler(1, on_fault);
    g_active = 1;
    read_ini();
#ifdef VIEW
    dpi_aware();
#endif
#ifdef WHOLE
    wh_start();
#endif
    load_private_fonts();
    load_table();
#if defined(SAN4) || defined(SAN5)
    zy_load();
#endif
    install();
    return TRUE;
}
