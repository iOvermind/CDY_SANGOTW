/* Proxy winspool.drv for San6WPK_Launcher.exe (or the launcher LAUNCHER names, San1-San5 builds): serves
 * Chinese button bitmaps, menus, dialogs and strings.
 *
 * The launcher imports WINSPOOL.DRV, which is not a KnownDLL, so Windows loads this file from the game
 * folder before the launcher's entry point (and before SteamStub decrypts it). Every export forwards to
 * the system winspool.drv (forwards.S). Inside the launcher only, the exe's import table is patched so
 * that resource lookups this module can answer are answered from here; the exe itself is not modified. */
#include <windows.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#ifndef LAUNCHER
#define LAUNCHER "San6WPK_Launcher"
#define LOGNAME "san6launcher"
#define CHT "san6cht"
#endif

static HMODULE g_self, g_exe, g_spool;
static wchar_t g_dir[MAX_PATH];
static unsigned char *g_self_end;
static FILE *g_log;

static void slog(const char *fmt, ...) {
    if (!g_log) return;
    va_list ap;
    va_start(ap, fmt);
    vfprintf(g_log, fmt, ap);
    va_end(ap);
    fputc('\n', g_log);
    fflush(g_log);
}

/* ---- resources -------------------------------------------------------------------------------- */

static int ours(HMODULE h, LPCSTR name, LPCSTR type) {
    return (!h || h == g_exe) && FindResourceA(g_self, name, type);
}

static int from_self(HRSRC r) {
    return (unsigned char *)r >= (unsigned char *)g_self && (unsigned char *)r < g_self_end;
}

static void log_served(const char *what, LPCSTR name) {
    static LONG n;
    if (InterlockedIncrement(&n) > 200) return;
    if (IS_INTRESOURCE(name)) slog("served %s #%u", what, (unsigned)(ULONG_PTR)name);
    else slog("served %s %s", what, name);
}

/* MFC's dialogs and CBitmapButton look a resource up with FindResource first (AfxFindResourceHandle),
 * then load it from the same handle, so a lookup answered here must load from here too. */
static HRSRC WINAPI hk_FindResourceA(HMODULE h, LPCSTR name, LPCSTR type) {
    if (!ours(h, name, type)) return FindResourceA(h, name, type);
    log_served(type == RT_DIALOG ? "dialog" : type == RT_BITMAP ? "bitmap lookup" : "resource", name);
    return FindResourceA(g_self, name, type);
}

static HGLOBAL WINAPI hk_LoadResource(HMODULE h, HRSRC r) { return LoadResource(from_self(r) ? g_self : h, r); }

static DWORD WINAPI hk_SizeofResource(HMODULE h, HRSRC r) { return SizeofResource(from_self(r) ? g_self : h, r); }

/* The Chinese buttons (and San6's background) are redrawn from the launcher's own bitmaps, so they are not
 * in this file: the installer writes them from the player's launcher to <CHT>\launcher\<name>.bmp (a
 * BITMAPFILEHEADER and the resource's bytes). A bitmap with no such file, or a broken one, is the exe's. */
static HBITMAP from_file(LPCSTR name) {
    char picture[48];
    wchar_t path[MAX_PATH + 64];
    if (IS_INTRESOURCE(name)) snprintf(picture, sizeof picture, "%u.bmp", (unsigned)(ULONG_PTR)name);
    else snprintf(picture, sizeof picture, "%.32s.bmp", name);
    _snwprintf(path, MAX_PATH + 64, L"%ls\\%hs\\launcher\\%hs", g_dir, CHT, picture);
    FILE *f = _wfopen(path, L"rb");
    if (!f) return NULL;
    HBITMAP bm = NULL;
    unsigned char *buf = NULL;
    long n = !fseek(f, 0, SEEK_END) ? ftell(f) : -1;
    if (n > 14 + (long)sizeof(BITMAPINFOHEADER) && !fseek(f, 0, SEEK_SET) && (buf = malloc(n)) && fread(buf, 1, n, f) == (size_t)n
        && buf[0] == 'B' && buf[1] == 'M') {
        const BITMAPINFO *bi = (const BITMAPINFO *)(buf + 14);
        const BITMAPINFOHEADER *bh = &bi->bmiHeader;
        DWORD colours = bh->biClrUsed ? bh->biClrUsed : bh->biBitCount <= 8 ? 1u << bh->biBitCount : 0;
        unsigned long long need = sizeof *bh + 4ull * colours +
            ((unsigned long long)bh->biWidth * bh->biBitCount + 31) / 32 * 4 * (bh->biHeight < 0 ? -(long long)bh->biHeight : bh->biHeight);
        if (bh->biSize == sizeof *bh && bh->biWidth > 0 && bh->biCompression == BI_RGB && colours <= 256 && need <= (unsigned long)n - 14) {
            HDC dc = GetDC(NULL);
            bm = CreateDIBitmap(dc, bh, CBM_INIT, buf + 14 + bh->biSize + 4 * colours, bi, DIB_RGB_COLORS);
            ReleaseDC(NULL, dc);
        }
    }
    if (!bm) slog("%s: unreadable; the launcher's own is used", picture);
    free(buf);
    fclose(f);
    return bm;
}

static HBITMAP WINAPI hk_LoadBitmapA(HINSTANCE h, LPCSTR name) {
    HBITMAP bm = h && h != g_exe ? NULL : from_file(name);
    if (bm) log_served("bitmap", name);
    else if (!h || h == g_exe) {
        if (IS_INTRESOURCE(name)) slog("bitmap #%u: no file; the launcher's own", (unsigned)(ULONG_PTR)name);
        else slog("bitmap %s: no file; the launcher's own", name);
    }
    return bm ? bm : LoadBitmapA(h, name);
}

static HMENU WINAPI hk_LoadMenuA(HINSTANCE h, LPCSTR name) {
    return LoadMenuA(ours(h, name, (LPCSTR)RT_MENU) ? g_self : h, name);
}

/* Strings come out in the system code page, as the exe's own would. */
static int WINAPI hk_LoadStringA(HINSTANCE h, UINT id, LPSTR buf, int cap) {
    LPCSTR block = MAKEINTRESOURCEA(id / 16 + 1);
    return LoadStringA(ours(h, block, (LPCSTR)RT_STRING) ? g_self : h, id, buf, cap);
}

#ifdef NO_256COLOR
/* Steam's install script for San4 (installscript.vdf, signed) puts San4WPK.exe under Windows' 256-colour layer
 * (AppCompatFlags\Layers) each time the game is started from Steam. The patch draws San4's 256 colours itself,
 * and under that layer Windows' movie player draws the enlarged opening movie wrong (at its own size, and again
 * upside down below it): the value Steam has just written is taken away when the launcher opens its window,
 * before the game is started. */
static void no_256colour(void) {
    wchar_t exe[MAX_PATH], v[256];
    DWORD n = sizeof v - sizeof *v;
    HKEY k;
    GetModuleFileNameW(g_exe, exe, MAX_PATH);
    wchar_t *slash = wcsrchr(exe, L'\\');
    if (!slash) return;
    lstrcpyW(slash + 1, L"San4WPK.exe");
    if (RegOpenKeyExA(HKEY_CURRENT_USER, "Software\\Microsoft\\Windows NT\\CurrentVersion\\AppCompatFlags\\Layers", 0,
                      KEY_QUERY_VALUE | KEY_SET_VALUE, &k)) return;
    if (!RegQueryValueExW(k, exe, NULL, NULL, (BYTE *)v, &n) && (v[n / sizeof *v] = 0, wcsstr(v, L"256COLOR")))
        slog("256-colour layer (%ls) taken off San4WPK.exe: %ld", v, RegDeleteValueW(k, exe));
    RegCloseKey(k);
}
#endif

/* ---- import table patch ----------------------------------------------------------------------- */

typedef struct { const char *dll, *name; void *hook; void *orig; } Hook;
static Hook g_hooks[] = {
    {"kernel32.dll", "FindResourceA", hk_FindResourceA},
    {"kernel32.dll", "LoadResource", hk_LoadResource},
    {"kernel32.dll", "SizeofResource", hk_SizeofResource},
    {"user32.dll", "LoadBitmapA", hk_LoadBitmapA},
    {"user32.dll", "LoadMenuA", hk_LoadMenuA},
    {"user32.dll", "LoadStringA", hk_LoadStringA},
};
#define NHOOKS (sizeof g_hooks / sizeof g_hooks[0])

/* Idempotent: an entry already pointing at our hook no longer matches orig and is only counted. */
static int patch_iat(int *already) {
    unsigned char *base = (unsigned char *)g_exe;
    IMAGE_NT_HEADERS *nt = (IMAGE_NT_HEADERS *)(base + ((IMAGE_DOS_HEADER *)base)->e_lfanew);
    IMAGE_DATA_DIRECTORY dir = nt->OptionalHeader.DataDirectory[IMAGE_DIRECTORY_ENTRY_IMPORT];
    int patched = 0;
    *already = 0;
    for (IMAGE_IMPORT_DESCRIPTOR *d = (void *)(base + dir.VirtualAddress); dir.VirtualAddress && d->Name; d++) {
        for (IMAGE_THUNK_DATA *t = (void *)(base + d->FirstThunk); t->u1.Function; t++) {
            for (unsigned i = 0; i < NHOOKS; i++) {
                if ((void *)t->u1.Function == g_hooks[i].hook) (*already)++;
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

/* SteamStub runs between our DllMain and the launcher's code. If it rewrote the import table, the
 * first window (the main dialog, before its buttons load their bitmaps) finds it and patches again. */
static HHOOK g_cbt;

static LRESULT CALLBACK cbt(int code, WPARAM w, LPARAM l) {
    if (code == HCBT_CREATEWND && g_cbt) {
        int already, n = patch_iat(&already);
        slog("first window: %d import entries still hooked, %d patched again", already, n);
#ifdef NO_256COLOR
        no_256colour();
#endif
        UnhookWindowsHookEx(g_cbt);
        g_cbt = NULL;
    }
    return CallNextHookEx(NULL, code, w, l);
}

/* ---- winspool forwarding ---------------------------------------------------------------------- */

extern FARPROC g_fw[];
extern const char *const g_fw_names[];

static int resolve_forwards(void) {
    char path[MAX_PATH];
    GetSystemDirectoryA(path, MAX_PATH);
    lstrcatA(path, "\\winspool.drv");
    g_spool = LoadLibraryA(path);
    int miss = 0;
    for (int i = 0; g_fw_names[i]; i++)
        if (!g_spool || !(g_fw[i] = GetProcAddress(g_spool, g_fw_names[i]))) miss++;
    return miss;
}

/* ---- entry ------------------------------------------------------------------------------------ */

BOOL WINAPI DllMain(HINSTANCE inst, DWORD reason, LPVOID reserved) {
    (void)reserved;
    if (reason != DLL_PROCESS_ATTACH) return TRUE;
    g_self = inst;
    g_exe = GetModuleHandleA(NULL);
    IMAGE_NT_HEADERS *nt = (IMAGE_NT_HEADERS *)((unsigned char *)inst + ((IMAGE_DOS_HEADER *)inst)->e_lfanew);
    g_self_end = (unsigned char *)inst + nt->OptionalHeader.SizeOfImage;
    int miss = resolve_forwards();
    wchar_t dir[MAX_PATH], path[MAX_PATH + 32];
    GetModuleFileNameW(NULL, dir, MAX_PATH);
    wchar_t *slash = wcsrchr(dir, L'\\');
    /* The game exe imports winspool.drv too: there this file only forwards. */
    if (!slash || lstrcmpiW(slash + 1, L"" LAUNCHER ".exe") != 0) return TRUE;
    *slash = 0;
    lstrcpyW(g_dir, dir);
    /* Everything the user brings back for a spike goes into <game>\\result. */
    _snwprintf(path, MAX_PATH + 32, L"%ls\\result", dir);
    CreateDirectoryW(path, NULL);
    _snwprintf(path, MAX_PATH + 32, L"%ls\\result\\%hs.log", dir, LOGNAME);
    g_log = _wfopen(path, L"w");
    char shown[MAX_PATH * 3] = "";
    WideCharToMultiByte(CP_UTF8, 0, dir, -1, shown, sizeof shown, NULL, NULL);
    slog("loaded into %s\\" LAUNCHER ".exe; winspool forwards missing: %d", shown, miss);
    for (unsigned i = 0; i < NHOOKS; i++)
        g_hooks[i].orig = (void *)GetProcAddress(GetModuleHandleA(g_hooks[i].dll), g_hooks[i].name);
    int already, n = patch_iat(&already);
    slog("import table: %d entries hooked", n);
    g_cbt = SetWindowsHookExA(WH_CBT, cbt, NULL, GetCurrentThreadId());
    return TRUE;
}
