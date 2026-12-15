/* 畫面 and 速度, menus of the emulator's menu bar as San5's 畫面: the 640 x 400 picture shown k times (自動:
 * the largest that fits, or 1-4), with San5's filters, square or at the 4:3 of a PC-98 monitor (400 lines
 * as 480); the game run 1-4 times as fast.
 *
 * The emulator (DirectDraw, windowed) keeps its picture in a 641 x 480 surface of 32 bits and puts its top
 * 640 x 400 on the screen with one Blt to the primary surface, at its client's origin, 640 x 400 large. It
 * sizes its window with MoveWindow for a 640 x 400 client, reads the mouse with GetCursorPos (around that
 * origin), SetCursorPos and ClipCursor, and paces itself by GetTickCount alone (millions of reads a second,
 * no Sleep, no other clock). The process is DPI aware (Windows enlarges nothing); the emulator is shown a
 * 640 x 400 client, the mouse in it and a clock running 1-4 times as fast, the screen the enlarged picture. */
#include <ddraw.h>
#include <stdint.h>
#include "filter.h"

#define V_W 640
#define V_H 400
#define V_SCALES 4
#define V_ID_SCALE 0x7E00  /* + 0 (自動), 1-4 */
#define V_ID_FILTER 0x7E10 /* + the filter's index */
#define V_ID_43 0x7E20
#define V_ID_SPEED 0x7E30 /* + 1 + the rate's index */
static const int g_vrates[] = {1, 2, 4, 8, 16}; /* 速度's choices */
#define V_NRATES (int)(sizeof g_vrates / sizeof *g_vrates)

static int g_vk = 1;     /* the scale shown */
static int g_vwant;      /* the 畫面 menu's choice; 0: 自動 */
static int g_v43;        /* 4:3 */
static int g_vfilters;   /* F_BLEND | F_SMOOTH | F_CRT */
static int g_vspeed = 1; /* 速度 */
static HWND g_vmain;     /* the emulator's window */
static HMENU g_vview, g_vpace;

static const struct { int flag; const wchar_t *text; } g_vfilter_items[] = {
    {F_BLEND, L"網點混色(&B)"},
    {F_SMOOTH, L"平滑放大(&S)"},
    {F_CRT, L"CRT 掃描線(&C)"},
};
#define V_NFILTERS (int)(sizeof g_vfilter_items / sizeof *g_vfilter_items)

static int out_w(void) { return V_W * g_vk; }
static int out_h(void) { return (g_v43 ? 480 : V_H) * g_vk; }
static int windowed(void) { return g_vmain && (GetWindowLongW(g_vmain, GWL_STYLE) & WS_CAPTION); }

static void v_ini(wchar_t *path) { _snwprintf(path, MAX_PATH, L"%ls\\san%dcht.ini", g_dir, g_game); }

/* ---- 速度: the clock the emulator paces itself by ---- */

static DWORD g_t_real, g_t_game; /* the clocks when the speed was last set */

static DWORD WINAPI hk_GetTickCount(void) {
    DWORD now = GetTickCount();
    return g_t_game + (now - g_t_real) * (DWORD)g_vspeed;
}

static void v_speed(int s) {
    DWORD now = GetTickCount();
    g_t_game += (now - g_t_real) * (DWORD)g_vspeed, g_t_real = now; /* the game's clock goes on from where it is */
    g_vspeed = s;
}

/* ---- 畫面: the window's size ---- */

/* The window's size for a client of w x h, from its frame now. */
static SIZE frame_for(HWND h, int w, int hh) {
    RECT wr, cr;
    GetWindowRect(h, &wr);
    GetClientRect(h, &cr);
    return (SIZE){wr.right - wr.left - cr.right + w, wr.bottom - wr.top - cr.bottom + hh};
}

/* The largest scale whose window fits the work area of the window's screen. */
static int v_fitting(void) {
    MONITORINFO mi = {sizeof mi};
    if (!g_vmain || !GetMonitorInfoW(MonitorFromWindow(g_vmain, MONITOR_DEFAULTTONEAREST), &mi)) return 1;
    int aw = mi.rcWork.right - mi.rcWork.left, ah = mi.rcWork.bottom - mi.rcWork.top, k = V_SCALES;
    for (; k > 1; k--) {
        SIZE s = frame_for(g_vmain, V_W * k, (g_v43 ? 480 : V_H) * k);
        if (s.cx <= aw && s.cy <= ah) break;
    }
    return k;
}

static void v_save(void) {
    wchar_t path[MAX_PATH], v[16];
    v_ini(path);
    _snwprintf(v, 16, L"%d", g_vwant);
    WritePrivateProfileStringW(L"view", L"scale", v, path);
    _snwprintf(v, 16, L"%d", g_vfilters);
    WritePrivateProfileStringW(L"view", L"filters", v, path);
    WritePrivateProfileStringW(L"view", L"aspect", g_v43 ? L"4:3" : L"1:1", path);
    _snwprintf(v, 16, L"%d", g_vspeed);
    WritePrivateProfileStringW(L"view", L"speed", v, path);
}

/* The window made the size of the scale, its client's origin kept, inside the work area. */
static void v_apply(void) {
    if (!windowed()) return;
    int fit = v_fitting();
    g_vk = g_vwant && g_vwant <= fit ? g_vwant : fit;
    SIZE s = frame_for(g_vmain, out_w(), out_h());
    RECT wr;
    GetWindowRect(g_vmain, &wr);
    MONITORINFO mi = {sizeof mi};
    int x = wr.left, y = wr.top;
    if (GetMonitorInfoW(MonitorFromWindow(g_vmain, MONITOR_DEFAULTTONEAREST), &mi)) {
        if (x + s.cx > mi.rcWork.right) x = mi.rcWork.right - s.cx;
        if (y + s.cy > mi.rcWork.bottom) y = mi.rcWork.bottom - s.cy;
        if (x < mi.rcWork.left) x = mi.rcWork.left;
        if (y < mi.rcWork.top) y = mi.rcWork.top;
    }
    SetWindowPos(g_vmain, NULL, x, y, s.cx, s.cy, SWP_NOZORDER | SWP_NOACTIVATE);
    InvalidateRect(g_vmain, NULL, TRUE);
    slog("畫面: %d 倍%s, filters %d (picked %d, %d fits)", g_vk, g_v43 ? ", 4:3" : "", g_vfilters, g_vwant, fit);
}

static void v_menu_state(void) {
    int fit = v_fitting();
    CheckMenuItem(g_vview, V_ID_SCALE, MF_BYCOMMAND | (g_vwant ? MF_UNCHECKED : MF_CHECKED));
    for (int k = 1; k <= V_SCALES; k++) {
        EnableMenuItem(g_vview, V_ID_SCALE + k, MF_BYCOMMAND | (k <= fit ? MF_ENABLED : MF_GRAYED));
        CheckMenuItem(g_vview, V_ID_SCALE + k, MF_BYCOMMAND | (g_vwant && k == g_vk ? MF_CHECKED : MF_UNCHECKED));
    }
    for (int i = 0; i < V_NFILTERS; i++)
        CheckMenuItem(g_vview, V_ID_FILTER + i, MF_BYCOMMAND | (g_vfilters & g_vfilter_items[i].flag ? MF_CHECKED : MF_UNCHECKED));
    CheckMenuItem(g_vview, V_ID_43, MF_BYCOMMAND | (g_v43 ? MF_CHECKED : MF_UNCHECKED));
    for (int i = 0; i < V_NRATES; i++)
        CheckMenuItem(g_vpace, V_ID_SPEED + 1 + i, MF_BYCOMMAND | (g_vrates[i] == g_vspeed ? MF_CHECKED : MF_UNCHECKED));
}

static int v_command(UINT id) {
    if (id >= V_ID_SCALE && id <= V_ID_SCALE + V_SCALES) {
        int k = (int)(id - V_ID_SCALE);
        if (k > v_fitting()) return 1;
        g_vwant = k;
    } else if (id >= V_ID_FILTER && id < V_ID_FILTER + V_NFILTERS) {
        g_vfilters ^= g_vfilter_items[id - V_ID_FILTER].flag;
    } else if (id == V_ID_43) {
        g_v43 = !g_v43;
    } else if (id > V_ID_SPEED && id <= V_ID_SPEED + V_NRATES) {
        v_speed(g_vrates[id - V_ID_SPEED - 1]);
        slog("速度: %d 倍", g_vspeed);
        v_save();
        return 1;
    } else {
        return 0;
    }
    v_save();
    v_apply();
    return 1;
}

/* ---- the emulator's view: a 640 x 400 client, and the mouse in it ---- */

/* The client's origin on the screen: the point both views share. */
static POINT v_origin(void) {
    POINT o = {0, 0};
    if (g_vmain) ClientToScreen(g_vmain, &o);
    return o;
}

/* A point of the screen to the emulator's (around the client's origin), and back. */
static POINT v_down(POINT p) {
    POINT o = v_origin();
    return (POINT){o.x + MulDiv(p.x - o.x, V_W, out_w()), o.y + MulDiv(p.y - o.y, V_H, out_h())};
}

static POINT v_up(POINT p) {
    POINT o = v_origin();
    return (POINT){o.x + MulDiv(p.x - o.x, out_w(), V_W), o.y + MulDiv(p.y - o.y, out_h(), V_H)};
}

static BOOL WINAPI hk_GetCursorPos(LPPOINT p) {
    BOOL ok = GetCursorPos(p);
    if (ok && windowed()) *p = v_down(*p);
    return ok;
}

static BOOL WINAPI hk_SetCursorPos(int x, int y) {
    POINT p = {x, y};
    if (windowed()) p = v_up(p);
    return SetCursorPos(p.x, p.y);
}

static BOOL WINAPI hk_ClipCursor(const RECT *r) {
    if (!r || !windowed()) return ClipCursor(r);
    POINT a = v_up((POINT){r->left, r->top}), b = v_up((POINT){r->right, r->bottom});
    RECT c = {a.x, a.y, b.x, b.y};
    return ClipCursor(&c);
}

static BOOL WINAPI hk_GetClientRect(HWND h, LPRECT r) {
    BOOL ok = GetClientRect(h, r);
    if (ok && h == g_vmain && windowed()) r->right = MulDiv(r->right, V_W, out_w()), r->bottom = MulDiv(r->bottom, V_H, out_h());
    return ok;
}

/* The emulator's window, sized for its 640 x 400 client (from the frame it measures with the client it is
 * shown): the size for the client of the scale. */
static BOOL WINAPI hk_MoveWindow(HWND h, int x, int y, int w, int hh, BOOL paint) {
    if (h == g_vmain && windowed()) {
        SIZE s = frame_for(h, out_w(), out_h());
        w = s.cx, hh = s.cy;
    }
    return MoveWindow(h, x, y, w, hh, paint);
}

/* The menus' commands, and the mouse in the emulator's messages in its client's points. */
static LRESULT CALLBACK v_proc(HWND h, UINT m, WPARAM wp, LPARAM lp, UINT_PTR id, DWORD_PTR data) {
    (void)id, (void)data;
    if (m == WM_COMMAND && !HIWORD(wp) && v_command(LOWORD(wp))) return 0;
    if (m == WM_INITMENUPOPUP && ((HMENU)wp == g_vview || (HMENU)wp == g_vpace)) v_menu_state();
    if (m >= WM_MOUSEFIRST && m <= WM_MOUSELAST && m != WM_MOUSEWHEEL && m != 0x020E /* WM_MOUSEHWHEEL */) {
        int x = (short)LOWORD(lp), y = (short)HIWORD(lp);
        lp = MAKELPARAM(MulDiv(x, V_W, out_w()), MulDiv(y, V_H, out_h()));
    }
    if (m == WM_NCDESTROY) RemoveWindowSubclass(h, v_proc, 0), g_vmain = NULL;
    return DefSubclassProc(h, m, wp, lp);
}

/* 畫面 and 速度 in the menu bar, after 設定 (the emulator's 0x9C42). */
static void v_menus(HMENU bar) {
    HMENU v = g_vview = CreatePopupMenu(), p = g_vpace = CreatePopupMenu();
    static const wchar_t *const times[V_SCALES] = {L"1 倍(&1)", L"2 倍(&2)", L"3 倍(&3)", L"4 倍(&4)"};
    AppendMenuW(v, MF_STRING | MFT_RADIOCHECK, V_ID_SCALE, L"自動(&A)");
    for (int k = 1; k <= V_SCALES; k++) AppendMenuW(v, MF_STRING | MFT_RADIOCHECK, V_ID_SCALE + k, times[k - 1]);
    AppendMenuW(v, MF_SEPARATOR, 0, NULL);
    for (int i = 0; i < V_NFILTERS; i++) AppendMenuW(v, MF_STRING, V_ID_FILTER + i, g_vfilter_items[i].text);
    AppendMenuW(v, MF_SEPARATOR, 0, NULL);
    AppendMenuW(v, MF_STRING, V_ID_43, L"4:3 比例(&R)");
    static const wchar_t *const rates[V_NRATES] = {L"1 倍(&1)", L"2 倍(&2)", L"4 倍(&4)", L"8 倍(&8)", L"16 倍(&6)"};
    for (int i = 0; i < V_NRATES; i++) AppendMenuW(p, MF_STRING | MFT_RADIOCHECK, V_ID_SPEED + 1 + i, rates[i]);
    int at = GetMenuItemCount(bar);
    for (int i = 0; i < at; i++)
        if (GetMenuItemID(bar, i) == 0x9C42) { at = i + 1; break; }
    InsertMenuW(bar, at, MF_BYPOSITION | MF_POPUP, (UINT_PTR)v, L"畫面(&V)");
    InsertMenuW(bar, at + 1, MF_BYPOSITION | MF_POPUP, (UINT_PTR)p, L"速度(&P)");
}

/* The emulator's window: 畫面 and 速度 in its menu bar, its size the scale. */
static void v_window(HWND h) {
    if (g_vmain || !h) return;
    g_vmain = h;
    SetWindowSubclass(h, v_proc, 0, 0);
    HMENU bar = GetMenu(h);
    if (bar) v_menus(bar), DrawMenuBar(h);
    v_apply();
}

/* ---- DirectDraw: the picture put on the screen at the scale ---- */

typedef struct { void **vt; int i; void *orig; } VtOrig;
static VtOrig g_vto[16];
static int g_nvto;

static void *orig_of(void *obj, int i) {
    void **vt = *(void ***)obj;
    for (int k = 0; k < g_nvto; k++)
        if (g_vto[k].vt == vt && g_vto[k].i == i) return g_vto[k].orig;
    return NULL;
}

/* Entry i of a COM interface's table pointed at to (the table is shared by every object of the kind). */
static void vt_hook(void *obj, int i, void *to) {
    void **vt = *(void ***)obj;
    if (vt[i] == to || orig_of(obj, i) || g_nvto == 16) return;
    g_vto[g_nvto++] = (VtOrig){vt, i, vt[i]};
    DWORD old;
    VirtualProtect(&vt[i], sizeof(void *), PAGE_READWRITE, &old);
    vt[i] = to;
    VirtualProtect(&vt[i], sizeof(void *), old, &old);
}

/* The method i of a COM object as it was before any hook. */
static void *method(void *obj, int i) {
    void *o = orig_of(obj, i);
    return o ? o : (*(void ***)obj)[i];
}

static const GUID V_IID_DD2 = {0xB3A6F3E0, 0x2B43, 0x11CF, {0xA2, 0xDE, 0x00, 0xAA, 0x00, 0xB9, 0x33, 0x56}};

typedef HRESULT(WINAPI *QueryI)(void *, REFIID, void **);
typedef HRESULT(WINAPI *CreateS)(void *, LPDDSURFACEDESC, void **, IUnknown *);
typedef HRESULT(WINAPI *BltF)(void *, LPRECT, void *, LPRECT, DWORD, LPDDBLTFX);
typedef HRESULT(WINAPI *LockF)(void *, LPRECT, LPDDSURFACEDESC, DWORD, HANDLE);
typedef HRESULT(WINAPI *UnlockF)(void *, LPVOID);
typedef ULONG(WINAPI *ReleaseF)(void *);

static void *g_dd;      /* the emulator's IDirectDraw2 */
static void *g_primary; /* its primary surface */
static void *g_big;     /* ours: the filtered picture, g_big_w x g_big_h */
static int g_big_w, g_big_h;
static uint32_t *g_fout, *g_ftmp;
static long g_ftmp_n;

/* The picture of src's top 640 x 400 through the filters into g_big, 640 k x 400 k; 0 if it cannot be. */
static int v_filtered(void *src) {
    int w = out_w(), h = V_H * g_vk;
    if (!g_big || g_big_w != w || g_big_h != h) {
        if (g_big) ((ReleaseF)method(g_big, 2))(g_big), g_big = NULL;
        DDSURFACEDESC d = {sizeof d};
        d.dwFlags = DDSD_CAPS | DDSD_WIDTH | DDSD_HEIGHT;
        d.ddsCaps.dwCaps = DDSCAPS_OFFSCREENPLAIN | DDSCAPS_SYSTEMMEMORY;
        d.dwWidth = (DWORD)w, d.dwHeight = (DWORD)h;
        if (!g_dd || ((CreateS)method(g_dd, 6))(g_dd, &d, &g_big, NULL) != DD_OK) return g_big = NULL, 0;
        g_big_w = w, g_big_h = h;
        free(g_fout);
        g_fout = malloc((size_t)w * h * 4);
    }
    DDSURFACEDESC s = {sizeof s}, b = {sizeof b};
    if (((LockF)method(src, 25))(src, NULL, &s, DDLOCK_WAIT | DDLOCK_READONLY, NULL) != DD_OK) return 0;
    int ok = s.ddpfPixelFormat.dwRGBBitCount == 32 && s.lPitch % 4 == 0 && g_fout;
    if (ok) {
        int bw = s.lPitch / 4, bh = (int)s.dwHeight;
        long need = filter_tmp(bw, bh);
        if (need > g_ftmp_n) free(g_ftmp), g_ftmp = malloc((size_t)need * 4), g_ftmp_n = g_ftmp ? need : 0;
        ok = g_ftmp != NULL;
        if (ok) filter_rect((const uint32_t *)s.lpSurface, bw, bh, 0, 0, V_W, V_H, g_vk, g_vfilters, g_fout, g_ftmp);
    }
    ((UnlockF)method(src, 32))(src, NULL);
    if (!ok) return 0;
    if (((LockF)method(g_big, 25))(g_big, NULL, &b, DDLOCK_WAIT | DDLOCK_WRITEONLY, NULL) != DD_OK) return 0;
    ok = b.ddpfPixelFormat.dwRGBBitCount == 32;
    if (ok)
        for (int y = 0; y < h; y++) memcpy((char *)b.lpSurface + (size_t)y * b.lPitch, g_fout + (size_t)y * w, (size_t)w * 4);
    ((UnlockF)method(g_big, 32))(g_big, NULL);
    return ok;
}

static HRESULT WINAPI v_Blt(void *s, LPRECT d, void *src, LPRECT sr, DWORD f, LPDDBLTFX fx) {
    BltF blt = (BltF)orig_of(s, 5);
    if (s == g_primary && d && src && d->right - d->left == V_W && d->bottom - d->top == V_H && windowed()) {
        RECT big = {d->left, d->top, d->left + out_w(), d->top + out_h()};
        if (g_vfilters && v_filtered(src)) {
            RECT all = {0, 0, g_big_w, g_big_h};
            return blt(s, &big, g_big, &all, f, fx);
        }
        return blt(s, &big, src, sr, f, fx);
    }
    return blt(s, d, src, sr, f, fx);
}

static HRESULT WINAPI v_CreateSurface(void *dd, LPDDSURFACEDESC d, void **s, IUnknown *u) {
    HRESULT h = ((CreateS)orig_of(dd, 6))(dd, d, s, u);
    if (h == DD_OK && (d->dwFlags & DDSD_CAPS) && (d->ddsCaps.dwCaps & DDSCAPS_PRIMARYSURFACE)) {
        g_dd = dd, g_primary = *s;
        vt_hook(*s, 5, v_Blt);
    }
    return h;
}

static HRESULT WINAPI v_QueryInterface(void *u, REFIID i, void **o) {
    HRESULT h = ((QueryI)orig_of(u, 0))(u, i, o);
    if (h == DD_OK && *o && IsEqualGUID(i, &V_IID_DD2)) vt_hook(*o, 6, v_CreateSurface);
    return h;
}

static HRESULT WINAPI hk_DirectDrawCreate(GUID *g, LPDIRECTDRAW *dd, IUnknown *u) {
    HRESULT h = DirectDrawCreate(g, dd, u);
    if (h == DD_OK) {
        vt_hook(*dd, 0, v_QueryInterface);
        vt_hook(*dd, 6, v_CreateSurface);
    }
    return h;
}

/* Before any window: DPI aware, so the picture is not enlarged by Windows too; the menus' choices. */
static void v_start(void) {
    wchar_t path[MAX_PATH], a[8];
    v_ini(path);
    g_vwant = (int)GetPrivateProfileIntW(L"view", L"scale", 0, path);
    if (g_vwant < 0 || g_vwant > V_SCALES) g_vwant = 0;
    g_vfilters = (int)GetPrivateProfileIntW(L"view", L"filters", 0, path) & (F_BLEND | F_SMOOTH | F_CRT);
    GetPrivateProfileStringW(L"view", L"aspect", L"1:1", a, 8, path);
    g_v43 = !wcscmp(a, L"4:3");
    g_vspeed = (int)GetPrivateProfileIntW(L"view", L"speed", 1, path);
    int known = 0;
    for (int i = 0; i < V_NRATES; i++) known |= g_vrates[i] == g_vspeed;
    if (!known) g_vspeed = 1;
    g_t_real = g_t_game = GetTickCount();
    typedef BOOL(WINAPI * SetCtx)(HANDLE);
    SetCtx f = (SetCtx)(void *)GetProcAddress(GetModuleHandleA("user32.dll"), "SetProcessDpiAwarenessContext");
    BOOL ok = f && f((HANDLE)-4 /* DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2 */);
    slog("DPI aware: %s; 速度 %d 倍", ok ? "yes" : "no", g_vspeed);
}
