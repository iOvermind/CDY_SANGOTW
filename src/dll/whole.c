/* ---- the whole game enlarged (San3) ----------------------------------------------------------
 *
 * Included by san6cht.c when WHOLE is defined. San3 is built from Windows' own dialogs and buttons laid
 * over its picture, so enlarging only what the game draws leaves them small. Here the game runs aware of
 * the screen's real points (Windows enlarges nothing), every window is made k times its size, and the
 * game is shown everything divided by k: it sees its 640 x 480 and all its windows, points and sizes as
 * before, the way Windows itself shows the screen to programs that know nothing of its scale.
 *
 *   Out of the game (its calls with sizes, the messages it sends or hands on to Windows' procedures):
 *   multiplied by k. Into the game (what the calls answer, the messages its procedures get): divided.
 *   Its drawing: every DC it is given draws k times (GDI's world transform), so its pictures, text and
 *   lines are enlarged by GDI itself. Windows' own controls draw at the real size, with fonts k times.
 *   Its dialogs: laid out again from their templates, each place and size k times the 96-dpi one.
 *
 * A window's frame (borders, caption, scroll bars) is Windows' and stays its real size: the game sees it
 * as the whole number of its points that covers it on each side, so client sizes stay exact. */

#define WH_SCALES 4 /* scales in the 畫面 menu (4: 2560 x 1920, for a 4K screen) */
#define WH_ID(k) (0x7E00 + 16 * (k)) /* system menu commands keep the low four bits clear */
#define WH_BASE_W 640                /* San3's picture */
#define WH_BASE_H 480
#define WH_FRAME_STYLE 0x14CE0000 /* San3's frame (caption, system menu, sizing border, minimize) */

static int g_k = 1;      /* real points to one of the game's */
static int g_k_want; /* picked in the 畫面 menu, kept in <tag>.ini [view] scale; 0: 自動 (the largest that fits) */
static HWND g_wframe;    /* San3's frame, with 畫面 in its system menu */
static HMENU g_wmenu;
static LRESULT CALLBACK vs_proc(HWND h, UINT m, WPARAM wp, LPARAM lp);
static int same_class(LPCSTR a, const char *b);
static INT_PTR CALLBACK vs_dlgproc(HWND h, UINT m, WPARAM wp, LPARAM lp);


static int fdiv(int v) { return v >= 0 ? v / g_k : -((-v + g_k - 1) / g_k); }
static int cdiv(int v) { return -fdiv(-v); }


/* ---- a window's frame ----
 * Windows draws it at the screen's real size; the game is shown it as it is at 100% (96 dpi), as Windows
 * itself shows it to programs that know nothing of the screen's scale. Sizes the game keeps or computes
 * from its frames (its window fitted to its 640 x 480) then come out right. */

typedef struct { int l, t, r, b, gl, gt, gr, gb; } Nc; /* real, and the game's */

typedef BOOL(WINAPI *AdjustForDpi)(LPRECT, DWORD, BOOL, DWORD, UINT);
typedef int(WINAPI *MetricsForDpi)(int, UINT);
static AdjustForDpi g_adjust96;
static MetricsForDpi g_metrics96;

static int metric96(int i) { return g_metrics96 ? g_metrics96(i, 96) : cdiv(GetSystemMetrics(i)); }

static void nc_game(DWORD st, DWORD ex, BOOL menu, Nc *n) {
    RECT r = {0, 0, 0, 0};
    if (g_adjust96) g_adjust96(&r, st & ~(WS_VSCROLL | WS_HSCROLL), menu, ex, 96);
    else AdjustWindowRectEx(&r, st & ~(WS_VSCROLL | WS_HSCROLL), menu, ex), r = (RECT){fdiv(r.left), fdiv(r.top), cdiv(r.right), cdiv(r.bottom)};
    n->gl = -r.left, n->gt = -r.top, n->gr = r.right, n->gb = r.bottom;
    if (st & WS_VSCROLL) n->gr += metric96(SM_CXVSCROLL);
    if (st & WS_HSCROLL) n->gb += metric96(SM_CYHSCROLL);
}

/* A child's border or sunken edge, and the room of its scroll bars, are k times their 96-dpi size here, so
 * that the game's sums come out as at 100%: San3's picture pane fills its frame exactly, and its scroll
 * bars (shown while the frame is still small) go when it is fitted. */
static void scale_dc(HDC dc);
static HFONT font_up(HFONT f);
static int edge_scaled(DWORD st, DWORD ex) {
    return (st & WS_CHILD) && ((st & (WS_BORDER | WS_DLGFRAME)) || (ex & (WS_EX_CLIENTEDGE | WS_EX_STATICEDGE | WS_EX_WINDOWEDGE)));
}

static void nc_of(HWND h, Nc *n) {
    RECT w, c;
    POINT o = {0, 0};
    *n = (Nc){0};
    if (!h || !GetWindowRect(h, &w) || !GetClientRect(h, &c) || !ClientToScreen(h, &o)) return;
    n->l = o.x - w.left, n->t = o.y - w.top, n->r = w.right - o.x - c.right, n->b = w.bottom - o.y - c.bottom;
    if (n->l < 0 || n->t < 0 || n->r < 0 || n->b < 0) n->l = n->t = n->r = n->b = 0;
    DWORD st = (DWORD)GetWindowLongA(h, GWL_STYLE), ex = (DWORD)GetWindowLongA(h, GWL_EXSTYLE);
    nc_game(st, ex, !(st & WS_CHILD) && GetMenu(h), n);
    if (edge_scaled(st, ex)) n->l = n->gl * g_k, n->t = n->gt * g_k, n->r = n->gr * g_k, n->b = n->gb * g_k;
}

/* Before the window is made: both from its styles. */
static void nc_style(DWORD st, DWORD ex, BOOL menu, Nc *n) {
    RECT r = {0, 0, 0, 0};
    AdjustWindowRectEx(&r, st, menu, ex);
    *n = (Nc){-r.left, -r.top, r.right, r.bottom};
    if (st & WS_VSCROLL) n->r += GetSystemMetrics(SM_CXVSCROLL);
    if (st & WS_HSCROLL) n->b += GetSystemMetrics(SM_CYHSCROLL);
    nc_game(st, ex, menu, n);
    if (edge_scaled(st, ex)) n->l = n->gl * g_k, n->t = n->gt * g_k, n->r = n->gr * g_k, n->b = n->gb * g_k;
}

static LRESULT CALLBACK edge_proc(HWND h, UINT m, WPARAM wp, LPARAM lp, UINT_PTR id, DWORD_PTR ref) {
    (void)id, (void)ref;
    DWORD st = (DWORD)GetWindowLongA(h, GWL_STYLE), ex = (DWORD)GetWindowLongA(h, GWL_EXSTYLE);
    if (!edge_scaled(st, ex)) return DefSubclassProc(h, m, wp, lp);
    if (m == WM_NCCALCSIZE) {
        Nc n;
        nc_game(st, ex, FALSE, &n);
        RECT *r = wp ? &((NCCALCSIZE_PARAMS *)lp)->rgrc[0] : (RECT *)lp, win = *r;
        DefSubclassProc(h, m, wp, lp); /* Windows notes there which scroll bars the window shows */
        *r = win;
        r->left += n.gl * g_k, r->top += n.gt * g_k, r->right -= n.gr * g_k, r->bottom -= n.gb * g_k;
        if (r->right < r->left) r->right = r->left;
        if (r->bottom < r->top) r->bottom = r->top;
        return 0;
    }
    if (m == WM_NCPAINT) {
        RECT w, c;
        GetWindowRect(h, &w);
        if (st & (WS_VSCROLL | WS_HSCROLL)) {
            /* Windows' scroll bars (its size) in the room left for them, the rest of it plain. */
            HDC dc = GetWindowDC(h);
            POINT o = {0, 0};
            ClientToScreen(h, &o);
            GetClientRect(h, &c);
            OffsetRect(&c, o.x - w.left, o.y - w.top);
            RECT all = {0, 0, w.right - w.left, w.bottom - w.top};
            ExcludeClipRect(dc, c.left, c.top, c.right, c.bottom);
            FillRect(dc, &all, GetSysColorBrush(COLOR_BTNFACE));
            ReleaseDC(h, dc);
            DefSubclassProc(h, m, wp, lp);
        }
        HDC dc = GetWindowDC(h);
        RECT r = {0, 0, cdiv(w.right - w.left), cdiv(w.bottom - w.top)};
        scale_dc(dc);
        if (st & WS_BORDER) FrameRect(dc, &r, GetSysColorBrush(COLOR_WINDOWFRAME)), InflateRect(&r, -1, -1);
        if (ex & WS_EX_WINDOWEDGE) DrawEdge(dc, &r, EDGE_RAISED, BF_RECT | BF_ADJUST);
        if (ex & WS_EX_CLIENTEDGE) DrawEdge(dc, &r, EDGE_SUNKEN, BF_RECT | BF_ADJUST);
        if (ex & WS_EX_STATICEDGE) DrawEdge(dc, &r, BDR_SUNKENOUTER, BF_RECT | BF_ADJUST);
        ReleaseDC(h, dc);
        return 0;
    }
    return DefSubclassProc(h, m, wp, lp);
}

/* Its frame drawn k times (from now on). */
static void edge_watch(HWND h) {
    DWORD st = (DWORD)GetWindowLongA(h, GWL_STYLE), ex = (DWORD)GetWindowLongA(h, GWL_EXSTYLE);
    if (!(st & WS_CHILD) || !((st & (WS_BORDER | WS_DLGFRAME)) || (ex & (WS_EX_CLIENTEDGE | WS_EX_STATICEDGE | WS_EX_WINDOWEDGE))))
        return;
    SetWindowSubclass(h, edge_proc, 0x5A3, 0);
    SetWindowPos(h, NULL, 0, 0, 0, 0, SWP_NOMOVE | SWP_NOSIZE | SWP_NOZORDER | SWP_NOACTIVATE | SWP_FRAMECHANGED);
}

/* ---- check boxes and radio buttons ----
 * Windows draws their box or circle at the screen's own scale whatever the window's; it is drawn here
 * from its 100% picture, k times, beside the control's text in its font (k times). */

typedef HANDLE(WINAPI *OpenThemeDpi)(HWND, LPCWSTR, UINT);
typedef HRESULT(WINAPI *DrawThemeBg)(HANDLE, HDC, int, int, const RECT *, const RECT *);
typedef HRESULT(WINAPI *CloseTheme)(HANDLE);
static OpenThemeDpi g_theme_open;
static DrawThemeBg g_theme_draw;
static CloseTheme g_theme_close;
typedef HANDLE(WINAPI *WindowTheme)(HWND);
static WindowTheme g_theme_of;

static int check_kind(HWND h) {
    char c[16];
    if (!GetClassNameA(h, c, sizeof c) || lstrcmpiA(c, "Button")) return 0;
    DWORD st = (DWORD)GetWindowLongA(h, GWL_STYLE);
    if (st & BS_PUSHLIKE) return 0;
    switch (st & BS_TYPEMASK) {
    case BS_CHECKBOX: case BS_AUTOCHECKBOX: case BS_3STATE: case BS_AUTO3STATE: return 3; /* BP_CHECKBOX */
    case BS_RADIOBUTTON: case BS_AUTORADIOBUTTON: return 2;                             /* BP_RADIOBUTTON */
    }
    return 0;
}

static void check_paint(HWND h, HDC dc) {
    int part = check_kind(h);
    DWORD st = (DWORD)GetWindowLongA(h, GWL_STYLE);
    RECT c;
    GetClientRect(h, &c);
    HBRUSH br = (HBRUSH)SendMessageW(GetParent(h), WM_CTLCOLORSTATIC, (WPARAM)dc, (LPARAM)h);
    FillRect(dc, &c, br ? br : GetSysColorBrush(COLOR_BTNFACE));

    LRESULT bs = SendMessageW(h, BM_GETSTATE, 0, 0), ui = SendMessageW(h, WM_QUERYUISTATE, 0, 0);
    int off = !IsWindowEnabled(h), on = bs & BST_CHECKED ? 1 : bs & BST_INDETERMINATE ? 2 : 0;
    int s = off ? 4 : bs & BST_PUSHED ? 3 : bs & 0x200 /* BST_HOT */ ? 2 : 1;
    int left_text = (st & BS_LEFTTEXT) != 0;
    int ch = (c.bottom + g_k - 1) / g_k, cw = c.right / g_k, gy = (ch - 13) / 2;
    if ((st & BS_VCENTER) == BS_TOP) gy = 0;
    else if ((st & BS_VCENTER) == BS_BOTTOM) gy = ch - 13;
    RECT g = {left_text ? cw - 13 : 0, gy, left_text ? cw : 13, gy + 13};
    /* As Windows would draw it: with the theme's picture only if the control has one (not San3's). */
    HANDLE th = g_theme_open && g_theme_of && g_theme_of(h) ? g_theme_open(h, L"Button", 96) : NULL;
    int saved = SaveDC(dc);
    scale_dc(dc);
    if (th) g_theme_draw(th, dc, part, s + 4 * on, &g, NULL), g_theme_close(th);
    else DrawFrameControl(dc, &g, DFC_BUTTON, (part == 2 ? DFCS_BUTTONRADIO : DFCS_BUTTONCHECK) |
                                              (on ? DFCS_CHECKED : 0) | (off ? DFCS_INACTIVE : 0) | (s == 3 ? DFCS_PUSHED : 0));
    RestoreDC(dc, saved);

    WCHAR text[512];
    int n = GetWindowTextW(h, text, 512);
    RECT t = c;
    if (left_text) t.right -= 16 * g_k;
    else t.left += 16 * g_k;
    /* Asked through the game's procedure, the font comes back at the game's size. */
    HFONT f = font_up((HFONT)SendMessageW(h, WM_GETFONT, 0, 0)), of = f ? SelectObject(dc, f) : NULL;
    UINT fl = (st & BS_MULTILINE ? DT_WORDBREAK : DT_SINGLELINE) | (ui & UISF_HIDEACCEL ? DT_HIDEPREFIX : 0);
    fl |= (st & BS_CENTER) == BS_CENTER ? DT_CENTER : (st & BS_CENTER) == BS_RIGHT ? DT_RIGHT : DT_LEFT;
    RECT m = t;
    DrawTextW(dc, text, n, &m, fl | DT_CALCRECT);
    int th_ = m.bottom - m.top, y = (st & BS_VCENTER) == BS_TOP ? t.top
                                 : (st & BS_VCENTER) == BS_BOTTOM ? t.bottom - th_ : (t.top + t.bottom - th_) / 2;
    t.top = y, t.bottom = y + th_;
    SetBkMode(dc, TRANSPARENT);
    if (n && off && th) SetTextColor(dc, GetSysColor(COLOR_GRAYTEXT)), DrawTextW(dc, text, n, &t, fl);
    else if (n && off) { /* embossed, as Windows' plain controls: light, then a shadow 1 point up and left */
        RECT e = t;
        OffsetRect(&e, g_k, g_k);
        SetTextColor(dc, GetSysColor(COLOR_BTNHIGHLIGHT)), DrawTextW(dc, text, n, &e, fl);
        SetTextColor(dc, GetSysColor(COLOR_BTNSHADOW)), DrawTextW(dc, text, n, &t, fl);
    } else if (n) DrawTextW(dc, text, n, &t, fl);
    if (n && GetFocus() == h && !(ui & UISF_HIDEFOCUS)) {
        int w = m.right - m.left;
        if (fl & DT_CENTER) m.left = (t.left + t.right - w) / 2;
        else if (fl & DT_RIGHT) m.left = t.right - w;
        else m.left = t.left;
        RECT fr = {m.left - 1, t.top, m.left + w + 1, t.bottom};
        DrawFocusRect(dc, &fr);
    }
    if (of) SelectObject(dc, of);
}

static LRESULT CALLBACK check_proc(HWND h, UINT m, WPARAM wp, LPARAM lp, UINT_PTR id, DWORD_PTR ref) {
    (void)id, (void)ref;
    if (!check_kind(h)) return DefSubclassProc(h, m, wp, lp);
    switch (m) {
    case WM_ERASEBKGND: return 1;
    case WM_PRINTCLIENT: check_paint(h, (HDC)wp); return 0;
    case WM_PAINT: {
        PAINTSTRUCT ps;
        HDC dc = BeginPaint(h, &ps);
        if (dc) check_paint(h, dc);
        EndPaint(h, &ps);
        return 0;
    }
    }
    /* The control draws itself straight away when its state changes: drawn over again at once. */
    switch (m) {
    case WM_LBUTTONDOWN: case WM_LBUTTONUP: case WM_LBUTTONDBLCLK: case WM_MOUSEMOVE: case WM_MOUSELEAVE:
    case WM_KEYDOWN: case WM_KEYUP: case WM_CHAR: case WM_SETFOCUS: case WM_KILLFOCUS: case WM_ENABLE:
    case WM_SETTEXT: case WM_SETFONT: case WM_UPDATEUISTATE: case WM_CAPTURECHANGED: case WM_SYSCOLORCHANGE:
    case WM_THEMECHANGED: case BM_SETCHECK: case BM_SETSTATE: case BM_CLICK: case BM_SETSTYLE: break;
    default: return DefSubclassProc(h, m, wp, lp);
    }
    LRESULT was = SendMessageW(h, BM_GETSTATE, 0, 0) | (IsWindowEnabled(h) ? 0x10000 : 0) | (GetFocus() == h ? 0x20000 : 0);
    LRESULT r = DefSubclassProc(h, m, wp, lp);
    if (!IsWindow(h)) return r;
    LRESULT now = SendMessageW(h, BM_GETSTATE, 0, 0) | (IsWindowEnabled(h) ? 0x10000 : 0) | (GetFocus() == h ? 0x20000 : 0);
    if ((now != was || m == WM_SETTEXT || m == WM_SETFONT || m == WM_UPDATEUISTATE || m == WM_ENABLE || m == BM_SETSTYLE) &&
        IsWindowVisible(h))
        RedrawWindow(h, NULL, NULL, RDW_INVALIDATE | RDW_UPDATENOW);
    return r;
}

/* A child window made or placed by the game: its frame, and its check box. */
static void ctl_watch(HWND h) {
    edge_watch(h);
    if (check_kind(h)) SetWindowSubclass(h, check_proc, 0x5A4, 0);
}

/* A window's rect (in its parent's client, or the screen), real to the game's. */
static void rect_down(RECT *r, const Nc *n) {
    int cl = r->left + n->l, ct = r->top + n->t;
    int L = fdiv(cl), T = fdiv(ct), W = fdiv(r->right - n->r - cl), H = fdiv(r->bottom - n->b - ct);
    if (W < 0) W = 0;
    if (H < 0) H = 0;
    *r = (RECT){L - n->gl, T - n->gt, L + W + n->gr, T + H + n->gb};
}

static int pos_up(int v, int nc, int g) { return (v + g) * g_k - nc; }
static int pos_down(int v, int nc, int g) { return fdiv(v + nc) - g; }
static int len_up(int v, int a, int b, int ga, int gb) {
    int c = v - ga - gb;
    return (c > 0 ? c * g_k : 0) + a + b;
}
static int len_down(int v, int a, int b, int ga, int gb) {
    int c = v - a - b;
    return (c > 0 ? fdiv(c) : 0) + ga + gb;
}

static LPARAM pt_up(LPARAM lp) { return MAKELPARAM((short)LOWORD(lp) * g_k, (short)HIWORD(lp) * g_k); }
static LPARAM pt_down(LPARAM lp) { return MAKELPARAM(fdiv((short)LOWORD(lp)), fdiv((short)HIWORD(lp))); }

/* ---- drawing ---- */

static void scale_dc(HDC dc) {
    if (!dc || g_k == 1) return;
    SetGraphicsMode(dc, GM_ADVANCED);
    XFORM x = {(FLOAT)g_k, 0, 0, (FLOAT)g_k, 0, 0};
    SetWorldTransform(dc, &x);
}

static void unscale_dc(HDC dc) {
    if (!dc || GetGraphicsMode(dc) != GM_ADVANCED) return;
    ModifyWorldTransform(dc, NULL, MWT_IDENTITY);
    SetGraphicsMode(dc, GM_COMPATIBLE);
}

static int scaled_dc(HDC dc) {
    XFORM x;
    return g_k > 1 && dc && GetGraphicsMode(dc) == GM_ADVANCED && GetWorldTransform(dc, &x) && x.eM11 > 1.5f;
}

/* A region k times (a clipping region is in the device's points). */
static HRGN rgn_up(HRGN r) {
    DWORD n = GetRegionData(r, 0, NULL);
    RGNDATA *d = n ? HeapAlloc(GetProcessHeap(), 0, n) : NULL;
    HRGN out = NULL;
    if (d && GetRegionData(r, n, d)) {
        XFORM x = {(FLOAT)g_k, 0, 0, (FLOAT)g_k, 0, 0};
        out = ExtCreateRegion(&x, n, d);
    }
    if (d) HeapFree(GetProcessHeap(), 0, d);
    return out;
}

/* ---- fonts: the game's (its size) and the controls' (k times) ---- */

typedef struct { HFONT logical, real[WH_SCALES + 1]; } FontPair;
static FontPair g_font_pairs[256];
static int g_nfont_pairs;
typedef struct { HFONT f, logical; HWND owner; } FontAlias; /* a dialog's own font (from its template) */
static FontAlias g_alias[64];

static HFONT font_scaled(HFONT f, int num, int den) {
    LOGFONTW lf;
    if (!GetObjectW(f, sizeof lf, &lf)) return NULL;
    lf.lfHeight = lf.lfHeight * num / den, lf.lfWidth = lf.lfWidth * num / den;
    return CreateFontIndirectW(&lf);
}

static FontPair *font_pair(HFONT f, int *is_real) {
    for (int i = 0; i < g_nfont_pairs; i++) {
        if (g_font_pairs[i].logical == f) return *is_real = 0, &g_font_pairs[i];
        for (int k = 2; k <= WH_SCALES; k++)
            if (g_font_pairs[i].real[k] == f) return *is_real = 1, &g_font_pairs[i];
    }
    return NULL;
}

static FontPair *font_add(HFONT logical) {
    if (g_nfont_pairs == 256) return NULL;
    g_font_pairs[g_nfont_pairs] = (FontPair){logical, {0}};
    return &g_font_pairs[g_nfont_pairs++];
}

static HFONT real_of(FontPair *p) {
    if (g_k == 1) return p->logical;
    if (!p->real[g_k]) p->real[g_k] = font_scaled(p->logical, g_k, 1);
    return p->real[g_k] ? p->real[g_k] : p->logical;
}

static HFONT font_up(HFONT f) {
    if (!f || g_k == 1) return f;
    int is_real;
    FontPair *p = font_pair(f, &is_real);
    if (p) return is_real ? f : real_of(p);
    for (int i = 0; i < 64; i++)
        if (g_alias[i].f == f) return f;
    p = font_add(f); /* a font of the game's own */
    return p ? real_of(p) : f;
}

static HFONT font_down(HFONT f) {
    if (!f) return f;
    for (int i = 0; i < 64; i++)
        if (g_alias[i].f == f && g_alias[i].owner) return g_alias[i].logical;
    int is_real;
    FontPair *p = font_pair(f, &is_real);
    if (p) return p->logical;
    if (g_k == 1) return f;
    HFONT l = font_scaled(f, 1, g_k); /* Windows' own (a control's default): its size to the game */
    if (!l || !(p = font_add(l))) return f;
    p->real[g_k] = f;
    return l;
}

static BOOL WINAPI wh_DeleteObject(HGDIOBJ o) {
    if (o && GetObjectType(o) == OBJ_FONT) {
        int is_real;
        FontPair *p = font_pair((HFONT)o, &is_real);
        if (p && !is_real) {
            for (int k = 2; k <= WH_SCALES; k++)
                if (p->real[k]) DeleteObject(p->real[k]);
            *p = g_font_pairs[--g_nfont_pairs];
        }
    }
    return DeleteObject(o);
}

/* ---- the game's window procedures, wrapped ---- */

typedef struct { HWND h; void *proc; } Inner;
#define NINNER 4096
#define GONE ((HWND)(INT_PTR)-1)
static Inner g_inner[NINNER], g_inner_dlg[NINNER];

static Inner *inner_slot(Inner *t, HWND h, int add) {
    unsigned i = (unsigned)(((UINT_PTR)h >> 1) * 2654435761u) % NINNER;
    Inner *free_at = NULL;
    for (int n = 0; n < NINNER; n++, i = (i + 1) % NINNER) {
        if (t[i].h == h) return &t[i];
        if (t[i].h == GONE && !free_at) free_at = &t[i];
        if (!t[i].h) {
            if (!add) return NULL;
            Inner *s = free_at ? free_at : &t[i];
            s->h = h, s->proc = NULL;
            return s;
        }
    }
    if (add && free_at) return free_at->h = h, free_at->proc = NULL, free_at;
    return NULL;
}

static void inner_forget(Inner *t, HWND h) {
    Inner *s = inner_slot(t, h, 0);
    if (s) s->h = GONE, s->proc = NULL;
}

/* The game's classes are registered with vs_proc; their procedures are kept here by atom. */
static struct { ATOM atom; WNDPROC proc; } g_class_proc[64];
static int g_nclass_proc;

static WNDPROC class_proc(HWND h) {
    ATOM a = (ATOM)GetClassWord(h, GCW_ATOM);
    for (int i = 0; i < g_nclass_proc; i++)
        if (g_class_proc[i].atom == a) return g_class_proc[i].proc;
    return NULL;
}

static WNDPROC inner_of(HWND h) {
    Inner *s = inner_slot(g_inner, h, 0);
    if (s && s->proc) return (WNDPROC)s->proc;
    WNDPROC p = class_proc(h);
    if (p && (s = inner_slot(g_inner, h, 1))) s->proc = (void *)p;
    return p;
}

/* What the game sees as a window's procedure. */
static WNDPROC whole_inner(HWND h, WNDPROC p) { return p == vs_proc ? inner_of(h) : p; }

static ATOM wh_register(WNDCLASSA *c) {
    WNDPROC game = c->lpfnWndProc;
    int wrap = in_exe((void *)game) && g_nclass_proc < 64;
    if (wrap) c->lpfnWndProc = vs_proc;
    ATOM a = RegisterClassA(c);
    if (a && wrap) g_class_proc[g_nclass_proc].atom = a, g_class_proc[g_nclass_proc++].proc = game;
    if (!a && wrap) c->lpfnWndProc = game;
    return a;
}

static WNDPROC class_game_proc(LPCSTR cls, HINSTANCE inst) {
    WNDCLASSA wc;
    if (!GetClassInfoA(inst, cls, &wc)) return NULL;
    ATOM a = (ATOM)(IS_INTRESOURCE(cls) ? (UINT_PTR)cls : GlobalFindAtomA(cls));
    for (int i = 0; i < g_nclass_proc; i++)
        if (g_class_proc[i].atom == a) return g_class_proc[i].proc;
    return NULL;
}

static BOOL WINAPI wh_GetClassInfoA(HINSTANCE inst, LPCSTR cls, LPWNDCLASSA wc) {
    BOOL ok = GetClassInfoA(inst, cls, wc);
    if (ok && wc->lpfnWndProc == vs_proc) {
        WNDPROC p = class_game_proc(cls, inst);
        if (p) wc->lpfnWndProc = p;
    }
    return ok;
}

static BOOL WINAPI wh_GetClassInfoExA(HINSTANCE inst, LPCSTR cls, LPWNDCLASSEXA wc) {
    BOOL ok = GetClassInfoExA(inst, cls, wc);
    if (ok && wc->lpfnWndProc == vs_proc) {
        WNDPROC p = class_game_proc(cls, inst);
        if (p) wc->lpfnWndProc = p;
    }
    return ok;
}

static DWORD WINAPI wh_GetClassLongA(HWND h, int i) {
    DWORD v = GetClassLongA(h, i);
    if (i == GCL_WNDPROC && (WNDPROC)(UINT_PTR)v == vs_proc) {
        WNDPROC p = class_proc(h);
        if (p) v = (DWORD)(UINT_PTR)p;
    }
    return v;
}

static LONG WINAPI wh_SetWindowLongA(HWND h, int i, LONG v) {
    if (i == GWL_WNDPROC) {
        WNDPROC cur = (WNDPROC)(UINT_PTR)GetWindowLongA(h, GWL_WNDPROC);
        if (cur == vs_proc) {
            WNDPROC old = inner_of(h);
            Inner *s = inner_slot(g_inner, h, 1);
            if (s) s->proc = (void *)(UINT_PTR)v;
            return (LONG)(UINT_PTR)old;
        }
        if (in_exe((void *)(UINT_PTR)v)) {
            Inner *s = inner_slot(g_inner, h, 1);
            if (s) {
                s->proc = (void *)(UINT_PTR)v;
                return SetWindowLongA(h, GWL_WNDPROC, (LONG)(UINT_PTR)vs_proc);
            }
        }
    } else if (i == DWL_DLGPROC && (DLGPROC)(UINT_PTR)GetWindowLongA(h, DWL_DLGPROC) == vs_dlgproc) {
        Inner *s = inner_slot(g_inner_dlg, h, 1);
        LONG old = s ? (LONG)(UINT_PTR)s->proc : 0;
        if (s) s->proc = (void *)(UINT_PTR)v;
        return old;
    }
    return SetWindowLongA(h, i, v);
}

static LONG WINAPI wh_GetWindowLongA(HWND h, int i) {
    LONG v = GetWindowLongA(h, i);
    if (i == GWL_WNDPROC && (WNDPROC)(UINT_PTR)v == vs_proc) return (LONG)(UINT_PTR)inner_of(h);
    if (i == DWL_DLGPROC && (DLGPROC)(UINT_PTR)v == vs_dlgproc) {
        Inner *s = inner_slot(g_inner_dlg, h, 0);
        return s ? (LONG)(UINT_PTR)s->proc : 0;
    }
    return v;
}

/* ---- messages: real to the game's (down) and back (up) ---- */

enum { K_NONE, K_PT, K_SPT, K_SIZE, K_MOVE, K_WINPOS, K_MINMAX, K_CREATE, K_DRAW, K_MEASURE, K_DC, K_COLOR,
       K_SETFONT, K_GETFONT, K_LV };

static int kind_of(UINT m, WPARAM wp) {
    if ((m >= 0x200 && m <= 0x20D && m != WM_MOUSEWHEEL) || m == 0x2A1 /* WM_MOUSEHOVER */) return K_PT;
    if ((m >= 0xA0 && m <= 0xAD) || m == 0x2A0 /* WM_NCMOUSEHOVER */) return K_SPT;
    if (m >= WM_CTLCOLORMSGBOX && m <= WM_CTLCOLORSTATIC) return K_COLOR;
    switch (m) {
    case WM_MOUSEWHEEL: case 0x20E: case WM_NCHITTEST: case WM_CONTEXTMENU: return K_SPT;
    case WM_SIZE: return K_SIZE;
    case WM_MOVE: return K_MOVE;
    case WM_WINDOWPOSCHANGING: case WM_WINDOWPOSCHANGED: return K_WINPOS;
    case WM_GETMINMAXINFO: return K_MINMAX;
    case WM_NCCREATE: case WM_CREATE: return K_CREATE;
    case WM_DRAWITEM: return K_DRAW;
    case WM_MEASUREITEM: return K_MEASURE;
    case WM_ERASEBKGND: case WM_PRINTCLIENT: case WM_PRINT: return K_DC;
    case WM_SETFONT: return K_SETFONT;
    case WM_GETFONT: return K_GETFONT;
    case WM_PARENTNOTIFY: return LOWORD(wp) >= 0x201 && LOWORD(wp) <= 0x20D ? K_PT : K_NONE;
    }
    return K_NONE;
}

typedef struct {
    UINT m;
    WPARAM wp;
    LPARAM lp;
    int kind, saved;
    HDC dc;
    union { WINDOWPOS wp; MINMAXINFO mm; CREATESTRUCTA cs; RECT rc; } was, set;
    const void *outer; /* K_MEASURE: the measuring this one is inside */
} Xl;

/* The MEASUREITEMSTRUCT being converted: the game (MFC) passes the question on to the control, whose
 * procedure sees the same structure, already in the game's points. */
static const void *g_measuring;

/* ---- list views: the sizes in their messages, and their pictures ----
 * The game asks a list view for its items' rects and its columns' widths and draws them itself, and gives it
 * pictures (check boxes) of the 100% size: these go to the list view k times, made bigger. */

typedef struct { HIMAGELIST orig, scaled[WH_SCALES + 1]; } Pics;
static Pics g_pics[64];

static HIMAGELIST pics_scaled(HIMAGELIST il, int k) {
    int cx, cy, n = ImageList_GetImageCount(il);
    if (k == 1 || !ImageList_GetIconSize(il, &cx, &cy) || n <= 0) return il;
    HIMAGELIST o = ImageList_Create(cx * k, cy * k, ILC_COLOR24 | ILC_MASK, n, 1);
    if (!o) return il;
    HDC s = CreateCompatibleDC(NULL), d = CreateCompatibleDC(NULL), sc = GetDC(NULL);
    for (int i = 0; i < n; i++) {
        IMAGEINFO ii;
        if (!ImageList_GetImageInfo(il, i, &ii)) break;
        RECT r = ii.rcImage;
        HBITMAP b = CreateCompatibleBitmap(sc, cx * k, cy * k), m = CreateBitmap(cx * k, cy * k, 1, 1, NULL);
        HGDIOBJ os = SelectObject(s, ii.hbmImage), od = SelectObject(d, b);
        SetStretchBltMode(d, COLORONCOLOR);
        StretchBlt(d, 0, 0, cx * k, cy * k, s, r.left, r.top, cx, cy, SRCCOPY);
        if (ii.hbmMask) {
            SelectObject(s, ii.hbmMask), SelectObject(d, m);
            StretchBlt(d, 0, 0, cx * k, cy * k, s, r.left, r.top, cx, cy, SRCCOPY);
        }
        SelectObject(s, os), SelectObject(d, od);
        ImageList_Add(o, b, ii.hbmMask ? m : NULL);
        DeleteObject(b), DeleteObject(m);
    }
    ReleaseDC(NULL, sc), DeleteDC(s), DeleteDC(d);
    return o;
}

/* The list view's pictures for the game's (at this scale). */
static HIMAGELIST pics_up(HIMAGELIST il) {
    if (!il || g_k == 1) return il;
    Pics *free_ = NULL;
    for (int i = 0; i < 64; i++) {
        Pics *p = &g_pics[i];
        for (int k = 2; k <= WH_SCALES; k++)
            if (p->scaled[k] == il) return il;
        if (p->orig == il) {
            if (!p->scaled[g_k]) p->scaled[g_k] = pics_scaled(il, g_k);
            return p->scaled[g_k];
        }
        if (!p->orig && !free_) free_ = p;
    }
    if (!free_) return il;
    free_->orig = il, free_->scaled[g_k] = pics_scaled(il, g_k);
    return free_->scaled[g_k];
}

static HIMAGELIST pics_down(HIMAGELIST il) {
    if (!il) return il;
    for (int i = 0; i < 64; i++)
        for (int k = 2; k <= WH_SCALES; k++)
            if (g_pics[i].scaled[k] == il) return g_pics[i].orig;
    return il;
}

static int is_lv(HWND h) {
    char c[16];
    return GetClassNameA(h, c, sizeof c) && !lstrcmpiA(c, "SysListView32");
}

static int lv_mul(int v, int up) { return up ? v * g_k : fdiv(v); }
static LPARAM lv_pt(LPARAM lp, int up) {
    return MAKELPARAM((WORD)lv_mul((short)LOWORD(lp), up), (WORD)lv_mul((short)HIWORD(lp), up));
}

/* On the way in: what the sender gives, to the receiver's points (up: the game's to Windows'). */
static void lv_in(Xl *x, int up) {
    switch (x->m) {
    case LVM_SETCOLUMNWIDTH:
        if ((short)LOWORD(x->lp) >= 0) x->lp = MAKELPARAM((WORD)lv_mul((short)LOWORD(x->lp), up), 0);
        break;
    case LVM_INSERTCOLUMNA: case LVM_INSERTCOLUMNW: case LVM_SETCOLUMNA: case LVM_SETCOLUMNW: {
        LVCOLUMNA *c = (LVCOLUMNA *)x->lp;
        if (c && (c->mask & LVCF_WIDTH)) x->was.rc.left = c->cx, c->cx = lv_mul(c->cx, up);
        break;
    }
    case LVM_HITTEST: case LVM_SUBITEMHITTEST: {
        LVHITTESTINFO *t = (LVHITTESTINFO *)x->lp;
        if (t) x->was.rc.left = t->pt.x, x->was.rc.top = t->pt.y, t->pt.x = lv_mul(t->pt.x, up), t->pt.y = lv_mul(t->pt.y, up);
        break;
    }
    case LVM_SETITEMPOSITION: x->lp = lv_pt(x->lp, up); break;
    case LVM_SETITEMPOSITION32: {
        POINT *p = (POINT *)x->lp;
        if (p) x->was.rc.left = p->x, x->was.rc.top = p->y, p->x = lv_mul(p->x, up), p->y = lv_mul(p->y, up);
        break;
    }
    case LVM_SCROLL: x->wp = (WPARAM)lv_mul((int)x->wp, up), x->lp = lv_mul((int)x->lp, up); break;
    case LVM_SETICONSPACING: if (x->lp != -1) x->lp = lv_pt(x->lp, up); break;
    case LVM_SETIMAGELIST: x->lp = (LPARAM)(up ? pics_up((HIMAGELIST)x->lp) : pics_down((HIMAGELIST)x->lp)); break;
    }
}

/* On the way back: what the receiver gives back, to the sender's points; the sender's own struct as it was. */
static void lv_out(Xl *x, LRESULT *r, int up) {
    switch (x->m) {
    case LVM_GETITEMRECT: case LVM_GETSUBITEMRECT: case LVM_GETVIEWRECT: {
        RECT *q = (RECT *)x->lp;
        if (*r && q) {
            if (up) *q = (RECT){fdiv(q->left), fdiv(q->top), cdiv(q->right), cdiv(q->bottom)};
            else q->left *= g_k, q->top *= g_k, q->right *= g_k, q->bottom *= g_k;
        }
        break;
    }
    case LVM_GETITEMPOSITION: case LVM_GETORIGIN: {
        POINT *p = (POINT *)x->lp;
        if (*r && p) p->x = up ? fdiv(p->x) : p->x * g_k, p->y = up ? fdiv(p->y) : p->y * g_k;
        break;
    }
    case LVM_GETCOLUMNWIDTH: *r = up ? fdiv((int)*r) : *r * g_k; break;
    case LVM_GETSTRINGWIDTHA: case LVM_GETSTRINGWIDTHW: *r = up ? cdiv((int)*r) : *r * g_k; break;
    case LVM_GETITEMSPACING: *r = (LRESULT)(DWORD)lv_pt(*r, up); break;
    case LVM_GETCOLUMNA: case LVM_GETCOLUMNW: {
        LVCOLUMNA *c = (LVCOLUMNA *)x->lp;
        if (*r && c && (c->mask & LVCF_WIDTH)) c->cx = up ? fdiv(c->cx) : c->cx * g_k;
        break;
    }
    case LVM_INSERTCOLUMNA: case LVM_INSERTCOLUMNW: case LVM_SETCOLUMNA: case LVM_SETCOLUMNW: {
        LVCOLUMNA *c = (LVCOLUMNA *)x->lp;
        if (c && (c->mask & LVCF_WIDTH)) c->cx = x->was.rc.left;
        break;
    }
    case LVM_HITTEST: case LVM_SUBITEMHITTEST: {
        LVHITTESTINFO *t = (LVHITTESTINFO *)x->lp;
        if (t) t->pt.x = x->was.rc.left, t->pt.y = x->was.rc.top;
        break;
    }
    case LVM_SETITEMPOSITION32: {
        POINT *p = (POINT *)x->lp;
        if (p) p->x = x->was.rc.left, p->y = x->was.rc.top;
        break;
    }
    case LVM_SETIMAGELIST: case LVM_GETIMAGELIST:
        *r = (LRESULT)(up ? pics_down((HIMAGELIST)*r) : pics_up((HIMAGELIST)*r));
        break;
    }
}

static void winpos_conv(WINDOWPOS *p, int down) {
    Nc n;
    nc_of(p->hwnd, &n);
    if (!(p->flags & SWP_NOMOVE))
        p->x = down ? pos_down(p->x, n.l, n.gl) : pos_up(p->x, n.l, n.gl), p->y = down ? pos_down(p->y, n.t, n.gt) : pos_up(p->y, n.t, n.gt);
    if (!(p->flags & SWP_NOSIZE))
        p->cx = down ? len_down(p->cx, n.l, n.r, n.gl, n.gr) : len_up(p->cx, n.l, n.r, n.gl, n.gr),
        p->cy = down ? len_down(p->cy, n.t, n.b, n.gt, n.gb) : len_up(p->cy, n.t, n.b, n.gt, n.gb);
}

static void minmax_conv(HWND h, MINMAXINFO *p, int down) {
    Nc n;
    nc_of(h, &n);
    POINT *s[] = {&p->ptMaxSize, &p->ptMinTrackSize, &p->ptMaxTrackSize};
    for (int i = 0; i < 3; i++)
        s[i]->x = down ? len_down(s[i]->x, n.l, n.r, n.gl, n.gr) : len_up(s[i]->x, n.l, n.r, n.gl, n.gr),
        s[i]->y = down ? len_down(s[i]->y, n.t, n.b, n.gt, n.gb) : len_up(s[i]->y, n.t, n.b, n.gt, n.gb);
    p->ptMaxPosition.x = down ? pos_down(p->ptMaxPosition.x, n.l, n.gl) : pos_up(p->ptMaxPosition.x, n.l, n.gl);
    p->ptMaxPosition.y = down ? pos_down(p->ptMaxPosition.y, n.t, n.gt) : pos_up(p->ptMaxPosition.y, n.t, n.gt);
}

static void create_conv(CREATESTRUCTA *c, int down) {
    Nc n;
    nc_style((DWORD)c->style, c->dwExStyle, c->hMenu && !(c->style & WS_CHILD), &n);
    if (c->x != CW_USEDEFAULT)
        c->x = down ? pos_down(c->x, n.l, n.gl) : pos_up(c->x, n.l, n.gl), c->y = down ? pos_down(c->y, n.t, n.gt) : pos_up(c->y, n.t, n.gt);
    if (c->cx != CW_USEDEFAULT)
        c->cx = down ? len_down(c->cx, n.l, n.r, n.gl, n.gr) : len_up(c->cx, n.l, n.r, n.gl, n.gr),
        c->cy = down ? len_down(c->cy, n.t, n.b, n.gt, n.gb) : len_up(c->cy, n.t, n.b, n.gt, n.gb);
}

/* A field the other side left as it was handed gets its exact value back (nothing lost to rounding). */
#define KEEP(f) (now->f == set->f ? was->f : conv->f)
static void winpos_back(WINDOWPOS *now, const WINDOWPOS *was, const WINDOWPOS *set, int down) {
    WINDOWPOS c = *now, *conv = &c;
    winpos_conv(conv, down);
    now->x = KEEP(x), now->y = KEEP(y), now->cx = KEEP(cx), now->cy = KEEP(cy);
}
static void minmax_back(HWND h, MINMAXINFO *now, const MINMAXINFO *was, const MINMAXINFO *set, int down) {
    MINMAXINFO c = *now, *conv = &c;
    minmax_conv(h, conv, down);
    now->ptMaxSize.x = KEEP(ptMaxSize.x), now->ptMaxSize.y = KEEP(ptMaxSize.y);
    now->ptMaxPosition.x = KEEP(ptMaxPosition.x), now->ptMaxPosition.y = KEEP(ptMaxPosition.y);
    now->ptMinTrackSize.x = KEEP(ptMinTrackSize.x), now->ptMinTrackSize.y = KEEP(ptMinTrackSize.y);
    now->ptMaxTrackSize.x = KEEP(ptMaxTrackSize.x), now->ptMaxTrackSize.y = KEEP(ptMaxTrackSize.y);
}
#undef KEEP

/* A control's DC comes with its font (k times) selected: the game draws in it with its own size. */
static void game_font(HDC dc) {
    HFONT f = (HFONT)GetCurrentObject(dc, OBJ_FONT), l = f ? font_down(f) : NULL;
    if (l && l != f) SelectObject(dc, l);
}

/* down: Windows' message to the game's procedure. */
static void xl_down(HWND h, UINT m, WPARAM wp, LPARAM lp, Xl *x) {
    if (m >= LVM_FIRST && m < LVM_FIRST + 0x100 && g_k > 1 && is_lv(h)) {
        *x = (Xl){.m = m, .wp = wp, .lp = lp, .kind = K_LV};
        lv_in(x, 0);
        return;
    }
    x->m = m, x->wp = wp, x->lp = lp, x->kind = kind_of(m, wp), x->saved = 0, x->dc = NULL;
    switch (x->kind) {
    case K_PT: case K_MOVE: x->lp = pt_down(lp); break;
    case K_SPT: if (lp != -1) x->lp = pt_down(lp); break;
    case K_SIZE: x->lp = MAKELPARAM(fdiv(LOWORD(lp)), fdiv(HIWORD(lp))); break;
    case K_WINPOS: if (lp) x->was.wp = *(WINDOWPOS *)lp, winpos_conv((WINDOWPOS *)lp, 1), x->set.wp = *(WINDOWPOS *)lp; break;
    case K_MINMAX: if (lp) x->was.mm = *(MINMAXINFO *)lp, minmax_conv(h, (MINMAXINFO *)lp, 1), x->set.mm = *(MINMAXINFO *)lp; break;
    case K_CREATE: if (lp) x->was.cs = *(CREATESTRUCTA *)lp, create_conv((CREATESTRUCTA *)lp, 1); break;
    case K_DRAW:
        if (lp) {
            DRAWITEMSTRUCT *d = (DRAWITEMSTRUCT *)lp;
            RECT *r = &d->rcItem;
            x->was.rc = *r;
            *r = (RECT){fdiv(r->left), fdiv(r->top), cdiv(r->right), cdiv(r->bottom)};
            x->dc = d->hDC, x->saved = SaveDC(x->dc), scale_dc(x->dc), game_font(x->dc);
        }
        break;
    case K_MEASURE: /* Windows' guess (its points) to the game's, and kept as it was if the game leaves it */
        if (lp && (const void *)lp == g_measuring) {
            x->kind = K_NONE;
            break;
        }
        if (lp) {
            x->outer = g_measuring, g_measuring = (const void *)lp;
            MEASUREITEMSTRUCT *mi = (MEASUREITEMSTRUCT *)lp;
            x->was.rc = (RECT){(LONG)mi->itemWidth, (LONG)mi->itemHeight, 0, 0};
            mi->itemWidth = (UINT)cdiv((int)mi->itemWidth), mi->itemHeight = (UINT)cdiv((int)mi->itemHeight);
            x->set.rc = (RECT){(LONG)mi->itemWidth, (LONG)mi->itemHeight, 0, 0};
        }
        break;
    case K_DC: x->dc = (HDC)wp, x->saved = SaveDC(x->dc), scale_dc(x->dc), game_font(x->dc); break;
    case K_COLOR: x->dc = (HDC)wp, scale_dc(x->dc); break;
    case K_SETFONT: x->wp = (WPARAM)font_down((HFONT)wp); break;
    }
}

/* The row height Windows offers an owner-drawn list, when the game keeps it: Windows measures with the font
 * and small icons it had then (a list view does not measure again when its font is changed, San3's 搜尋武將
 * kept 24 points from the dialog's font of the screen), so it is what Windows offers at 100%, from the
 * game's font and a 16-point icon, times the scale. */
static int guess_up(HWND d, const MEASUREITEMSTRUCT *mi, int was) {
    HWND c = GetDlgItem(d, (int)mi->CtlID);
    HFONT f = c ? font_down((HFONT)SendMessageA(c, WM_GETFONT, 0, 0)) : NULL;
    if (!f) return was;
    HDC dc = CreateCompatibleDC(NULL);
    HGDIOBJ o = SelectObject(dc, f);
    TEXTMETRICA tm;
    int h = GetTextMetricsA(dc, &tm) ? tm.tmHeight : 0;
    SelectObject(dc, o);
    DeleteDC(dc);
    if (!h) return was;
    if (mi->CtlType == ODT_LISTVIEW && h < 16) h = 16;
    return h * g_k;
}

static void xl_down_done(HWND h, Xl *x, LRESULT *r) {
    switch (x->kind) {
    case K_LV: lv_out(x, r, 0); break;
    case K_WINPOS: if (x->lp) winpos_back((WINDOWPOS *)x->lp, &x->was.wp, &x->set.wp, 0); break;
    case K_MINMAX: if (x->lp) minmax_back(h, (MINMAXINFO *)x->lp, &x->was.mm, &x->set.mm, 0); break;
    case K_CREATE: if (x->lp) *(CREATESTRUCTA *)x->lp = x->was.cs; break;
    case K_DRAW: if (x->lp) ((DRAWITEMSTRUCT *)x->lp)->rcItem = x->was.rc, RestoreDC(x->dc, x->saved); break;
    case K_MEASURE:
        if (x->lp) {
            MEASUREITEMSTRUCT *mi = (MEASUREITEMSTRUCT *)x->lp;
            mi->itemWidth = mi->itemWidth == (UINT)x->set.rc.left ? (UINT)x->was.rc.left : mi->itemWidth * g_k;
            mi->itemHeight = mi->itemHeight == (UINT)x->set.rc.top ? (UINT)guess_up(h, mi, x->was.rc.top) : mi->itemHeight * g_k;
            g_measuring = x->outer;
        }
        break;
    case K_DC: RestoreDC(x->dc, x->saved); break;
    case K_COLOR: unscale_dc(x->dc); break;
    case K_GETFONT: *r = (LRESULT)font_up((HFONT)*r); break;
    }
}

/* up: the game's message to Windows' procedure (or to any window, sent). */
static void xl_up(HWND h, UINT m, WPARAM wp, LPARAM lp, Xl *x) {
    (void)h;
    x->m = m, x->wp = wp, x->lp = lp, x->kind = kind_of(m, wp), x->saved = 0, x->dc = NULL;
    if (m >= LVM_FIRST && m < LVM_FIRST + 0x100 && g_k > 1 && is_lv(h)) {
        x->kind = K_LV;
        lv_in(x, 1);
        return;
    }
    switch (x->kind) {
    case K_PT: case K_MOVE: x->lp = pt_up(lp); break;
    case K_SPT: if (lp != -1) x->lp = pt_up(lp); break;
    case K_SIZE: x->lp = MAKELPARAM(LOWORD(lp) * g_k, HIWORD(lp) * g_k); break;
    case K_WINPOS: if (lp) x->was.wp = *(WINDOWPOS *)lp, winpos_conv((WINDOWPOS *)lp, 0), x->set.wp = *(WINDOWPOS *)lp; break;
    case K_MINMAX: if (lp) x->was.mm = *(MINMAXINFO *)lp, minmax_conv(h, (MINMAXINFO *)lp, 0), x->set.mm = *(MINMAXINFO *)lp; break;
    case K_CREATE: if (lp) x->was.cs = *(CREATESTRUCTA *)lp, create_conv((CREATESTRUCTA *)lp, 0); break;
    case K_DRAW:
        if (lp) {
            DRAWITEMSTRUCT *d = (DRAWITEMSTRUCT *)lp;
            RECT *r = &d->rcItem;
            x->was.rc = *r;
            *r = (RECT){r->left * g_k, r->top * g_k, r->right * g_k, r->bottom * g_k};
            x->dc = d->hDC, x->saved = SaveDC(x->dc), unscale_dc(x->dc);
        }
        break;
    case K_DC: x->dc = (HDC)wp, x->saved = SaveDC(x->dc), unscale_dc(x->dc); break;
    case K_SETFONT: x->wp = (WPARAM)font_up((HFONT)wp); break;
    }
}

static void xl_up_done(HWND h, Xl *x, LRESULT *r) {
    switch (x->kind) {
    case K_LV: lv_out(x, r, 1); break;
    case K_WINPOS: if (x->lp) winpos_back((WINDOWPOS *)x->lp, &x->was.wp, &x->set.wp, 1); break;
    case K_MINMAX: if (x->lp) minmax_back(h, (MINMAXINFO *)x->lp, &x->was.mm, &x->set.mm, 1); break;
    case K_CREATE: if (x->lp) *(CREATESTRUCTA *)x->lp = x->was.cs; break;
    case K_DRAW: if (x->lp) ((DRAWITEMSTRUCT *)x->lp)->rcItem = x->was.rc, RestoreDC(x->dc, x->saved); break;
    case K_DC: RestoreDC(x->dc, x->saved); break;
    case K_GETFONT: *r = (LRESULT)font_down((HFONT)*r); break;
    }
}

/* ---- dialogs: laid out again from their templates ---- */

typedef struct {
    DWORD style, ex;
    int n, x, y, cx, cy, extended;
    WORD pt, weight;
    BYTE italic, charset;
    const WCHAR *face;
    const BYTE *items;
} Tpl;

static const WCHAR *sz_skip(const WCHAR *p) {
    if (*p == 0xFFFF) return p + 2;
    while (*p++) {}
    return p;
}

static const BYTE *align4(const void *p) { return (const BYTE *)(((UINT_PTR)p + 3) & ~(UINT_PTR)3); }

static int tpl_parse(const void *t, Tpl *o) {
    const BYTE *b = t;
    const WORD *w = t;
    const WCHAR *p;
    *o = (Tpl){0};
    if (w[0] == 1 && w[1] == 0xFFFF) {
        o->extended = 1, o->ex = *(DWORD *)(b + 8), o->style = *(DWORD *)(b + 12), o->n = *(WORD *)(b + 16);
        o->x = *(short *)(b + 18), o->y = *(short *)(b + 20), o->cx = *(short *)(b + 22), o->cy = *(short *)(b + 24);
        p = (const WCHAR *)(b + 26);
    } else {
        o->style = *(DWORD *)b, o->ex = *(DWORD *)(b + 4), o->n = *(WORD *)(b + 8);
        o->x = *(short *)(b + 10), o->y = *(short *)(b + 12), o->cx = *(short *)(b + 14), o->cy = *(short *)(b + 16);
        p = (const WCHAR *)(b + 18);
    }
    p = sz_skip(p); /* menu */
    p = sz_skip(p); /* class */
    while (*p++) {} /* title */
    if (!(o->style & DS_SETFONT)) return 0;
    o->pt = *p++;
    o->weight = FW_NORMAL, o->charset = DEFAULT_CHARSET;
    if (o->extended) {
        o->weight = *p++;
        o->italic = LOBYTE(*p), o->charset = HIBYTE(*p), p++;
    }
    o->face = p;
    while (*p++) {}
    o->items = align4(p);
    return 1;
}

/* The next item: its place, size and id; returns the one after. */
static const BYTE *tpl_item(const Tpl *t, const BYTE *b, RECT *r, int *id) {
    b = align4(b);
    const short *s;
    if (t->extended) s = (const short *)(b + 12), *id = (int)*(DWORD *)(b + 20), b += 24;
    else s = (const short *)(b + 8), *id = (int)(short)*(WORD *)(b + 16), b += 18;
    *r = (RECT){s[0], s[1], s[0] + s[2], s[1] + s[3]};
    const WCHAR *p = sz_skip((const WCHAR *)b); /* class */
    p = sz_skip(p);                             /* title */
    WORD extra = *p++;
    return (const BYTE *)p + extra;
}

typedef struct { const void *tpl; HWND h; int fixed; } Pending;
static Pending g_pending[16];
static int g_npending;
typedef struct { const void *proc; } PendingProc;
static PendingProc g_pending_proc[16];

static void dlg_bind(HWND h) {
    for (int i = g_npending - 1; i >= 0; i--)
        if (g_pending[i].h == h) return;
    for (int i = g_npending - 1; i >= 0; i--)
        if (!g_pending[i].h) {
            g_pending[i].h = h;
            Inner *s = inner_slot(g_inner_dlg, h, 1);
            if (s && !s->proc) s->proc = (void *)g_pending_proc[i].proc;
            return;
        }
}

static Pending *dlg_pending(HWND h) {
    for (int i = g_npending - 1; i >= 0; i--)
        if (g_pending[i].h == h) return &g_pending[i];
    return NULL;
}

/* A dialog's font at 96 dpi (the game's) and its average letter, as Windows measures dialog units. */
static HFONT tpl_font(const Tpl *t, int *bx, int *by) {
    LOGFONTW lf = {0};
    lf.lfHeight = -MulDiv(t->pt, 96, 72), lf.lfWeight = t->weight, lf.lfItalic = t->italic, lf.lfCharSet = t->charset;
    lstrcpynW(lf.lfFaceName, t->face, LF_FACESIZE);
    static struct { LOGFONTW lf; HFONT f; int bx, by; } cache[16];
    for (int i = 0; i < 16 && cache[i].f; i++)
        if (!memcmp(&cache[i].lf, &lf, sizeof lf)) return *bx = cache[i].bx, *by = cache[i].by, cache[i].f;
    HFONT f = CreateFontIndirectW(&lf);
    HDC dc = CreateCompatibleDC(NULL);
    HGDIOBJ old = SelectObject(dc, f);
    TEXTMETRICW tm;
    SIZE sz;
    GetTextMetricsW(dc, &tm);
    GetTextExtentPoint32W(dc, L"ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz", 52, &sz);
    SelectObject(dc, old);
    DeleteDC(dc);
    *bx = (sz.cx / 26 + 1) / 2, *by = tm.tmHeight;
    for (int i = 0; i < 16; i++)
        if (!cache[i].f) {
            cache[i].lf = lf, cache[i].f = f, cache[i].bx = *bx, cache[i].by = *by;
            break;
        }
    return f;
}

/* A trackbar's thumb (and the channel laid out by it) is Windows' length for the screen's scale: k times its
 * length at 100%, fixed, as the control around it is k times its size at 100%. */
static void tb_fit(HWND h) {
    char cls[32];
    if (!GetClassNameA(h, cls, sizeof cls) || lstrcmpiA(cls, TRACKBAR_CLASSA)) return;
    int base = (int)(INT_PTR)GetPropA(h, "wh.tb");
    if (!base) {
        typedef UINT(WINAPI * DpiOf)(HWND);
        static DpiOf dpi_of;
        if (!dpi_of) dpi_of = (DpiOf)(void *)GetProcAddress(GetModuleHandleA("user32.dll"), "GetDpiForWindow");
        UINT dpi = dpi_of ? dpi_of(h) : 96;
        int cur = (int)SendMessageA(h, TBM_GETTHUMBLENGTH, 0, 0);
        base = MulDiv(cur, 96, dpi ? (int)dpi : 96);
        if (base <= 0) return;
        SetPropA(h, "wh.tb", (HANDLE)(INT_PTR)base);
        SetWindowLongA(h, GWL_STYLE, GetWindowLongA(h, GWL_STYLE) | TBS_FIXEDLENGTH);
        slog("trackbar %p: thumb %d at %u dpi, %d at 100%%", (void *)h, cur, dpi, base);
    }
    /* Windows' 23 points at 100% are more than San3's trackbars are high (12 dialog units, 20 points): at
     * most their height less a point above and below. */
    RECT c;
    GetClientRect(h, &c);
    int room = fdiv(c.bottom) - 2;
    SendMessageA(h, TBM_SETTHUMBLENGTH, (WPARAM)((base < room || room <= 0 ? base : room) * g_k), 0);
}

/* An owner-drawn list box or combo box was measured when the dialog was made, with Windows' font for the
 * screen; measured again with its font of this scale, as it would have been at 100%. */
static void remeasure(HWND d, HWND c, HFONT real) {
    char cls[16];
    if (!GetClassNameA(c, cls, sizeof cls)) return;
    DWORD st = (DWORD)GetWindowLongA(c, GWL_STYLE);
    int lb = !lstrcmpiA(cls, "ListBox") && (st & LBS_OWNERDRAWFIXED);
    int cb = !lstrcmpiA(cls, "ComboBox") && (st & CBS_OWNERDRAWFIXED);
    if (!lb && !cb) return;
    HDC dc = GetDC(c);
    HGDIOBJ o = SelectObject(dc, real);
    TEXTMETRICA tm;
    GetTextMetricsA(dc, &tm);
    SelectObject(dc, o);
    ReleaseDC(c, dc);
    for (int sel = 0; sel <= cb; sel++) { /* a combo box: its items, then its own field */
        MEASUREITEMSTRUCT mi = {lb ? ODT_LISTBOX : ODT_COMBOBOX, (UINT)GetDlgCtrlID(c), sel ? (UINT)-1 : 0, 0,
                                (UINT)tm.tmHeight, 0};
        SendMessageA(d, WM_MEASUREITEM, mi.CtlID, (LPARAM)&mi);
        SendMessageA(c, lb ? LB_SETITEMHEIGHT : CB_SETITEMHEIGHT, sel ? (WPARAM)-1 : 0, (LPARAM)mi.itemHeight);
    }
}

static void dlg_fix(HWND d, const void *tpl) {
    Tpl t;
    if (!tpl || !tpl_parse(tpl, &t)) {
        slog("dialog %p: no template font, left as Windows made it", (void *)d);
        return;
    }
    int bx, by;
    HFONT L = tpl_font(&t, &bx, &by);
    int is_real;
    FontPair *fp = font_pair(L, &is_real);
    if (!fp) fp = font_add(L);
    HFONT R = fp ? real_of(fp) : L;
    HFONT own = (HFONT)SendMessageA(d, WM_GETFONT, 0, 0);
    for (int i = 0; i < 64 && own; i++)
        if (!g_alias[i].owner || !IsWindow(g_alias[i].owner)) {
            g_alias[i] = (FontAlias){own, L, d};
            break;
        }
    HWND kids[256];
    int nk = 0;
    for (HWND c = GetWindow(d, GW_CHILD); c && nk < 256; c = GetWindow(c, GW_HWNDNEXT)) kids[nk++] = c;
    int backward = nk > 1 && t.n == nk && GetDlgCtrlID(kids[0]) != GetDlgCtrlID(kids[nk - 1]);
    const BYTE *b = t.items;
    int placed = 0;
    for (int i = 0; i < t.n; i++) {
        RECT r;
        int id;
        b = tpl_item(&t, b, &r, &id);
        if (i == 0 && nk && GetDlgCtrlID(kids[0]) != id && GetDlgCtrlID(kids[nk - 1]) == id) backward = 1;
        else if (i == 0) backward = 0;
        int j = backward ? nk - 1 - i : i;
        if (j < 0 || j >= nk || GetDlgCtrlID(kids[j]) != id) continue;
        ctl_watch(kids[j]);
        Nc n;
        nc_of(kids[j], &n);
        int x = MulDiv(r.left, bx, 4), y = MulDiv(r.top, by, 8);
        int w = MulDiv(r.right, bx, 4) - x, h = MulDiv(r.bottom, by, 8) - y;
        SetWindowPos(kids[j], NULL, pos_up(x, n.l, n.gl), pos_up(y, n.t, n.gt), len_up(w, n.l, n.r, n.gl, n.gr), len_up(h, n.t, n.b, n.gt, n.gb),
                     SWP_NOZORDER | SWP_NOACTIVATE | SWP_NOREDRAW);
        SendMessageA(kids[j], WM_SETFONT, (WPARAM)R, FALSE);
        remeasure(d, kids[j], R);
        tb_fit(kids[j]);
        placed++;
    }
    Nc n;
    nc_of(d, &n);
    int cw = MulDiv(t.cx, bx, 4), ch = MulDiv(t.cy, by, 8);
    int W = cw * g_k + n.l + n.r, H = ch * g_k + n.t + n.b;
    RECT wr;
    GetWindowRect(d, &wr);
    int X, Y;
    if (GetWindowLongA(d, GWL_STYLE) & WS_CHILD) {
        X = pos_up(MulDiv(t.x, bx, 4), n.l, n.gl), Y = pos_up(MulDiv(t.y, by, 8), n.t, n.gt);
    } else if (t.style & (DS_CENTER | DS_CENTERMOUSE)) {
        X = (wr.left + wr.right - W) / 2, Y = (wr.top + wr.bottom - H) / 2;
    } else {
        POINT o = {0, 0};
        HWND owner = GetWindow(d, GW_OWNER);
        if (owner && !(t.style & DS_ABSALIGN)) ClientToScreen(owner, &o);
        X = o.x + MulDiv(t.x, bx, 4) * g_k, Y = o.y + MulDiv(t.y, by, 8) * g_k;
    }
    SetWindowPos(d, NULL, X, Y, W, H, SWP_NOZORDER | SWP_NOACTIVATE);
    typedef BOOL(WINAPI * DlgDpi)(HWND, int, int);
    static DlgDpi off;
    if (!off) off = (DlgDpi)(void *)GetProcAddress(GetModuleHandleA("user32.dll"), "SetDialogDpiChangeBehavior");
    if (off) off(d, 3, 3); /* DDC_DISABLE_ALL: the patch keeps the scale, not Windows */
    slog("dialog %p: %d of %d controls placed, client %dx%d of the game's (base %dx%d)", (void *)d, placed, t.n, cw,
         ch, bx, by);
}

/* The dialog laid out before the game's own WM_INITDIALOG. */
static void dlg_init(HWND h) {
    dlg_bind(h);
    Pending *p = dlg_pending(h);
    if (!p || p->fixed) return;
    p->fixed = 1;
    dlg_fix(h, p->tpl); /* at 1 too: Windows would lay it out at the screen's scale */
}

static void dlg_push(const void *tpl, const void *proc) {
    if (g_npending < 16) g_pending[g_npending] = (Pending){tpl, NULL, 0}, g_pending_proc[g_npending++].proc = proc;
}

static void dlg_pop(void) {
    if (g_npending) g_npending--;
}

static INT_PTR CALLBACK vs_dlgproc(HWND h, UINT m, WPARAM wp, LPARAM lp) {
    Inner *s = inner_slot(g_inner_dlg, h, 0);
    if (!s || !s->proc) {
        dlg_bind(h);
        s = inner_slot(g_inner_dlg, h, 0);
    }
    DLGPROC in = s ? (DLGPROC)s->proc : NULL;
    if (m == WM_INITDIALOG) dlg_init(h);
    if (!in) return FALSE;
    Xl x;
    xl_down(h, m, wp, lp, &x);
    LRESULT r = in(h, x.m, x.wp, x.lp);
    xl_down_done(h, &x, &r);
    if (m == WM_NCDESTROY) {
        inner_forget(g_inner_dlg, h);
        for (int i = 0; i < 64; i++)
            if (g_alias[i].owner == h) g_alias[i] = (FontAlias){0};
    }
    return (INT_PTR)r;
}

static HWND wh_create_dialog(HINSTANCE inst, LPCDLGTEMPLATEA t, HWND parent, DLGPROC proc, LPARAM lp) {
    dlg_push(t, (void *)proc);
    HWND h = CreateDialogIndirectParamA(inst, t, parent, proc ? vs_dlgproc : NULL, lp);
    dlg_pop();
    return h;
}

static INT_PTR wh_dialog_box(HINSTANCE inst, LPCSTR name, HWND parent, DLGPROC proc, LPARAM lp) {
    HRSRC r = FindResourceA(inst, name, (LPCSTR)RT_DIALOG);
    HGLOBAL g = r ? LoadResource(inst, r) : NULL;
    const void *t = g ? LockResource(g) : NULL;
    if (!t) return DialogBoxParamA(inst, name, parent, proc, lp);
    dlg_push(t, (void *)proc);
    INT_PTR v = DialogBoxIndirectParamA(inst, t, parent, proc ? vs_dlgproc : NULL, lp);
    dlg_pop();
    return v;
}

/* ---- the 畫面 menu (in the frame's system menu) ---- */

static void wh_save(int k) {
    char path[MAX_PATH], t[16];
    snprintf(path, sizeof path, "%s\\" TAG ".ini", g_dir);
    snprintf(t, sizeof t, "%d", k);
    WritePrivateProfileStringA("view", "scale", t, path);
}

/* The largest scale whose frame fits the work area of the screen it is on. */
static int wh_fitting(void) {
    RECT wa;
    MONITORINFO mi = {sizeof mi};
    if (g_wframe && GetMonitorInfoA(MonitorFromWindow(g_wframe, MONITOR_DEFAULTTONEAREST), &mi)) wa = mi.rcWork;
    else SystemParametersInfoA(SPI_GETWORKAREA, 0, &wa, 0);
    Nc n;
    nc_style(WH_FRAME_STYLE, WS_EX_WINDOWEDGE, FALSE, &n);
    int edge = 2 * GetSystemMetrics(SM_CXEDGE); /* the picture's sunken edge */
    int k = WH_SCALES;
    while (k > 1 && (WH_BASE_W * k + edge + n.l + n.r > wa.right - wa.left || WH_BASE_H * k + edge + n.t + n.b > wa.bottom - wa.top))
        k--;
    return k;
}

static void wh_menu_state(void);

static void wh_menu(HWND frame) {
    HMENU sys = GetSystemMenu(frame, FALSE);
    HMENU m = g_wmenu = CreatePopupMenu();
    static const wchar_t *const times[WH_SCALES] = {L"1 倍(&1)", L"2 倍(&2)", L"3 倍(&3)", L"4 倍(&4)"}; /* 倍 */
    AppendMenuW(m, MF_STRING | MFT_RADIOCHECK, WH_ID(0), L"自動(&A)"); /* 自動 */
    AppendMenuW(m, MF_SEPARATOR, 0, NULL);
    for (int k = 1; k <= WH_SCALES; k++) AppendMenuW(m, MF_STRING | MFT_RADIOCHECK, WH_ID(k), times[k - 1]);
    wh_menu_state();
    AppendMenuW(sys, MF_SEPARATOR, 0, NULL);
    AppendMenuW(sys, MF_POPUP, (UINT_PTR)m, L"畫面(&V)"); /* 畫面 */
    pace_menu(sys);
}

static void wh_menu_state(void) {
    int most = wh_fitting();
    for (int k = 1; k <= WH_SCALES; k++) {
        EnableMenuItem(g_wmenu, WH_ID(k), MF_BYCOMMAND | (k <= most ? MF_ENABLED : MF_GRAYED));
        CheckMenuItem(g_wmenu, WH_ID(k), MF_BYCOMMAND | (g_k_want && k == g_k ? MF_CHECKED : MF_UNCHECKED));
    }
    CheckMenuItem(g_wmenu, WH_ID(0), MF_BYCOMMAND | (g_k_want ? MF_UNCHECKED : MF_CHECKED));
}

/* Every window of the game's made the new scale's size: the game's sizes (client, place in the parent)
 * stay what they were, so it has nothing to lay out again. */
typedef struct {
    HWND h;
    int top;
    POINT at;
    SIZE client;
    HFONT font;
    int ncol;          /* a list view's columns (their widths, the game's) */
    short colw[32];
    HIMAGELIST pics[3]; /* and its pictures (the game's) */
} Snap;
static Snap g_snap[1024];
static int g_nsnap;

static int skipped_class(HWND h) {
    char c[64];
    if (!GetClassNameA(h, c, sizeof c)) return 1;
    return !lstrcmpA(c, "#32768") || !lstrcmpA(c, "IME") || !lstrcmpA(c, "MSCTFIME UI") || !lstrcmpiA(c, "tooltips_class32");
}

static void snap(HWND h, int top) {
    if (g_nsnap == 1024 || skipped_class(h)) return;
    Snap *s = &g_snap[g_nsnap++];
    RECT c;
    GetClientRect(h, &c);
    POINT o = {0, 0}, po = {0, 0};
    ClientToScreen(h, &o);
    HWND p = GetParent(h);
    if (!top && p) ClientToScreen(p, &po);
    s->h = h, s->top = top, s->at = (POINT){fdiv(o.x - po.x), fdiv(o.y - po.y)};
    s->client = (SIZE){fdiv(c.right), fdiv(c.bottom)};
    HFONT f = (HFONT)SendMessageA(h, WM_GETFONT, 0, 0);
    int is_real;
    s->font = f && font_pair(f, &is_real) && is_real ? font_down(f) : NULL;
    s->ncol = 0;
    if (is_lv(h)) {
        HWND hd = (HWND)SendMessageW(h, LVM_GETHEADER, 0, 0);
        int n = hd ? (int)SendMessageW(hd, HDM_GETITEMCOUNT, 0, 0) : 0;
        for (int i = 0; i < n && i < 32; i++) {
            HDITEMW it = {.mask = HDI_WIDTH};
            SendMessageW(hd, HDM_GETITEMW, (WPARAM)i, (LPARAM)&it);
            s->colw[s->ncol++] = (short)fdiv(it.cxy);
        }
        for (int i = 0; i < 3; i++) s->pics[i] = pics_down((HIMAGELIST)SendMessageW(h, LVM_GETIMAGELIST, (WPARAM)i, 0));
    }
}

static BOOL CALLBACK snap_child(HWND h, LPARAM lp) { (void)lp; snap(h, 0); return TRUE; }

static BOOL CALLBACK snap_top(HWND h, LPARAM lp) {
    (void)lp;
    HWND o = h;
    while (o && o != g_wframe) o = GetWindow(o, GW_OWNER);
    if (!o || skipped_class(h)) return TRUE;
    snap(h, 1);
    EnumChildWindows(h, snap_child, 0);
    return TRUE;
}

static void wh_rescale(int k) {
    g_nsnap = 0;
    EnumThreadWindows(GetCurrentThreadId(), snap_top, 0);
    g_k = k;
    for (int i = 0; i < g_nsnap; i++) {
        Snap *s = &g_snap[i];
        Nc n;
        nc_of(s->h, &n);
        int w = s->client.cx * k + n.l + n.r, h = s->client.cy * k + n.t + n.b;
        UINT fl = SWP_NOZORDER | SWP_NOACTIVATE | SWP_NOOWNERZORDER | SWP_NOREDRAW | SWP_FRAMECHANGED;
        if (s->top) SetWindowPos(s->h, NULL, 0, 0, w, h, fl | SWP_NOMOVE);
        else SetWindowPos(s->h, NULL, s->at.x * k - n.l, s->at.y * k - n.t, w, h, fl);
        tb_fit(s->h);
        if (s->font) {
            int is_real;
            FontPair *p = font_pair(s->font, &is_real);
            if (p) SendMessageA(s->h, WM_SETFONT, (WPARAM)real_of(p), FALSE);
        }
        /* Sent in Windows' points: the game's procedure, if it has one, sees them as its own. */
        HWND hd = s->ncol ? (HWND)SendMessageW(s->h, LVM_GETHEADER, 0, 0) : NULL;
        for (int c = 0; c < s->ncol; c++) {
            HDITEMW it = {.mask = HDI_WIDTH, .cxy = s->colw[c] * k};
            SendMessageW(hd, HDM_SETITEMW, (WPARAM)c, (LPARAM)&it);
        }
        if (is_lv(s->h))
            for (int c = 0; c < 3; c++)
                if (s->pics[c]) SendMessageW(s->h, LVM_SETIMAGELIST, (WPARAM)c, (LPARAM)pics_up(s->pics[c]));
    }
    /* The frame kept inside the work area. */
    RECT r;
    MONITORINFO mi = {sizeof mi};
    if (GetWindowRect(g_wframe, &r) && GetMonitorInfoA(MonitorFromWindow(g_wframe, MONITOR_DEFAULTTONEAREST), &mi)) {
        int x = r.left, y = r.top;
        if (r.right > mi.rcWork.right) x -= r.right - mi.rcWork.right;
        if (r.bottom > mi.rcWork.bottom) y -= r.bottom - mi.rcWork.bottom;
        if (x < mi.rcWork.left) x = mi.rcWork.left;
        if (y < mi.rcWork.top) y = mi.rcWork.top;
        if (x != r.left || y != r.top) SetWindowPos(g_wframe, NULL, x, y, 0, 0, SWP_NOSIZE | SWP_NOZORDER | SWP_NOACTIVATE);
    }
    for (int i = 0; i < g_nsnap; i++)
        if (g_snap[i].top) RedrawWindow(g_snap[i].h, NULL, NULL, RDW_INVALIDATE | RDW_ERASE | RDW_FRAME | RDW_ALLCHILDREN);
    slog("scale %d: %d windows resized", k, g_nsnap);
}

static int wh_command(WPARAM wp) {
    for (int k = 0; k <= WH_SCALES; k++)
        if ((wp & 0xFFF0) == (WPARAM)WH_ID(k)) {
            int fit = wh_fitting(), to = k ? k : fit;
            if (to > fit) return 1;
            g_k_want = k;
            wh_save(k);
            if (to != g_k) wh_rescale(to);
            return 1;
        }
    return 0;
}

static LRESULT CALLBACK vs_proc(HWND h, UINT m, WPARAM wp, LPARAM lp) {
    WNDPROC in = inner_of(h);
    if (h == g_wframe) {
        if (m == WM_SYSCOMMAND && (pace_command(wp) || wh_command(wp))) return 0;
        if (m == WM_INITMENUPOPUP && (HMENU)wp == g_wmenu) wh_menu_state();
        if (m == WM_INITMENUPOPUP) pace_popup((HMENU)wp);
    }
    if (m == WM_INITDIALOG) dlg_init(h);
    LRESULT r;
    if (!in) r = DefWindowProcA(h, m, wp, lp);
    else if (!in_exe((void *)in)) r = g_real_cwp(in, h, m, wp, lp);
    else {
        Xl x;
        xl_down(h, m, wp, lp, &x);
        r = g_real_cwp(in, h, x.m, x.wp, x.lp);
        xl_down_done(h, &x, &r);
    }
    if (m == WM_NCDESTROY) inner_forget(g_inner, h);
    return r;
}

/* ---- the calls the game makes ---- */

static BOOL WINAPI wh_GetClientRect(HWND h, LPRECT r) {
    BOOL ok = GetClientRect(h, r);
    if (ok && g_k > 1) r->right = fdiv(r->right), r->bottom = fdiv(r->bottom);
    return ok;
}

static BOOL WINAPI wh_GetWindowRect(HWND h, LPRECT r) {
    BOOL ok = GetWindowRect(h, r);
    if (ok) {
        Nc n;
        nc_of(h, &n);
        rect_down(r, &n);
    }
    return ok;
}

/* A window of its own (not a child) kept inside the work area of its screen: the game keeps its windows'
 * places (San3 in the registry) in its points, and the screen it sees is smaller at a larger scale, so a
 * place kept at 2 times can be off the screen at 4 times. Such a window goes to the middle of the game's
 * frame (of the screen, for the frame itself). */
static void on_screen(HWND self, int *x, int *y, int w, int h) {
    RECT r = {*x, *y, *x + w, *y + h};
    MONITORINFO mi = {sizeof mi};
    if (!GetMonitorInfoA(MonitorFromRect(&r, MONITOR_DEFAULTTONEAREST), &mi)) return;
    RECT a = mi.rcWork, f;
    if (r.left >= a.left && r.top >= a.top && r.right <= a.right && r.bottom <= a.bottom) return;
    if (!g_wframe || self == g_wframe || !GetWindowRect(g_wframe, &f)) f = a;
    *x = (f.left + f.right - w) / 2, *y = (f.top + f.bottom - h) / 2;
    if (*x + w > a.right) *x = a.right - w;
    if (*y + h > a.bottom) *y = a.bottom - h;
    if (*x < a.left) *x = a.left;
    if (*y < a.top) *y = a.top;
}

static void place_up(HWND h, int *x, int *y, int *cx, int *cy, UINT fl) {
    Nc n;
    nc_of(h, &n);
    if (!(fl & SWP_NOMOVE)) *x = pos_up(*x, n.l, n.gl), *y = pos_up(*y, n.t, n.gt);
    if (!(fl & SWP_NOSIZE)) *cx = len_up(*cx, n.l, n.r, n.gl, n.gr), *cy = len_up(*cy, n.t, n.b, n.gt, n.gb);
    if (!(fl & SWP_NOMOVE) && !(GetWindowLongA(h, GWL_STYLE) & WS_CHILD)) {
        RECT w;
        GetWindowRect(h, &w);
        on_screen(h, x, y, fl & SWP_NOSIZE ? w.right - w.left : *cx, fl & SWP_NOSIZE ? w.bottom - w.top : *cy);
    }
}



static BOOL WINAPI wh_SetWindowPos(HWND h, HWND after, int x, int y, int cx, int cy, UINT fl) {
    place_up(h, &x, &y, &cx, &cy, fl);
    return SetWindowPos(h, after, x, y, cx, cy, fl);
}

static BOOL WINAPI wh_MoveWindow(HWND h, int x, int y, int cx, int cy, BOOL paint) {
    place_up(h, &x, &y, &cx, &cy, 0);
    return MoveWindow(h, x, y, cx, cy, paint);
}

static HDWP WINAPI wh_DeferWindowPos(HDWP d, HWND h, HWND after, int x, int y, int cx, int cy, UINT fl) {
    place_up(h, &x, &y, &cx, &cy, fl);
    return DeferWindowPos(d, h, after, x, y, cx, cy, fl);
}

static BOOL WINAPI wh_ScreenToClient(HWND h, LPPOINT p) {
    if (g_k == 1) return ScreenToClient(h, p);
    POINT q = {p->x * g_k, p->y * g_k};
    BOOL ok = ScreenToClient(h, &q);
    if (ok) p->x = fdiv(q.x), p->y = fdiv(q.y);
    return ok;
}

static BOOL WINAPI wh_ClientToScreen(HWND h, LPPOINT p) {
    if (g_k == 1) return ClientToScreen(h, p);
    POINT q = {p->x * g_k, p->y * g_k};
    BOOL ok = ClientToScreen(h, &q);
    if (ok) p->x = fdiv(q.x), p->y = fdiv(q.y);
    return ok;
}

static int WINAPI wh_MapWindowPoints(HWND from, HWND to, LPPOINT pts, UINT n) {
    if (g_k == 1) return MapWindowPoints(from, to, pts, n);
    for (UINT i = 0; i < n; i++) pts[i].x *= g_k, pts[i].y *= g_k;
    int r = MapWindowPoints(from, to, pts, n);
    for (UINT i = 0; i < n; i++) pts[i].x = fdiv(pts[i].x), pts[i].y = fdiv(pts[i].y);
    return MAKELONG(fdiv((short)LOWORD(r)), fdiv((short)HIWORD(r)));
}

static BOOL WINAPI wh_GetCursorPos(LPPOINT p) {
    BOOL ok = GetCursorPos(p);
    if (ok && g_k > 1) p->x = fdiv(p->x), p->y = fdiv(p->y);
    return ok;
}

static DWORD WINAPI wh_GetMessagePos(void) {
    DWORD v = GetMessagePos();
    return g_k > 1 ? (DWORD)pt_down((LPARAM)v) : v;
}

static HWND WINAPI wh_ChildWindowFromPoint(HWND h, POINT p) {
    p.x *= g_k, p.y *= g_k;
    return ChildWindowFromPoint(h, p);
}

static BOOL WINAPI wh_GetWindowPlacement(HWND h, WINDOWPLACEMENT *w) {
    BOOL ok = GetWindowPlacement(h, w);
    if (ok) {
        Nc n;
        nc_of(h, &n);
        rect_down(&w->rcNormalPosition, &n);
        w->ptMinPosition.x = fdiv(w->ptMinPosition.x), w->ptMinPosition.y = fdiv(w->ptMinPosition.y);
        w->ptMaxPosition.x = fdiv(w->ptMaxPosition.x), w->ptMaxPosition.y = fdiv(w->ptMaxPosition.y);
    }
    return ok;
}

static BOOL WINAPI wh_SetWindowPlacement(HWND h, const WINDOWPLACEMENT *w) {
    WINDOWPLACEMENT c = *w;
    Nc n;
    nc_of(h, &n);
    RECT *r = &c.rcNormalPosition;
    int x = r->left, y = r->top, cx = r->right - r->left, cy = r->bottom - r->top;
    place_up(h, &x, &y, &cx, &cy, 0);
    *r = (RECT){x, y, x + cx, y + cy};
    c.ptMinPosition.x *= g_k, c.ptMinPosition.y *= g_k, c.ptMaxPosition.x *= g_k, c.ptMaxPosition.y *= g_k;
    return SetWindowPlacement(h, &c);
}

static BOOL WINAPI wh_AdjustWindowRectEx(LPRECT r, DWORD st, BOOL menu, DWORD ex) {
    Nc n;
    nc_game(st & ~(WS_VSCROLL | WS_HSCROLL), ex, menu, &n);
    r->left -= n.gl, r->top -= n.gt, r->right += n.gr, r->bottom += n.gb;
    return TRUE;
}

static int old_exe(void) {
    IMAGE_NT_HEADERS *nt = (IMAGE_NT_HEADERS *)((char *)g_exe + ((IMAGE_DOS_HEADER *)g_exe)->e_lfanew);
    return nt->OptionalHeader.MajorSubsystemVersion < 6;
}

static int WINAPI wh_GetSystemMetrics(int i) {
    int v = GetSystemMetrics(i);
    switch (i) {
    case SM_CXSCREEN: case SM_CYSCREEN:
        /* At least the 800 x 600 the game asks for at its start (San3 at 0x4469A0): whether its window fits
         * the screen is settled here, in picking the scale (a 4K screen at 4 times is 960 x 540 to it). */
        v = fdiv(v);
        return i == SM_CXSCREEN ? (v < 800 ? 800 : v) : (v < 600 ? 600 : v);
    case SM_CXFULLSCREEN: case SM_CYFULLSCREEN: case SM_CXMAXIMIZED:
    case SM_CYMAXIMIZED: case SM_CXMAXTRACK: case SM_CYMAXTRACK: case SM_XVIRTUALSCREEN: case SM_YVIRTUALSCREEN:
    case SM_CXVIRTUALSCREEN: case SM_CYVIRTUALSCREEN:
        return fdiv(v);
    case SM_CXVSCROLL: case SM_CYHSCROLL: case SM_CYCAPTION: case SM_CXBORDER: case SM_CYBORDER: case SM_CXDLGFRAME:
    case SM_CYDLGFRAME: case SM_CYVTHUMB: case SM_CXHTHUMB: case SM_CYMENU: case SM_CYVSCROLL: case SM_CXHSCROLL:
    case SM_CXMIN: case SM_CYMIN: case SM_CXSIZE: case SM_CYSIZE: case SM_CXMINTRACK:
    case SM_CYMINTRACK: case SM_CXEDGE: case SM_CYEDGE: case SM_CYSMCAPTION: case SM_CXSMSIZE: case SM_CYSMSIZE:
    case SM_CXMENUSIZE: case SM_CYMENUSIZE: case 92 /* SM_CXPADDEDBORDER */:
        return metric96(i);
    case SM_CXFRAME: case SM_CYFRAME:
        /* An exe made for Windows before Vista (San3's is 4.0) is told the sizing frame with the padding
         * Windows has drawn round it since, as the frames it is given are; the game sums them. */
        return metric96(i) + (old_exe() ? metric96(92) : 0);
    }
    return v;
}

static BOOL WINAPI wh_SystemParametersInfoA(UINT a, UINT b, PVOID p, UINT c) {
    BOOL ok = SystemParametersInfoA(a, b, p, c);
    if (ok && g_k > 1 && a == SPI_GETWORKAREA && p) {
        RECT *r = p;
        *r = (RECT){fdiv(r->left), fdiv(r->top), fdiv(r->right), fdiv(r->bottom)};
    }
    return ok;
}

static RECT rect_up(const RECT *r) { return (RECT){r->left * g_k, r->top * g_k, r->right * g_k, r->bottom * g_k}; }

static BOOL WINAPI wh_InvalidateRect(HWND h, const RECT *r, BOOL erase) {
    RECT u;
    if (r && g_k > 1) u = rect_up(r), r = &u;
    return InvalidateRect(h, r, erase);
}

static BOOL WINAPI wh_ValidateRect(HWND h, const RECT *r) {
    RECT u;
    if (r && g_k > 1) u = rect_up(r), r = &u;
    return ValidateRect(h, r);
}

static BOOL WINAPI wh_RedrawWindow(HWND h, const RECT *r, HRGN rgn, UINT fl) {
    if (g_k == 1) return RedrawWindow(h, r, rgn, fl);
    RECT u;
    if (r) u = rect_up(r), r = &u;
    HRGN big = rgn ? rgn_up(rgn) : NULL;
    BOOL ok = RedrawWindow(h, r, big ? big : rgn, fl);
    if (big) DeleteObject(big);
    return ok;
}

static BOOL WINAPI wh_ScrollWindow(HWND h, int dx, int dy, const RECT *r, const RECT *clip) {
    RECT a, b;
    if (g_k > 1) {
        dx *= g_k, dy *= g_k;
        if (r) a = rect_up(r), r = &a;
        if (clip) b = rect_up(clip), clip = &b;
    }
    return ScrollWindow(h, dx, dy, r, clip);
}

static int WINAPI wh_ScrollWindowEx(HWND h, int dx, int dy, const RECT *r, const RECT *clip, HRGN rgn, LPRECT upd, UINT fl) {
    RECT a, b;
    if (g_k == 1) return ScrollWindowEx(h, dx, dy, r, clip, rgn, upd, fl);
    if (r) a = rect_up(r), r = &a;
    if (clip) b = rect_up(clip), clip = &b;
    int v = ScrollWindowEx(h, dx * g_k, dy * g_k, r, clip, rgn, upd, fl);
    if (upd) *upd = (RECT){fdiv(upd->left), fdiv(upd->top), cdiv(upd->right), cdiv(upd->bottom)};
    return v;
}

static HDC WINAPI wh_BeginPaint(HWND h, LPPAINTSTRUCT ps) {
    HDC dc = BeginPaint(h, ps);
    if (dc && g_k > 1) {
        scale_dc(dc);
        RECT *r = &ps->rcPaint;
        *r = (RECT){fdiv(r->left), fdiv(r->top), cdiv(r->right), cdiv(r->bottom)};
    }
    return dc;
}

static HDC WINAPI wh_GetDC(HWND h) {
    HDC dc = GetDC(h);
    scale_dc(dc);
    return dc;
}

static HDC WINAPI wh_GetWindowDC(HWND h) {
    HDC dc = GetWindowDC(h);
    scale_dc(dc);
    return dc;
}

static int WINAPI wh_SelectClipRgn(HDC dc, HRGN rgn) {
    if (!rgn || !scaled_dc(dc)) return SelectClipRgn(dc, rgn);
    HRGN big = rgn_up(rgn);
    int v = SelectClipRgn(dc, big ? big : rgn);
    if (big) DeleteObject(big);
    return v;
}

static int WINAPI wh_ExtSelectClipRgn(HDC dc, HRGN rgn, int mode) {
    if (!rgn || !scaled_dc(dc)) return ExtSelectClipRgn(dc, rgn, mode);
    HRGN big = rgn_up(rgn);
    int v = ExtSelectClipRgn(dc, big ? big : rgn, mode);
    if (big) DeleteObject(big);
    return v;
}

static BOOL WINAPI wh_SetViewportOrgEx(HDC dc, int x, int y, LPPOINT prev) {
    if (!scaled_dc(dc)) return SetViewportOrgEx(dc, x, y, prev);
    BOOL ok = SetViewportOrgEx(dc, x * g_k, y * g_k, prev);
    if (ok && prev) prev->x = fdiv(prev->x), prev->y = fdiv(prev->y);
    return ok;
}

static BOOL WINAPI wh_OffsetViewportOrgEx(HDC dc, int x, int y, LPPOINT prev) {
    if (!scaled_dc(dc)) return OffsetViewportOrgEx(dc, x, y, prev);
    BOOL ok = OffsetViewportOrgEx(dc, x * g_k, y * g_k, prev);
    if (ok && prev) prev->x = fdiv(prev->x), prev->y = fdiv(prev->y);
    return ok;
}

static BOOL WINAPI wh_DPtoLP(HDC dc, LPPOINT pts, int n) {
    if (scaled_dc(dc))
        for (int i = 0; i < n; i++) pts[i].x *= g_k, pts[i].y *= g_k;
    return DPtoLP(dc, pts, n);
}

static BOOL WINAPI wh_LPtoDP(HDC dc, LPPOINT pts, int n) {
    BOOL ok = LPtoDP(dc, pts, n);
    if (ok && scaled_dc(dc))
        for (int i = 0; i < n; i++) pts[i].x = fdiv(pts[i].x), pts[i].y = fdiv(pts[i].y);
    return ok;
}

static int WINAPI wh_GetDeviceCaps(HDC dc, int i) {
    int v = GetDeviceCaps(dc, i);
    if (i == LOGPIXELSX || i == LOGPIXELSY) return 96; /* the game's points are 96 to the inch */
    if (g_k > 1 && (i == HORZRES || i == VERTRES || i == DESKTOPHORZRES || i == DESKTOPVERTRES) &&
        GetDeviceCaps(dc, TECHNOLOGY) == DT_RASDISPLAY)
        return fdiv(v);
    return v;
}

static BOOL WINAPI wh_TrackPopupMenu(HMENU m, UINT fl, int x, int y, int r, HWND h, const RECT *rc) {
    return TrackPopupMenu(m, fl, x * g_k, y * g_k, r, h, rc);
}

static BOOL WINAPI wh_PostMessageA(HWND h, UINT m, WPARAM wp, LPARAM lp) {
    switch (kind_of(m, wp)) {
        case K_PT: case K_MOVE: lp = pt_up(lp); break;
        case K_SPT: if (lp != -1) lp = pt_up(lp); break;
        case K_SIZE: lp = MAKELPARAM(LOWORD(lp) * g_k, HIWORD(lp) * g_k); break;
        case K_SETFONT: wp = (WPARAM)font_up((HFONT)wp); break;
        }
    return PostMessageA(h, m, wp, lp);
}

/* ---- creation ---- */

static void wh_create(DWORD ex, DWORD st, HMENU menu, int *x, int *y, int *cx, int *cy) {
    Nc n;
    nc_style(st, ex, menu && !(st & WS_CHILD), &n);
    if (*x != CW_USEDEFAULT) *x = pos_up(*x, n.l, n.gl), *y = pos_up(*y, n.t, n.gt);
    if (*cx != CW_USEDEFAULT) *cx = len_up(*cx, n.l, n.r, n.gl, n.gr), *cy = len_up(*cy, n.t, n.b, n.gt, n.gb);
    if (!(st & WS_CHILD) && *x != CW_USEDEFAULT && *cx != CW_USEDEFAULT) on_screen(NULL, x, y, *cx, *cy);
}

static void wh_created(HWND h, LPCSTR cls, DWORD st, HWND parent) {
    if (h && (st & WS_CHILD)) ctl_watch(h);
    if (!h || g_wframe || (st & WS_CHILD) || parent || !same_class(cls, "SAN3")) return;
    g_wframe = h;
    wh_menu(h);
    slog("frame: 畫面 in the system menu, scale %d", g_k);
}

/* Before any window: the game is shown the screen's real points (divided here), Windows enlarges nothing. */
static void wh_start(void) {
    char path[MAX_PATH];
    snprintf(path, sizeof path, "%s\\" TAG ".ini", g_dir);
    g_k_want = GetPrivateProfileIntA("view", "scale", 0, path);
    if (g_k_want < 0 || g_k_want > WH_SCALES) g_k_want = 0;
    typedef BOOL(WINAPI * SetCtx)(HANDLE);
    SetCtx f = (SetCtx)(void *)GetProcAddress(GetModuleHandleA("user32.dll"), "SetProcessDpiAwarenessContext");
    BOOL ok = f && f((HANDLE)-4 /* DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2 */);
    typedef BOOL(WINAPI * SetAware)(void);
    SetAware g = (SetAware)(void *)GetProcAddress(GetModuleHandleA("user32.dll"), "SetProcessDPIAware");
    if (!ok && g) ok = g();
    HMODULE u = GetModuleHandleA("user32.dll");
    g_adjust96 = (AdjustForDpi)(void *)GetProcAddress(u, "AdjustWindowRectExForDpi");
    g_metrics96 = (MetricsForDpi)(void *)GetProcAddress(u, "GetSystemMetricsForDpi");
    HMODULE ux = LoadLibraryA("uxtheme.dll");
    if (ux && (g_theme_open = (OpenThemeDpi)(void *)GetProcAddress(ux, "OpenThemeDataForDpi")) &&
        (!(g_theme_draw = (DrawThemeBg)(void *)GetProcAddress(ux, "DrawThemeBackground")) ||
         !(g_theme_close = (CloseTheme)(void *)GetProcAddress(ux, "CloseThemeData"))))
        g_theme_open = NULL;
    if (ux) g_theme_of = (WindowTheme)(void *)GetProcAddress(ux, "GetWindowTheme");
    int fit = wh_fitting();
    g_k = g_k_want && g_k_want < fit ? g_k_want : fit;
    slog("DPI aware: %s; scale %d (picked %d, %d fits)", ok ? "yes" : "no", g_k, g_k_want, fit);
}
