/* San4's DirectDraw, made here (included by san6cht.c for SAN4).
 *
 * San4 is a 256-colour game in a window: it draws into 8-bit surfaces and Blts them to the primary surface at
 * its client's place on the screen. Windows answers that with its 256-colour compatibility layer, which keeps
 * its own copy of the primary and lays it over the window; anything done to San4's DirectDraw from outside
 * fought that layer (pictures at 1x, the layer's tables, surfaces lost for good, crashes).
 *
 * So San4 is given DirectDraw objects of our own and the system's is never asked. Every surface is an 8-bit
 * DIB section (GDI can draw on it); the primary has no pixels of its own: what San4 Blts to it lands on the
 * canvas, an 8-bit picture of the client in the game's own points, and that rectangle is turned into colours
 * through the primary's palette, filtered, enlarged and drawn on the window. A change of the palette (San4
 * fades by changing only the palette) draws the whole canvas again with the new colours.
 *
 * COM tables (vtables) hold every method of the interface in order; a method San4 is not known to call logs
 * its slot once and answers as DirectDraw would for something it cannot do. */
#include <ddraw.h>

static const GUID k_IUnknown = {0x00000000, 0x0000, 0x0000, {0xC0, 0, 0, 0, 0, 0, 0, 0x46}};
static const GUID k_IDirectDraw = {0x6C14DB80, 0xA733, 0x11CE, {0xA5, 0x21, 0x00, 0x20, 0xAF, 0x0B, 0xE5, 0x60}};
static const GUID k_IDirectDrawSurface = {0x6C14DB81, 0xA733, 0x11CE, {0xA5, 0x21, 0x00, 0x20, 0xAF, 0x0B, 0xE5, 0x60}};

#define CANVAS_W 1024
#define CANVAS_H 768
static unsigned char g_canvas[CANVAS_W * CANVAS_H];

typedef struct Pal { void **vt; LONG ref; PALETTEENTRY e[256]; int all; } Pal;
typedef struct Clip { void **vt; LONG ref; HWND hwnd; } Clip;
typedef struct Surf {
    void **vt;
    LONG ref;
    int primary, w, h, pitch;
    unsigned char *bits;
    HBITMAP dib;
    HDC dc;
    Pal *pal;
    Clip *clip;
    int keyed;
    DWORD key;
} Surf;
typedef struct DD { void **vt; LONG ref; } DD;

static Surf *g_prim;

static void dd8_once(const char *what, int slot) {
    static unsigned char told[4][64];
    int k = what[0] == 'd' ? 0 : what[0] == 's' ? 1 : what[0] == 'p' ? 2 : 3;
    if (slot < 64 && !told[k][slot]++) slog("dd8: %s slot %d called, not made", what, slot);
}

/* ---- the picture on the window ---- */

/* A palette's colours as shown. Without DDPCAPS_ALLOW256 Windows keeps its 20 static colours at both ends
 * (0-9, 246-255) whatever the game puts there: San4's own palettes have magenta at 0 and 255, black and
 * white on the screen. */
static void colours(const Pal *p, RGBQUAD q[256]) {
    static const DWORD fixed[20] = {0x000000, 0x800000, 0x008000, 0x808000, 0x000080, 0x800080, 0x008080, 0xC0C0C0,
                                    0xC0DCC0, 0xA6CAF0, 0xFFFBF0, 0xA0A0A4, 0x808080, 0xFF0000, 0x00FF00, 0xFFFF00,
                                    0x0000FF, 0xFF00FF, 0x00FFFF, 0xFFFFFF}; /* 0xRRGGBB */
    for (int i = 0; i < 256; i++) q[i] = (RGBQUAD){p->e[i].peBlue, p->e[i].peGreen, p->e[i].peRed, 0};
    if (p->all) return;
    for (int i = 0; i < 20; i++) {
        DWORD c = fixed[i];
        q[i < 10 ? i : 236 + i] = (RGBQUAD){c & 255, c >> 8 & 255, c >> 16, 0};
    }
}

static void canvas_size(int *w, int *h) {
    RECT c;
    GetClientRect(g_main, &c);
    *w = down(c.right), *h = down(c.bottom);
    if (*w > CANVAS_W) *w = CANVAS_W;
    if (*h > CANVAS_H) *h = CANVAS_H;
}

/* r of the canvas (the game's points of its client) through the primary's palette onto the window. */
static void present(RECT r) {
    if (!g_main || !g_prim || !g_prim->pal) return;
    int cw, ch;
    canvas_size(&cw, &ch);
    if (r.left < 0) r.left = 0;
    if (r.top < 0) r.top = 0;
    if (r.right > cw) r.right = cw;
    if (r.bottom > ch) r.bottom = ch;
    if (r.right <= r.left || r.bottom <= r.top) return;
    RGBQUAD pal[256];
    colours(g_prim->pal, pal);
    int cx = r.right - r.left, cy = r.bottom - r.top, k = g_scale;
    const uint32_t *out = scale_pixels(cx, cy, g_canvas, CANVAS_W, 0, CANVAS_W, CANVAS_H, 8, pal, r.left, r.top, k);
    if (!out) return;
    BITMAPINFO bi = {{sizeof(BITMAPINFOHEADER), cx * k, -cy * k, 1, 32, BI_RGB, 0, 0, 0, 0, 0}, {{0}}};
    HDC dc = GetDC(g_main);
    SetDIBitsToDevice(dc, r.left * k, r.top * k, cx * k, cy * k, 0, 0, 0, cy * k, out, &bi, DIB_RGB_COLORS);
    ReleaseDC(g_main, dc);
}

static void present_all(void) { present((RECT){0, 0, CANVAS_W, CANVAS_H}); }

/* ---- palettes ---- */

static HRESULT WINAPI pal_QueryInterface(Pal *p, REFIID r, void **o) { (void)p, (void)r, *o = NULL; dd8_once("palette", 0); return E_NOINTERFACE; }
static ULONG WINAPI pal_AddRef(Pal *p) { return InterlockedIncrement(&p->ref); }
static ULONG WINAPI pal_Release(Pal *p) {
    LONG n = InterlockedDecrement(&p->ref);
    if (!n) HeapFree(GetProcessHeap(), 0, p);
    return n;
}
static HRESULT WINAPI pal_GetCaps(Pal *p, DWORD *caps) { (void)p, *caps = DDPCAPS_8BIT | DDPCAPS_ALLOW256; return DD_OK; }
static HRESULT WINAPI pal_GetEntries(Pal *p, DWORD fl, DWORD start, DWORD n, PALETTEENTRY *e) {
    (void)fl;
    if (start + n > 256) return DDERR_INVALIDPARAMS;
    memcpy(e, p->e + start, n * sizeof *e);
    return DD_OK;
}
static HRESULT WINAPI pal_Initialize(Pal *p, void *dd, DWORD fl, PALETTEENTRY *e) { (void)p, (void)dd, (void)fl, (void)e; return DDERR_ALREADYINITIALIZED; }
static HRESULT WINAPI pal_SetEntries(Pal *p, DWORD fl, DWORD start, DWORD n, PALETTEENTRY *e) {
    (void)fl;
    if (start + n > 256) return DDERR_INVALIDPARAMS;
    memcpy(p->e + start, e, n * sizeof *e);
    if (g_prim && g_prim->pal == p) present_all();
    return DD_OK;
}
static void *g_pal_fns[] = {pal_QueryInterface, pal_AddRef, pal_Release, pal_GetCaps, pal_GetEntries, pal_Initialize, pal_SetEntries};

/* ---- clippers ---- */

static HRESULT WINAPI clip_QueryInterface(Clip *c, REFIID r, void **o) { (void)c, (void)r, *o = NULL; dd8_once("clipper", 0); return E_NOINTERFACE; }
static ULONG WINAPI clip_AddRef(Clip *c) { return InterlockedIncrement(&c->ref); }
static ULONG WINAPI clip_Release(Clip *c) {
    LONG n = InterlockedDecrement(&c->ref);
    if (!n) HeapFree(GetProcessHeap(), 0, c);
    return n;
}
static HRESULT WINAPI clip_GetClipList(Clip *c, RECT *r, RGNDATA *d, DWORD *n) { (void)c, (void)r, (void)d, (void)n; dd8_once("clipper", 3); return DDERR_NOCLIPLIST; }
static HRESULT WINAPI clip_GetHWnd(Clip *c, HWND *h) { *h = c->hwnd; return DD_OK; }
static HRESULT WINAPI clip_Initialize(Clip *c, void *dd, DWORD fl) { (void)c, (void)dd, (void)fl; return DDERR_ALREADYINITIALIZED; }
static HRESULT WINAPI clip_IsClipListChanged(Clip *c, BOOL *b) { (void)c, *b = FALSE; return DD_OK; }
static HRESULT WINAPI clip_SetClipList(Clip *c, RGNDATA *d, DWORD fl) { (void)c, (void)d, (void)fl; return DD_OK; }
static HRESULT WINAPI clip_SetHWnd(Clip *c, DWORD fl, HWND h) { (void)fl, c->hwnd = h; return DD_OK; }
static void *g_clip_fns[] = {clip_QueryInterface, clip_AddRef, clip_Release, clip_GetClipList, clip_GetHWnd,
                             clip_Initialize, clip_IsClipListChanged, clip_SetClipList, clip_SetHWnd};

/* ---- surfaces ---- */

static void set_pal(Surf *s, Pal *p) {
    if (p) pal_AddRef(p);
    if (s->pal) pal_Release(s->pal);
    s->pal = p;
}

/* The pixels of s's rectangle r: the canvas for the primary, at r less the client's place on the screen. */
static unsigned char *pixels(Surf *s, RECT *r, int *pitch, int *w, int *h) {
    if (!s->primary) return *pitch = s->pitch, *w = s->w, *h = s->h, s->bits;
    POINT o = {0, 0};
    if (g_main) ClientToScreen(g_main, &o);
    OffsetRect(r, -o.x, -o.y);
    canvas_size(w, h);
    *pitch = CANVAS_W;
    return g_canvas;
}

static void fill_desc(Surf *s, DDSURFACEDESC *d) {
    DWORD size = d->dwSize < sizeof *d ? d->dwSize : sizeof *d;
    memset(d, 0, size);
    d->dwSize = size;
    d->dwFlags = DDSD_CAPS | DDSD_WIDTH | DDSD_HEIGHT | DDSD_PITCH | DDSD_PIXELFORMAT;
    d->dwWidth = s->w, d->dwHeight = s->h, d->lPitch = s->pitch;
    d->ddsCaps.dwCaps = s->primary ? DDSCAPS_PRIMARYSURFACE | DDSCAPS_VISIBLE : DDSCAPS_OFFSCREENPLAIN | DDSCAPS_SYSTEMMEMORY;
    d->ddpfPixelFormat.dwSize = sizeof d->ddpfPixelFormat;
    d->ddpfPixelFormat.dwFlags = DDPF_RGB | DDPF_PALETTEINDEXED8;
    d->ddpfPixelFormat.dwRGBBitCount = 8;
}

static HRESULT WINAPI surf_QueryInterface(Surf *s, REFIID r, void **o) {
    if (IsEqualGUID(r, &k_IDirectDrawSurface) || IsEqualGUID(r, &k_IUnknown)) {
        InterlockedIncrement(&s->ref);
        *o = s;
        return DD_OK;
    }
    *o = NULL;
    dd8_once("surface", 0);
    return E_NOINTERFACE;
}
static ULONG WINAPI surf_AddRef(Surf *s) { return InterlockedIncrement(&s->ref); }
static ULONG WINAPI surf_Release(Surf *s) {
    LONG n = InterlockedDecrement(&s->ref);
    if (n) return n;
    set_pal(s, NULL);
    if (s->clip) clip_Release(s->clip);
    if (s->dc) DeleteDC(s->dc);
    if (s->dib) DeleteObject(s->dib);
    if (g_prim == s) g_prim = NULL;
    HeapFree(GetProcessHeap(), 0, s);
    return 0;
}
static HRESULT WINAPI surf_AddAttachedSurface(Surf *s, void *a) { (void)s, (void)a; dd8_once("surface", 3); return DDERR_UNSUPPORTED; }
static HRESULT WINAPI surf_AddOverlayDirtyRect(Surf *s, RECT *r) { (void)s, (void)r; dd8_once("surface", 4); return DDERR_UNSUPPORTED; }

/* src's sr (whole when NULL) onto dst's dr (whole when NULL), stretched when the sizes differ; with a key, the
 * source's pixels of that index are left out. fill >= 0: dr filled with that index instead. */
static HRESULT blit(Surf *dst, RECT *dr, Surf *src, RECT *sr, int keyed, DWORD key, int fill) {
    RECT d = dr ? *dr : (RECT){0, 0, dst->w, dst->h};
    int dp, dw, dh;
    unsigned char *db = pixels(dst, &d, &dp, &dw, &dh);
    RECT shown = d;
    if (fill >= 0) {
        RECT c = d;
        if (c.left < 0) c.left = 0;
        if (c.top < 0) c.top = 0;
        if (c.right > dw) c.right = dw;
        if (c.bottom > dh) c.bottom = dh;
        for (int y = c.top; y < c.bottom; y++) memset(db + (long)y * dp + c.left, fill, c.right > c.left ? c.right - c.left : 0);
    } else {
        if (!src) return DDERR_INVALIDPARAMS;
        RECT s = sr ? *sr : (RECT){0, 0, src->w, src->h};
        int sp, sw, sh;
        const unsigned char *sb = pixels(src, &s, &sp, &sw, &sh);
        int DW = d.right - d.left, DH = d.bottom - d.top, SW = s.right - s.left, SH = s.bottom - s.top;
        if (DW <= 0 || DH <= 0 || SW <= 0 || SH <= 0) return DD_OK;
        for (int y = 0; y < DH; y++) {
            int ty = d.top + y, fy = s.top + (int)((long)y * SH / DH);
            if (ty < 0 || ty >= dh || fy < 0 || fy >= sh) continue;
            unsigned char *o = db + (long)ty * dp;
            const unsigned char *in = sb + (long)fy * sp;
            for (int x = 0; x < DW; x++) {
                int tx = d.left + x, fx = s.left + (DW == SW ? x : (int)((long)x * SW / DW));
                if (tx < 0 || tx >= dw || fx < 0 || fx >= sw) continue;
                unsigned char v = in[fx];
                if (!keyed || v != (unsigned char)key) o[tx] = v;
            }
        }
    }
    if (dst->primary) present(shown);
    return DD_OK;
}

static HRESULT WINAPI surf_Blt(Surf *s, RECT *dr, Surf *src, RECT *sr, DWORD fl, DDBLTFX *fx) {
    if (fl & DDBLT_COLORFILL) return blit(s, dr, NULL, NULL, 0, 0, fx ? (int)(fx->dwFillColor & 255) : 0);
    if (fl & DDBLT_KEYSRCOVERRIDE) return blit(s, dr, src, sr, 1, fx ? fx->ddckSrcColorkey.dwColorSpaceLowValue : 0, -1);
    if ((fl & DDBLT_KEYSRC) && src) return blit(s, dr, src, sr, src->keyed, src->key, -1);
    return blit(s, dr, src, sr, 0, 0, -1);
}
static HRESULT WINAPI surf_BltBatch(Surf *s, void *b, DWORD n, DWORD fl) { (void)s, (void)b, (void)n, (void)fl; dd8_once("surface", 6); return DDERR_UNSUPPORTED; }
static HRESULT WINAPI surf_BltFast(Surf *s, DWORD x, DWORD y, Surf *src, RECT *sr, DWORD fl) {
    if (!src) return DDERR_INVALIDPARAMS;
    RECT r = sr ? *sr : (RECT){0, 0, src->w, src->h};
    RECT d = {(LONG)x, (LONG)y, (LONG)x + r.right - r.left, (LONG)y + r.bottom - r.top};
    return blit(s, &d, src, &r, (fl & DDBLTFAST_SRCCOLORKEY) && src->keyed, src->key, -1);
}
static HRESULT WINAPI surf_DeleteAttachedSurface(Surf *s, DWORD fl, void *a) { (void)s, (void)fl, (void)a; dd8_once("surface", 8); return DDERR_UNSUPPORTED; }
static HRESULT WINAPI surf_EnumAttachedSurfaces(Surf *s, void *c, void *f) { (void)s, (void)c, (void)f; return DD_OK; }
static HRESULT WINAPI surf_EnumOverlayZOrders(Surf *s, DWORD fl, void *c, void *f) { (void)s, (void)fl, (void)c, (void)f; dd8_once("surface", 10); return DDERR_UNSUPPORTED; }
static HRESULT WINAPI surf_Flip(Surf *s, void *t, DWORD fl) { (void)s, (void)t, (void)fl; dd8_once("surface", 11); return DDERR_NOTFLIPPABLE; }
static HRESULT WINAPI surf_GetAttachedSurface(Surf *s, DDSCAPS *c, void **o) { (void)s, (void)c, *o = NULL; dd8_once("surface", 12); return DDERR_NOTFOUND; }
static HRESULT WINAPI surf_GetBltStatus(Surf *s, DWORD fl) { (void)s, (void)fl; return DD_OK; }
static HRESULT WINAPI surf_GetCaps(Surf *s, DDSCAPS *c) {
    c->dwCaps = s->primary ? DDSCAPS_PRIMARYSURFACE | DDSCAPS_VISIBLE : DDSCAPS_OFFSCREENPLAIN | DDSCAPS_SYSTEMMEMORY;
    return DD_OK;
}
static HRESULT WINAPI surf_GetClipper(Surf *s, Clip **o) {
    if (!s->clip) return *o = NULL, DDERR_NOCLIPPERATTACHED;
    clip_AddRef(s->clip);
    *o = s->clip;
    return DD_OK;
}
static HRESULT WINAPI surf_GetColorKey(Surf *s, DWORD fl, DDCOLORKEY *k) {
    if (!(fl & DDCKEY_SRCBLT) || !s->keyed) return DDERR_NOCOLORKEY;
    k->dwColorSpaceLowValue = k->dwColorSpaceHighValue = s->key;
    return DD_OK;
}
/* A DC on the surface's pixels, its colour table the surface's palette (or the primary's). */
static HRESULT WINAPI surf_GetDC(Surf *s, HDC *o) {
    if (s->primary) {
        dd8_once("surface (primary)", 17);
        return DDERR_UNSUPPORTED;
    }
    if (!s->dc) {
        s->dc = CreateCompatibleDC(NULL);
        SelectObject(s->dc, s->dib);
    }
    Pal *p = s->pal ? s->pal : g_prim ? g_prim->pal : NULL;
    if (p) {
        RGBQUAD q[256];
        colours(p, q);
        SetDIBColorTable(s->dc, 0, 256, q);
    }
    *o = s->dc;
    return DD_OK;
}
static HRESULT WINAPI surf_GetFlipStatus(Surf *s, DWORD fl) { (void)s, (void)fl; return DD_OK; }
static HRESULT WINAPI surf_GetOverlayPosition(Surf *s, LONG *x, LONG *y) { (void)s, (void)x, (void)y; return DDERR_NOTAOVERLAYSURFACE; }
static HRESULT WINAPI surf_GetPalette(Surf *s, Pal **o) {
    if (!s->pal) return *o = NULL, DDERR_NOPALETTEATTACHED;
    pal_AddRef(s->pal);
    *o = s->pal;
    return DD_OK;
}
static HRESULT WINAPI surf_GetPixelFormat(Surf *s, DDPIXELFORMAT *f) {
    DDSURFACEDESC d = {sizeof d};
    fill_desc(s, &d);
    *f = d.ddpfPixelFormat;
    return DD_OK;
}
static HRESULT WINAPI surf_GetSurfaceDesc(Surf *s, DDSURFACEDESC *d) { fill_desc(s, d); return DD_OK; }
static HRESULT WINAPI surf_Initialize(Surf *s, void *dd, DDSURFACEDESC *d) { (void)s, (void)dd, (void)d; return DDERR_ALREADYINITIALIZED; }
static HRESULT WINAPI surf_IsLost(Surf *s) { (void)s; return DD_OK; }
static HRESULT WINAPI surf_Lock(Surf *s, RECT *r, DDSURFACEDESC *d, DWORD fl, HANDLE e) {
    (void)fl, (void)e;
    if (s->primary) {
        dd8_once("surface (primary)", 25);
        return DDERR_UNSUPPORTED;
    }
    fill_desc(s, d);
    d->dwFlags |= DDSD_LPSURFACE;
    d->lpSurface = s->bits + (r ? (long)r->top * s->pitch + r->left : 0);
    return DD_OK;
}
static HRESULT WINAPI surf_ReleaseDC(Surf *s, HDC dc) { (void)s, (void)dc; GdiFlush(); return DD_OK; }
static HRESULT WINAPI surf_Restore(Surf *s) { (void)s; return DD_OK; }
static HRESULT WINAPI surf_SetClipper(Surf *s, Clip *c) {
    if (c) clip_AddRef(c);
    if (s->clip) clip_Release(s->clip);
    s->clip = c;
    return DD_OK;
}
static HRESULT WINAPI surf_SetColorKey(Surf *s, DWORD fl, DDCOLORKEY *k) {
    if (!(fl & DDCKEY_SRCBLT)) {
        dd8_once("surface SetColorKey (not a source key)", 29);
        return DD_OK;
    }
    s->keyed = k != NULL;
    s->key = k ? k->dwColorSpaceLowValue : 0;
    return DD_OK;
}
static HRESULT WINAPI surf_SetOverlayPosition(Surf *s, LONG x, LONG y) { (void)s, (void)x, (void)y; return DDERR_NOTAOVERLAYSURFACE; }
static HRESULT WINAPI surf_SetPalette(Surf *s, Pal *p) {
    set_pal(s, p);
    if (s->primary) present_all();
    return DD_OK;
}
static HRESULT WINAPI surf_Unlock(Surf *s, void *p) { (void)s, (void)p; return DD_OK; }
static HRESULT WINAPI surf_UpdateOverlay(Surf *s, RECT *a, void *d, RECT *b, DWORD fl, void *fx) { (void)s, (void)a, (void)d, (void)b, (void)fl, (void)fx; return DDERR_NOTAOVERLAYSURFACE; }
static HRESULT WINAPI surf_UpdateOverlayDisplay(Surf *s, DWORD fl) { (void)s, (void)fl; return DDERR_NOTAOVERLAYSURFACE; }
static HRESULT WINAPI surf_UpdateOverlayZOrder(Surf *s, DWORD fl, void *r) { (void)s, (void)fl, (void)r; return DDERR_NOTAOVERLAYSURFACE; }
static void *g_surf_fns[] = {
    surf_QueryInterface, surf_AddRef, surf_Release, surf_AddAttachedSurface, surf_AddOverlayDirtyRect, surf_Blt,
    surf_BltBatch, surf_BltFast, surf_DeleteAttachedSurface, surf_EnumAttachedSurfaces, surf_EnumOverlayZOrders,
    surf_Flip, surf_GetAttachedSurface, surf_GetBltStatus, surf_GetCaps, surf_GetClipper, surf_GetColorKey,
    surf_GetDC, surf_GetFlipStatus, surf_GetOverlayPosition, surf_GetPalette, surf_GetPixelFormat,
    surf_GetSurfaceDesc, surf_Initialize, surf_IsLost, surf_Lock, surf_ReleaseDC, surf_Restore, surf_SetClipper,
    surf_SetColorKey, surf_SetOverlayPosition, surf_SetPalette, surf_Unlock, surf_UpdateOverlay,
    surf_UpdateOverlayDisplay, surf_UpdateOverlayZOrder};

/* ---- DirectDraw ---- */

static void *alloc_obj(size_t n, void **vt) {
    void **o = HeapAlloc(GetProcessHeap(), HEAP_ZERO_MEMORY, n);
    if (o) o[0] = vt, ((LONG *)o)[1] = 1;
    return o;
}

static HRESULT WINAPI dd_QueryInterface(DD *d, REFIID r, void **o) {
    if (IsEqualGUID(r, &k_IDirectDraw) || IsEqualGUID(r, &k_IUnknown)) {
        InterlockedIncrement(&d->ref);
        *o = d;
        return DD_OK;
    }
    *o = NULL;
    slog("dd8: DirectDraw QueryInterface %08lX-%04X, not made", r->Data1, r->Data2);
    return E_NOINTERFACE;
}
static ULONG WINAPI dd_AddRef(DD *d) { return InterlockedIncrement(&d->ref); }
static ULONG WINAPI dd_Release(DD *d) {
    LONG n = InterlockedDecrement(&d->ref);
    if (!n) HeapFree(GetProcessHeap(), 0, d);
    return n;
}
static HRESULT WINAPI dd_Compact(DD *d) { (void)d; return DD_OK; }
static HRESULT WINAPI dd_CreateClipper(DD *d, DWORD fl, Clip **o, void *outer) {
    (void)d, (void)fl, (void)outer;
    return (*o = alloc_obj(sizeof(Clip), g_clip_fns)) ? DD_OK : DDERR_OUTOFMEMORY;
}
static HRESULT WINAPI dd_CreatePalette(DD *d, DWORD fl, PALETTEENTRY *e, Pal **o, void *outer) {
    (void)d, (void)outer;
    Pal *p = alloc_obj(sizeof(Pal), g_pal_fns);
    if (!p) return *o = NULL, DDERR_OUTOFMEMORY;
    if (e) memcpy(p->e, e, sizeof p->e);
    p->all = !!(fl & DDPCAPS_ALLOW256);
    *o = p;
    return DD_OK;
}
static HRESULT WINAPI dd_CreateSurface(DD *d, DDSURFACEDESC *sd, Surf **o, void *outer) {
    (void)d, (void)outer;
    *o = NULL;
    Surf *s = alloc_obj(sizeof(Surf), g_surf_fns);
    if (!s) return DDERR_OUTOFMEMORY;
    if ((sd->dwFlags & DDSD_CAPS) && (sd->ddsCaps.dwCaps & DDSCAPS_PRIMARYSURFACE)) {
        s->primary = 1;
        s->w = GetSystemMetrics(SM_CXSCREEN), s->h = GetSystemMetrics(SM_CYSCREEN), s->pitch = CANVAS_W;
        if (g_prim) slog("dd8: a second primary surface");
        g_prim = s;
        memset(g_canvas, 0, sizeof g_canvas);
        slog("dd8: primary surface");
    } else {
        if ((sd->dwFlags & DDSD_PIXELFORMAT) && sd->ddpfPixelFormat.dwRGBBitCount != 8)
            slog("dd8: a surface of %lu bits asked, made of 8", sd->ddpfPixelFormat.dwRGBBitCount);
        s->w = sd->dwWidth, s->h = sd->dwHeight, s->pitch = (s->w + 3) & ~3;
        struct { BITMAPINFOHEADER h; RGBQUAD q[256]; } bi = {{sizeof(BITMAPINFOHEADER), s->w, -s->h, 1, 8, BI_RGB, 0, 0, 0, 256, 0}, {{0}}};
        s->dib = CreateDIBSection(NULL, (BITMAPINFO *)&bi, DIB_RGB_COLORS, (void **)&s->bits, NULL, 0);
        if (!s->dib) {
            HeapFree(GetProcessHeap(), 0, s);
            return DDERR_OUTOFMEMORY;
        }
        static int told;
        if (told++ < 16) slog("dd8: surface %dx%d", s->w, s->h);
    }
    *o = s;
    return DD_OK;
}
static HRESULT WINAPI dd_DuplicateSurface(DD *d, void *s, void **o) { (void)d, (void)s, *o = NULL; dd8_once("directdraw", 7); return DDERR_UNSUPPORTED; }
static HRESULT WINAPI dd_EnumDisplayModes(DD *d, DWORD fl, DDSURFACEDESC *sd, void *ctx, LPDDENUMMODESCALLBACK cb) {
    (void)d, (void)fl, (void)sd;
    static const int modes[][2] = {{640, 480}, {800, 600}, {1024, 768}};
    for (int i = 0; i < 3; i++) {
        DDSURFACEDESC m = {sizeof m};
        Surf s = {0};
        s.w = modes[i][0], s.h = modes[i][1], s.pitch = s.w;
        fill_desc(&s, &m);
        m.ddsCaps.dwCaps = 0;
        if (cb(&m, ctx) == DDENUMRET_CANCEL) break;
    }
    return DD_OK;
}
static HRESULT WINAPI dd_EnumSurfaces(DD *d, DWORD fl, DDSURFACEDESC *sd, void *ctx, void *cb) { (void)d, (void)fl, (void)sd, (void)ctx, (void)cb; dd8_once("directdraw", 9); return DDERR_UNSUPPORTED; }
static HRESULT WINAPI dd_FlipToGDISurface(DD *d) { (void)d; return DD_OK; }
static HRESULT WINAPI dd_GetCaps(DD *d, DDCAPS *hal, DDCAPS *hel) {
    (void)d;
    DDCAPS *c[2] = {hal, hel};
    for (int i = 0; i < 2; i++) {
        if (!c[i]) continue;
        DWORD size = c[i]->dwSize ? c[i]->dwSize : sizeof(DDCAPS);
        if (size > sizeof(DDCAPS)) size = sizeof(DDCAPS);
        memset(c[i], 0, size);
        c[i]->dwSize = size;
        c[i]->dwCaps = DDCAPS_BLT | DDCAPS_BLTCOLORFILL | DDCAPS_BLTSTRETCH | DDCAPS_COLORKEY | DDCAPS_PALETTE;
        c[i]->dwCKeyCaps = DDCKEYCAPS_SRCBLT;
        c[i]->dwPalCaps = DDPCAPS_8BIT;
        c[i]->dwVidMemTotal = c[i]->dwVidMemFree = 64 << 20;
        c[i]->ddsCaps.dwCaps = DDSCAPS_OFFSCREENPLAIN | DDSCAPS_PRIMARYSURFACE | DDSCAPS_SYSTEMMEMORY | DDSCAPS_PALETTE;
    }
    return DD_OK;
}
static HRESULT WINAPI dd_GetDisplayMode(DD *d, DDSURFACEDESC *sd) {
    (void)d;
    Surf s = {0};
    s.w = GetSystemMetrics(SM_CXSCREEN), s.h = GetSystemMetrics(SM_CYSCREEN), s.pitch = s.w;
    fill_desc(&s, sd);
    sd->ddsCaps.dwCaps = 0;
    return DD_OK;
}
static HRESULT WINAPI dd_GetFourCCCodes(DD *d, DWORD *n, DWORD *codes) { (void)d, (void)codes, *n = 0; return DD_OK; }
static HRESULT WINAPI dd_GetGDISurface(DD *d, void **o) { (void)d, *o = NULL; dd8_once("directdraw", 14); return DDERR_NOTFOUND; }
static HRESULT WINAPI dd_GetMonitorFrequency(DD *d, DWORD *f) { (void)d, *f = 60; return DD_OK; }
static HRESULT WINAPI dd_GetScanLine(DD *d, DWORD *l) { (void)d, *l = 0; dd8_once("directdraw", 16); return DDERR_UNSUPPORTED; }
static HRESULT WINAPI dd_GetVerticalBlankStatus(DD *d, BOOL *b) { (void)d, *b = TRUE; return DD_OK; }
static HRESULT WINAPI dd_Initialize(DD *d, GUID *g) { (void)d, (void)g; return DDERR_ALREADYINITIALIZED; }
static HRESULT WINAPI dd_RestoreDisplayMode(DD *d) { (void)d; return DD_OK; }
/* Exclusive mode makes DirectDraw's window the active one, and San4 goes on only once it has been told it is
 * (WM_ACTIVATEAPP, 0x43387C); the first time, it is told so here. Later activations come from Windows. */
static HRESULT WINAPI dd_SetCooperativeLevel(DD *d, HWND h, DWORD fl) {
    (void)d;
    static int told;
    if ((fl & DDSCL_EXCLUSIVE) && h && !told++) SendMessageA(h, WM_ACTIVATEAPP, TRUE, 0);
    return DD_OK;
}
static HRESULT WINAPI dd_SetDisplayMode(DD *d, DWORD w, DWORD h, DWORD bpp) { (void)d; slog("dd8: SetDisplayMode %lux%lux%lu, left as it is", w, h, bpp); return DD_OK; }
/* The next 1/60 s, as a screen's vertical blank would come. */
static HRESULT WINAPI dd_WaitForVerticalBlank(DD *d, DWORD fl, HANDLE e) {
    (void)d, (void)fl, (void)e;
    DWORD t = GetTickCount(), next = (t / 17 + 1) * 17;
    while ((LONG)(next - GetTickCount()) > 0) Sleep(1);
    return DD_OK;
}
static void *g_dd_fns[] = {
    dd_QueryInterface, dd_AddRef, dd_Release, dd_Compact, dd_CreateClipper, dd_CreatePalette, dd_CreateSurface,
    dd_DuplicateSurface, dd_EnumDisplayModes, dd_EnumSurfaces, dd_FlipToGDISurface, dd_GetCaps, dd_GetDisplayMode,
    dd_GetFourCCCodes, dd_GetGDISurface, dd_GetMonitorFrequency, dd_GetScanLine, dd_GetVerticalBlankStatus,
    dd_Initialize, dd_RestoreDisplayMode, dd_SetCooperativeLevel, dd_SetDisplayMode, dd_WaitForVerticalBlank};

static HRESULT dd8_create(void **out) {
    DD *d = alloc_obj(sizeof(DD), g_dd_fns);
    *out = d;
    slog("dd8: DirectDraw made here");
    return d ? DD_OK : DDERR_OUTOFMEMORY;
}
