/*
 * FAG Reader for Sega Dreamcast  --  EXPERIMENTAL
 * Offline, controller-operated story reader for archives exported by FAG.
 *
 * Disc layout (written by FAG's Dreamcast export, all paths under /cd/FAG/):
 *   LIBRARY.TXT   one story per line, TAB separated:
 *                 index  id  title  author  rating  status  words  chapters  cover(0/1)
 *   FOLDERS.TXT   one folder per line: index  parent(-1)  name  story-index,story-index,...
 *   S/nnnnn.TXT   story text: lines "C<title>" (chapter start), "H<text>" (heading), "P<text>" (paragraph)
 *   S/nnnnn.IDX   chapter table: lines "byte-offset<TAB>title"
 *   C/nnnnn.RAW   cover, 96x136 RGB565 little endian
 *   F16.FNT F20.FNT F26.FNT   bitmap fonts (see font loader)
 * Text is UTF-8; characters missing from the font are drawn as a small box.
 *
 * Rendering: software rasteriser into a RAM back buffer (640x480 RGB565), copied to VRAM after
 * vblank.  Only the current chapter is held in memory; everything else is streamed from disc.
 * Saves (progress + bookmarks) go to the first VMU found, file "FAGREAD".
 */
#include <kos.h>
#include <dc/maple/vmu.h>
#include <dc/vmu_pkg.h>
#include <dc/vmufs.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <ctype.h>

#define W 640
#define H 480
#define ROOT "/cd/FAG/"

KOS_INIT_FLAGS(INIT_DEFAULT);

/* ------------------------------------------------------------------ colours (RGB565) */
#define RGB(r, g, b) ((uint16_t)((((r) >> 3) << 11) | (((g) >> 2) << 5) | ((b) >> 3)))
static uint16_t C_BG, C_PANEL, C_CARD, C_TEXT, C_MUTED, C_LINK, C_NAVY, C_NAVYTXT, C_SEL, C_BORDER, C_PAPER, C_INK,
                C_ACCENT, C_ACCENTTXT, C_TOPLINE;

/* Themes: /FAG/THEMES.TXT (written by FAG from the desktop themes), one per line:
 *   id <TAB> name <TAB> 14 colours as RRGGBB (bg panel card text muted link top top_text select border paper ink
 *   accent accent_text) <TAB> has_background
 * plus "default<TAB>id".  T/nn.RAW is a 640x480 RGB565 reader background (opacity, overlay and the reading column
 * already composited).  Two built-in themes are used when the disc has no THEMES.TXT (older exports). */
static uint16_t blend(uint16_t a, uint16_t b, int t);
#define MAXTHEMES 16
typedef struct { char id[40], name[48]; uint16_t c[14]; int has_bg; } theme_t;
static theme_t themes[MAXTHEMES];
static int nthemes = 0, cur_theme = 0;
static uint16_t *bgimg = NULL;           /* reader background of the current theme, or NULL */

static uint16_t hexcol(const char *h) {
    unsigned v = (unsigned)strtoul(h, NULL, 16);
    return RGB((v >> 16) & 255, (v >> 8) & 255, v & 255);
}

static void builtin_themes(void) {
    static const char *b[2][16] = {
        {"sepia", "Sepia (built-in)", "ece6db", "f8f5ee", "fdfbf7", "333333", "7d7466", "3b68af", "3b5480", "f4f1ea",
         "dde7f5", "d6cdbd", "f4ecd8", "433422", "3b68af", "ffffff"},
        {"dark", "Dark (built-in)", "1f2226", "272b30", "2c3036", "e3e0da", "9c978d", "7fa7e6", "3b5480", "f4f1ea",
         "2f4466", "41474f", "1b1d20", "d6d2ca", "7fa7e6", "ffffff"}};
    for (int k = 0; k < 2; k++) {
        theme_t *t = &themes[nthemes++];
        memset(t, 0, sizeof(*t));
        strcpy(t->id, b[k][0]); strcpy(t->name, b[k][1]);
        for (int i = 0; i < 14; i++) t->c[i] = hexcol(b[k][2 + i]);
    }
}

static void set_theme(void) {
    theme_t *t = &themes[cur_theme];
    C_BG = t->c[0]; C_PANEL = t->c[1]; C_CARD = t->c[2]; C_TEXT = t->c[3]; C_MUTED = t->c[4]; C_LINK = t->c[5];
    C_NAVY = t->c[6]; C_NAVYTXT = t->c[7]; C_SEL = t->c[8]; C_BORDER = t->c[9]; C_PAPER = t->c[10]; C_INK = t->c[11];
    C_ACCENT = t->c[12]; C_ACCENTTXT = t->c[13];
    C_TOPLINE = blend(C_NAVY, 0, 70);
    if (bgimg) { free(bgimg); bgimg = NULL; }
    if (t->has_bg) {
        char path[64];
        snprintf(path, sizeof(path), "/cd/FAG/T/%02d.RAW", cur_theme);
        file_t fd = fs_open(path, O_RDONLY);
        if (fd >= 0) {
            bgimg = memalign(32, 640 * 480 * 2);
            if (bgimg && fs_read(fd, bgimg, 640 * 480 * 2) != 640 * 480 * 2) { free(bgimg); bgimg = NULL; }
            fs_close(fd);
        }
    }
}

static int find_theme(const char *id) {
    for (int i = 0; i < nthemes; i++) if (!strcmp(themes[i].id, id)) return i;
    return -1;
}

static uint16_t *back;   /* 640x480 back buffer in main RAM */

static void present(void) {
    vid_waitvbl();
    memcpy(vram_s, back, W * H * 2);
}

static void fill(int x, int y, int w, int h, uint16_t c) {
    if (x < 0) { w += x; x = 0; }
    if (y < 0) { h += y; y = 0; }
    if (x + w > W) w = W - x;
    if (y + h > H) h = H - y;
    for (int j = 0; j < h; j++) {
        uint16_t *p = back + (y + j) * W + x;
        for (int i = 0; i < w; i++) p[i] = c;
    }
}

static void frame(int x, int y, int w, int h, uint16_t c) {
    fill(x, y, w, 1, c); fill(x, y + h - 1, w, 1, c); fill(x, y, 1, h, c); fill(x + w - 1, y, 1, h, c);
}

/* reader page background: the theme image when it has one, else the paper colour */
static void paper(int x, int y, int w, int h) {
    if (!bgimg) { fill(x, y, w, h, C_PAPER); return; }
    for (int j = y; j < y + h && j < H; j++) memcpy(back + j * W + x, bgimg + j * W + x, w * 2);
}

static uint16_t blend(uint16_t a, uint16_t b, int t) { /* t 0..255 : a->b */
    int ar = a >> 11, ag = (a >> 5) & 63, ab = a & 31, br = b >> 11, bg = (b >> 5) & 63, bb = b & 31;
    return (uint16_t)((((ar * (255 - t) + br * t) / 255) << 11) | (((ag * (255 - t) + bg * t) / 255) << 5) |
                      ((ab * (255 - t) + bb * t) / 255));
}

/* ------------------------------------------------------------------ fonts */
/* FNT: "FAGF" u16 size u16 line u16 ascent u32 count, count*{u32 cp,u32 off,u8 w,u8 h,s8 xo,s8 yo,u8 adv,u8 pad[3]},
 *      then 8-bit coverage bitmaps.  Glyph records are sorted by code point. */
typedef struct { uint32_t cp, off; uint8_t w, h; int8_t xo, yo; uint8_t adv, pad[3]; } glyph_t;
typedef struct { int size, line, ascent, count; glyph_t *g; uint8_t *bits; } font_t;
static font_t fonts[3];
static int text_size = 1;                 /* 0 small, 1 medium, 2 large (reader body) */

static int load_font(font_t *f, const char *path) {
    file_t fd = fs_open(path, O_RDONLY);
    if (fd < 0) return -1;
    size_t n = fs_total(fd);
    uint8_t *buf = malloc(n);
    if (!buf) { fs_close(fd); return -1; }
    fs_read(fd, buf, n);
    fs_close(fd);
    if (memcmp(buf, "FAGF", 4)) { free(buf); return -1; }
    f->size = buf[4] | (buf[5] << 8);
    f->line = buf[6] | (buf[7] << 8);
    f->ascent = buf[8] | (buf[9] << 8);
    f->count = buf[10] | (buf[11] << 8) | (buf[12] << 16) | (buf[13] << 24);
    f->g = (glyph_t *)(buf + 16);
    f->bits = buf + 16 + f->count * sizeof(glyph_t);
    return 0;
}

static glyph_t *find_glyph(font_t *f, uint32_t cp) {
    int lo = 0, hi = f->count - 1;
    while (lo <= hi) {
        int mid = (lo + hi) / 2;
        if (f->g[mid].cp == cp) return &f->g[mid];
        if (f->g[mid].cp < cp) lo = mid + 1; else hi = mid - 1;
    }
    return NULL;
}

static uint32_t utf8_next(const char **s) {
    const unsigned char *p = (const unsigned char *)*s;
    uint32_t c = *p++;
    if (c >= 0xf0 && (p[0] & 0xc0) == 0x80) { c = ((c & 7) << 18) | ((p[0] & 63) << 12) | ((p[1] & 63) << 6) | (p[2] & 63); p += 3; }
    else if (c >= 0xe0 && (p[0] & 0xc0) == 0x80) { c = ((c & 15) << 12) | ((p[0] & 63) << 6) | (p[1] & 63); p += 2; }
    else if (c >= 0xc0 && (p[0] & 0xc0) == 0x80) { c = ((c & 31) << 6) | (p[0] & 63); p += 1; }
    *s = (const char *)p;
    return c;
}

static int glyph_adv(font_t *f, uint32_t cp) {
    glyph_t *g = find_glyph(f, cp);
    return g ? g->adv : f->size / 2;
}

static int text_w(font_t *f, const char *s, int maxbytes) {
    int w = 0;
    const char *e = maxbytes < 0 ? s + strlen(s) : s + maxbytes;
    while (s < e && *s) w += glyph_adv(f, utf8_next(&s));
    return w;
}

/* draw UTF-8 text; returns x after the text.  Stops at maxw (adds an ellipsis) when maxw > 0. */
static int draw_text(font_t *f, int x, int y, const char *s, uint16_t col, int maxw) {
    int x0 = x;
    int ell = glyph_adv(f, 0x2026);
    while (*s) {
        const char *before = s;
        uint32_t cp = utf8_next(&s);
        if (cp == '\n') break;
        glyph_t *g = find_glyph(f, cp);
        int adv = g ? g->adv : f->size / 2;
        if (maxw > 0 && x + adv - x0 > maxw - ell && *s && text_w(f, before, -1) > maxw - (x - x0)) {
            g = find_glyph(f, 0x2026);
            adv = ell;
            s = before + strlen(before);   /* stop after the ellipsis */
        }
        if (g) {
            const uint8_t *b = f->bits + g->off;
            int gx = x + g->xo, gy = y + f->ascent + g->yo;
            for (int j = 0; j < g->h; j++) {
                int yy = gy + j;
                if (yy < 0 || yy >= H) continue;
                uint16_t *row = back + yy * W;
                for (int i = 0; i < g->w; i++) {
                    int xx = gx + i, a = b[j * g->w + i];
                    if (a && xx >= 0 && xx < W) row[xx] = a > 250 ? col : blend(row[xx], col, a);
                }
            }
        } else if (cp > ' ') {                 /* unsupported character: small box */
            frame(x + 1, y + f->ascent - f->size * 2 / 3, adv - 2, f->size * 2 / 3, col);
        }
        x += adv;
    }
    return x;
}

/* ------------------------------------------------------------------ library */
typedef struct {
    int index, id, words, chapters, cover;
    char *title, *author, *rating, *status;
} story_t;
typedef struct { int index, parent; char *name; int *members, nmembers; } folder_t;

static story_t *stories; static int nstories;
static folder_t *folders; static int nfolders;
static int *view; static int nview;          /* indices into stories shown in the library */
static int cur_folder = -1;                  /* -1 = all stories */
static int sort_by_author = 0;
static char search[32] = "";

static char *read_all(const char *path, size_t *len) {
    file_t fd = fs_open(path, O_RDONLY);
    if (fd < 0) return NULL;
    size_t n = fs_total(fd);
    char *b = malloc(n + 1);
    if (!b) { fs_close(fd); return NULL; }
    fs_read(fd, b, n);
    fs_close(fd);
    b[n] = 0;
    if (len) *len = n;
    return b;
}

static int split_tabs(char *line, char **out, int max) {
    int n = 0;
    out[n++] = line;
    for (char *p = line; *p && n < max; p++)
        if (*p == '\t') { *p = 0; out[n++] = p + 1; }
    return n;
}

static void load_themes(void) {
    size_t len;
    char *txt = read_all(ROOT "THEMES.TXT", &len);
    char def[40] = "";
    if (txt) {
        char *save = NULL;
        for (char *line = strtok_r(txt, "\n", &save); line; line = strtok_r(NULL, "\n", &save)) {
            char *f[20];
            int n = split_tabs(line, f, 20);
            if (n == 2 && !strcmp(f[0], "default")) { strncpy(def, f[1], sizeof(def) - 1); continue; }
            if (n < 17 || nthemes >= MAXTHEMES) continue;
            theme_t *t = &themes[nthemes++];
            memset(t, 0, sizeof(*t));
            strncpy(t->id, f[0], sizeof(t->id) - 1);
            strncpy(t->name, f[1], sizeof(t->name) - 1);
            for (int k = 0; k < 14; k++) t->c[k] = hexcol(f[2 + k]);
            t->has_bg = atoi(f[16]);
        }
        free(txt);
    }
    if (nthemes == 0) builtin_themes();
    cur_theme = def[0] && find_theme(def) >= 0 ? find_theme(def) : 0;
}

static void load_library(void) {
    char *b = read_all(ROOT "LIBRARY.TXT", NULL);
    if (!b) return;
    int lines = 0;
    for (char *p = b; *p; p++) if (*p == '\n') lines++;
    stories = calloc(lines + 1, sizeof(story_t));
    char *save = NULL;
    for (char *ln = strtok_r(b, "\n", &save); ln; ln = strtok_r(NULL, "\n", &save)) {
        char *f[10];
        if (split_tabs(ln, f, 10) < 9) continue;
        story_t *s = &stories[nstories++];
        s->index = atoi(f[0]); s->id = atoi(f[1]); s->title = f[2]; s->author = f[3]; s->rating = f[4];
        s->status = f[5]; s->words = atoi(f[6]); s->chapters = atoi(f[7]); s->cover = atoi(f[8]);
    }
    char *fb = read_all(ROOT "FOLDERS.TXT", NULL);
    if (fb) {
        lines = 0;
        for (char *p = fb; *p; p++) if (*p == '\n') lines++;
        folders = calloc(lines + 1, sizeof(folder_t));
        for (char *ln = strtok_r(fb, "\n", &save); ln; ln = strtok_r(NULL, "\n", &save)) {
            char *f[4];
            if (split_tabs(ln, f, 4) < 4) continue;
            folder_t *d = &folders[nfolders++];
            d->index = atoi(f[0]); d->parent = atoi(f[1]); d->name = f[2];
            int cnt = *f[3] ? 1 : 0;
            for (char *p = f[3]; *p; p++) if (*p == ',') cnt++;
            d->members = malloc(sizeof(int) * (cnt + 1));
            char *s2 = NULL;
            for (char *t = strtok_r(f[3], ",", &s2); t; t = strtok_r(NULL, ",", &s2)) d->members[d->nmembers++] = atoi(t);
        }
    }
    view = malloc(sizeof(int) * (nstories + 1));
}

static int ci_contains(const char *hay, const char *needle) {
    if (!*needle) return 1;
    size_t n = strlen(needle);
    for (; *hay; hay++) {
        size_t i = 0;
        while (i < n && hay[i] && tolower((unsigned char)hay[i]) == tolower((unsigned char)needle[i])) i++;
        if (i == n) return 1;
    }
    return 0;
}

static int cmp_story(const void *a, const void *b) {
    story_t *x = &stories[*(const int *)a], *y = &stories[*(const int *)b];
    int r = sort_by_author ? strcasecmp(x->author, y->author) : 0;
    return r ? r : strcasecmp(x->title, y->title);
}

static void rebuild_view(void) {
    nview = 0;
    if (cur_folder >= 0) {
        folder_t *d = &folders[cur_folder];
        for (int i = 0; i < d->nmembers; i++) {
            int si = d->members[i];
            if (si >= 0 && si < nstories && (ci_contains(stories[si].title, search) || ci_contains(stories[si].author, search)))
                view[nview++] = si;
        }
    } else {
        for (int i = 0; i < nstories; i++)
            if (ci_contains(stories[i].title, search) || ci_contains(stories[i].author, search)) view[nview++] = i;
    }
    qsort(view, nview, sizeof(int), cmp_story);
}

/* ------------------------------------------------------------------ saves (VMU) */
typedef struct { int32_t id; int16_t chapter, page, bm_chapter, bm_page; } save_t;
#define MAXSAVE 240
static save_t saves[MAXSAVE];
static int nsaves = 0;
static int save_ok = 0;              /* 1 = a VMU was found */
static char save_msg[64] = "";

static save_t *save_for(int id, int create) {
    for (int i = 0; i < nsaves; i++) if (saves[i].id == id) return &saves[i];
    if (!create) return NULL;
    if (nsaves == MAXSAVE) { memmove(saves, saves + 1, sizeof(save_t) * (MAXSAVE - 1)); nsaves--; }
    save_t *s = &saves[nsaves++];
    memset(s, 0, sizeof(*s));
    s->id = id; s->bm_chapter = -1;
    return s;
}

static maple_device_t *vmu(void) { return maple_enum_type(0, MAPLE_FUNC_MEMCARD); }

static void load_saves(void) {
    maple_device_t *d = vmu();
    if (!d) { strcpy(save_msg, "No VMU: progress is not saved"); return; }
    save_ok = 1;
    uint8_t *data = NULL;
    int size = 0;
    if (vmufs_read(d, "FAGREAD", (void **)&data, &size) == 0 && data) {
        vmu_pkg_t pkg;
        if (vmu_pkg_parse(data, size, &pkg) == 0 && pkg.data_len >= 4) {
            int n;
            memcpy(&n, pkg.data, 4);
            if (n >= 0 && n <= MAXSAVE && pkg.data_len >= 4 + n * (int)sizeof(save_t)) {
                memcpy(saves, pkg.data + 4, n * sizeof(save_t));
                nsaves = n;
                /* optional trailer (2.0.2): "FTH1", theme id[40], text size */
                const uint8_t *tr = pkg.data + 4 + n * sizeof(save_t);
                if (pkg.data_len >= 4 + n * (int)sizeof(save_t) + 48 && !memcmp(tr, "FTH1", 4)) {
                    char id[41];
                    memcpy(id, tr + 4, 40); id[40] = 0;
                    int k = find_theme(id), ts;
                    memcpy(&ts, tr + 44, 4);
                    if (k >= 0) { cur_theme = k; set_theme(); }
                    if (ts >= 0 && ts <= 2) text_size = ts;
                }
            }
        }
        free(data);
    }
}

static void write_saves(void) {
    maple_device_t *d = vmu();
    if (!d) { save_ok = 0; return; }
    uint8_t buf[4 + MAXSAVE * sizeof(save_t) + 48];
    memcpy(buf, &nsaves, 4);
    memcpy(buf + 4, saves, nsaves * sizeof(save_t));
    uint8_t *tr = buf + 4 + nsaves * sizeof(save_t);
    memcpy(tr, "FTH1", 4);
    memset(tr + 4, 0, 40);
    strncpy((char *)tr + 4, themes[cur_theme].id, 39);
    memcpy(tr + 44, &text_size, 4);
    vmu_pkg_t pkg;
    memset(&pkg, 0, sizeof(pkg));
    strcpy(pkg.desc_short, "FAG Reader");
    strcpy(pkg.desc_long, "Reading progress and bookmarks");
    strcpy(pkg.app_id, "FAGREAD");
    pkg.data_len = 4 + nsaves * sizeof(save_t) + 48;
    pkg.data = buf;
    uint8_t *out = NULL;
    int outlen = 0;
    if (vmu_pkg_build(&pkg, &out, &outlen) == 0) {
        save_ok = vmufs_write(d, "FAGREAD", out, outlen, VMUFS_OVERWRITE) == 0;
        free(out);
    }
}

/* ------------------------------------------------------------------ input */
enum { B_UP = 1, B_DOWN = 2, B_LEFT = 4, B_RIGHT = 8, B_A = 16, B_B = 32, B_X = 64, B_Y = 128, B_START = 256, B_L = 512, B_R = 1024 };
static uint32_t prev_held = 0, repeat_at = 0;

static uint32_t now_ms(void) { return (uint32_t)timer_ms_gettime64(); }

/* edge-triggered buttons with auto-repeat for the d-pad and triggers */
static uint32_t poll_buttons(void) {
    maple_device_t *c = maple_enum_type(0, MAPLE_FUNC_CONTROLLER);
    uint32_t held = 0;
    if (c) {
        cont_state_t *st = (cont_state_t *)maple_dev_status(c);
        if (st) {
            uint32_t b = st->buttons;
            if (b & CONT_DPAD_UP) held |= B_UP;
            if (b & CONT_DPAD_DOWN) held |= B_DOWN;
            if (b & CONT_DPAD_LEFT) held |= B_LEFT;
            if (b & CONT_DPAD_RIGHT) held |= B_RIGHT;
            if (b & CONT_A) held |= B_A;
            if (b & CONT_B) held |= B_B;
            if (b & CONT_X) held |= B_X;
            if (b & CONT_Y) held |= B_Y;
            if (b & CONT_START) held |= B_START;
            if (st->ltrig > 128) held |= B_L;
            if (st->rtrig > 128) held |= B_R;
            if (st->joyy < -90) held |= B_UP;
            if (st->joyy > 90) held |= B_DOWN;
            if (st->joyx < -90) held |= B_LEFT;
            if (st->joyx > 90) held |= B_RIGHT;
        }
    }
    uint32_t pressed = held & ~prev_held;
    uint32_t t = now_ms();
    /* auto-repeat for the d-pad: the button must stay down for 380 ms AND for 20 polls in a row, so a slow redraw
     * (a cover read from the disc) cannot turn one tap into several steps */
    static int polls = 0;
    if (pressed) { repeat_at = t + 380; polls = 0; }
    else if ((held & (B_UP | B_DOWN | B_LEFT | B_RIGHT)) && held == prev_held) {
        if (++polls >= 20 && t >= repeat_at) {
            pressed = held & (B_UP | B_DOWN | B_LEFT | B_RIGHT);
            repeat_at = t + 90;
            polls = 14;
        }
    } else polls = 0;
    prev_held = held;
    return pressed;
}

static uint32_t wait_input(void) {
    uint32_t b;
    while (!(b = poll_buttons())) thd_sleep(16);
    return b;
}

/* ------------------------------------------------------------------ common chrome */
static font_t *FS(void) { return &fonts[0]; }
static font_t *FM(void) { return &fonts[1]; }
static font_t *FL(void) { return &fonts[2]; }

static void topbar(const char *title, const char *right) {
    fill(0, 0, W, 40, C_NAVY);
    fill(0, 40, W, 2, C_TOPLINE);
    fill(16, 9, 22, 22, C_ACCENT);
    draw_text(FS(), 21, 11, "F", C_ACCENTTXT, 0);
    draw_text(FM(), 46, 9, title, C_NAVYTXT, 400);
    if (right) draw_text(FS(), W - 16 - text_w(FS(), right, -1), 13, right, C_NAVYTXT, 0);
}

/* control hints bar: pairs of "button","label" */
static void hints(const char **pairs, int n) {
    fill(0, H - 34, W, 34, C_PANEL);
    fill(0, H - 34, W, 1, C_BORDER);
    int x = 14;
    for (int i = 0; i < n; i += 2) {
        int bw = text_w(FS(), pairs[i], -1) + 12;
        fill(x, H - 27, bw, 20, C_ACCENT);
        draw_text(FS(), x + 6, H - 26, pairs[i], C_ACCENTTXT, 0);
        x += bw + 5;
        x = draw_text(FS(), x, H - 26, pairs[i + 1], C_MUTED, 0) + 14;
    }
}

static uint16_t rating_col(const char *r) {
    if (r[0] == 'E') return RGB(0x78, 0xac, 0x40);
    if (r[0] == 'T') return RGB(0xe8, 0xa1, 0x21);
    if (r[0] == 'M') return RGB(0xc0, 0x3d, 0x2f);
    return C_MUTED;
}

static void draw_cover(int x, int y, story_t *s) {
    frame(x - 1, y - 1, 98, 138, C_BORDER);
    char path[64];
    if (s->cover) {
        snprintf(path, sizeof(path), ROOT "C/%05d.RAW", s->index);
        static uint16_t px[96 * 136];
        static int cached = -1;                      /* index of the cover in px (disc reads are slow) */
        if (cached != s->index) {
            cached = -1;
            file_t fd = fs_open(path, O_RDONLY);
            if (fd >= 0) {
                if (fs_read(fd, px, sizeof(px)) == (ssize_t)sizeof(px)) cached = s->index;
                fs_close(fd);
            }
        }
        if (cached == s->index) {
            for (int j = 0; j < 136; j++) memcpy(back + (y + j) * W + x, px + j * 96, 96 * 2);
            return;
        }
    }
    fill(x, y, 96, 136, C_PANEL);                    /* neutral fallback: title on parchment */
    frame(x + 8, y + 10, 80, 116, C_BORDER);
    draw_text(FS(), x + 14, y + 56, s->title, C_MUTED, 70);
}

/* ------------------------------------------------------------------ chapter reader */
typedef struct { long off; char title[96]; } chap_t;
static chap_t *chaps; static int nchaps;
static char *chap_text = NULL;                       /* current chapter, owned */
typedef struct { const char *s; int len; int kind; } line_t;   /* kind 0 body, 1 heading, 2 blank */
static line_t *lines; static int nlines, maxlines;

static void add_line(const char *s, int len, int kind) {
    if (nlines == maxlines) { maxlines = maxlines ? maxlines * 2 : 1024; lines = realloc(lines, sizeof(line_t) * maxlines); }
    lines[nlines].s = s; lines[nlines].len = len; lines[nlines].kind = kind; nlines++;
}

static void load_chapters(story_t *s) {
    char path[64];
    snprintf(path, sizeof(path), ROOT "S/%05d.IDX", s->index);
    free(chaps); chaps = NULL; nchaps = 0;
    char *b = read_all(path, NULL);
    if (!b) return;
    int n = 1;
    for (char *p = b; *p; p++) if (*p == '\n') n++;
    chaps = calloc(n, sizeof(chap_t));
    char *save = NULL;
    for (char *ln = strtok_r(b, "\n", &save); ln; ln = strtok_r(NULL, "\n", &save)) {
        char *f[2];
        if (split_tabs(ln, f, 2) < 2) continue;
        chaps[nchaps].off = atol(f[0]);
        strncpy(chaps[nchaps].title, f[1], sizeof(chaps[0].title) - 1);
        nchaps++;
    }
    free(b);
}

/* stream one chapter from disc and word-wrap it for the current text size */
#define MAXCHAP (1536 * 1024)
static int load_chapter(story_t *s, int ci, int width) {
    char path[64];
    snprintf(path, sizeof(path), ROOT "S/%05d.TXT", s->index);
    file_t fd = fs_open(path, O_RDONLY);
    if (fd < 0) return -1;
    long start = chaps[ci].off, end = (ci + 1 < nchaps) ? chaps[ci + 1].off : (long)fs_total(fd);
    long len = end - start;
    int truncated = 0;
    if (len > MAXCHAP) { len = MAXCHAP; truncated = 1; }
    free(chap_text);
    chap_text = malloc(len + 64);
    fs_seek(fd, start, SEEK_SET);
    fs_read(fd, chap_text, len);
    fs_close(fd);
    chap_text[len] = 0;
    if (truncated) strcat(chap_text, "\nP[chapter shortened: too long for console memory]\n");
    nlines = 0;
    font_t *body = &fonts[text_size], *head = &fonts[text_size < 2 ? text_size + 1 : 2];
    char *p = chap_text;
    while (*p) {
        char *eol = strchr(p, '\n');
        if (!eol) eol = p + strlen(p);
        char kind = *p;
        const char *t = p + 1;
        font_t *f = (kind == 'C' || kind == 'H') ? head : body;
        int lk = (kind == 'C' || kind == 'H') ? 1 : 0;
        if (kind == 'C' || kind == 'H' || kind == 'P') {
            /* greedy word wrap on UTF-8 text */
            while (t < eol) {
                const char *ls = t, *lastsp = NULL;
                int w = 0;
                const char *q = t;
                while (q < eol) {
                    const char *b4 = q;
                    uint32_t cp = utf8_next(&q);
                    int a = glyph_adv(f, cp);
                    if (w + a > width && b4 > ls) { q = b4; break; }
                    if (cp == ' ') lastsp = b4;
                    w += a;
                }
                const char *cut = q;
                if (q < eol && lastsp && lastsp > ls) cut = lastsp;
                add_line(ls, (int)(cut - ls), lk);
                t = cut;
                while (t < eol && *t == ' ') t++;
            }
            add_line("", 0, 2);
        }
        p = *eol ? eol + 1 : eol;
    }
    while (nlines > 0 && lines[nlines - 1].kind == 2) nlines--;   /* no empty trailing page */
    return truncated;
}

static void library_screen(void);
static void theme_screen(void);

static void reader(story_t *s) {
    load_chapters(s);
    if (nchaps == 0) return;
    save_t *sv = save_for(s->id, 1);
    int ci = sv->chapter < nchaps ? sv->chapter : 0;
    int page = sv->page;
    const int mx = 60, top = 52, bottom = H - 60, width = W - 2 * mx;
    int reload = 1, lines_per_page = 1, npages = 1;
    char note[64] = "";
    for (;;) {
        font_t *body = &fonts[text_size], *head = &fonts[text_size < 2 ? text_size + 1 : 2];
        if (reload) {
            load_chapter(s, ci, width);
            lines_per_page = (bottom - top) / body->line;
            npages = (nlines + lines_per_page - 1) / lines_per_page;
            if (npages < 1) npages = 1;
            if (page >= npages) page = npages - 1;
            if (page < 0) page = 0;
            reload = 0;
        }
        paper(0, 0, W, H);
        topbar(s->title, NULL);
        int y = top;
        int first = page * lines_per_page;
        for (int i = first; i < nlines && i < first + lines_per_page; i++) {
            line_t *l = &lines[i];
            if (l->kind == 2) { y += body->line / 2; continue; }
            char tmp[512];
            int n = l->len < 511 ? l->len : 511;
            memcpy(tmp, l->s, n); tmp[n] = 0;
            font_t *f = l->kind == 1 ? head : body;
            int x = l->kind == 1 ? (W - text_w(f, tmp, -1)) / 2 : mx;
            draw_text(f, x, y, tmp, l->kind == 1 ? C_TEXT : C_INK, 0);
            y += f->line;
            if (y > bottom) break;
        }
        /* progress footer: chapter progress + overall */
        char foot[128];
        snprintf(foot, sizeof(foot), "Chapter %d/%d  \xc2\xb7  page %d/%d", ci + 1, nchaps, page + 1, npages);
        paper(0, H - 58, W, 24);
        draw_text(FS(), mx, H - 56, foot, C_MUTED, 0);
        int pct = (int)(100.0f * (ci + (page + 1.0f) / npages) / nchaps);
        fill(W - mx - 160, H - 48, 160, 5, C_BORDER);
        fill(W - mx - 160, H - 48, 160 * pct / 100, 5, C_LINK);
        if (note[0]) {
            int nw = text_w(FS(), note, -1) + 16;
            fill(W - mx - nw, H - 82, nw, 22, C_ACCENT);
            draw_text(FS(), W - mx - nw + 8, H - 81, note, C_ACCENTTXT, 0);
        }
        static const char *hp[] = {"<>", "Page", "L R", "Chapter", "Y", "Contents", "X", "Mark", "START", "Menu", "B", "Back"};
        hints(hp, 12);
        present();
        note[0] = 0;
        uint32_t b = wait_input();
        if (b & (B_RIGHT | B_A | B_DOWN)) {
            if (page + 1 < npages) page++;
            else if (ci + 1 < nchaps) { ci++; page = 0; reload = 1; }
        } else if (b & (B_LEFT | B_UP)) {
            if (page > 0) page--;
            else if (ci > 0) { ci--; page = 1 << 20; reload = 1; }
        } else if (b & B_R) {
            if (ci + 1 < nchaps) { ci++; page = 0; reload = 1; }
        } else if (b & B_L) {
            if (ci > 0) { ci--; page = 0; reload = 1; }
        } else if (b & B_X) {
            sv->bm_chapter = ci; sv->bm_page = page;
            write_saves();
            strcpy(note, save_ok ? "Bookmark saved" : "Bookmark set (no VMU)");
        } else if (b & B_Y) {
            /* chapter list */
            int sel = ci, topi = 0;
            for (;;) {
                fill(0, 0, W, H, C_BG);
                topbar("Chapters", s->title);
                int rows = 15;
                if (sel < topi) topi = sel;
                if (sel >= topi + rows) topi = sel - rows + 1;
                for (int i = 0; i < rows && topi + i < nchaps; i++) {
                    int yy = 54 + i * 26, k = topi + i;
                    if (k == sel) fill(20, yy - 2, W - 40, 26, C_SEL);
                    char t[128];
                    snprintf(t, sizeof(t), "%d.  %s", k + 1, chaps[k].title);
                    draw_text(FM(), 32, yy, t, k == ci ? C_LINK : C_TEXT, W - 70);
                }
                static const char *hc[] = {"^v", "Select", "L R", "Page", "A", "Open", "B", "Back"};
                hints(hc, 8);
                present();
                uint32_t c = wait_input();
                if (c & B_UP && sel > 0) sel--;
                if (c & B_DOWN && sel + 1 < nchaps) sel++;
                if (c & B_L) sel = sel > rows ? sel - rows : 0;
                if (c & B_R) sel = sel + rows < nchaps ? sel + rows : nchaps - 1;
                if (c & B_A) { ci = sel; page = 0; reload = 1; break; }
                if (c & B_B) break;
            }
        } else if (b & B_START) {
            /* options: text size, theme, go to bookmark */
            int sel = 0;
            for (;;) {
                fill(0, 0, W, H, C_BG);
                topbar("Reading options", NULL);
                const char *sizes[] = {"Small", "Medium", "Large"};
                char o0[48], o1[80], o2[64];
                snprintf(o0, sizeof(o0), "Text size:  %s", sizes[text_size]);
                snprintf(o1, sizeof(o1), "Theme:  %s  (%d/%d)", themes[cur_theme].name, cur_theme + 1, nthemes);
                if (sv->bm_chapter >= 0) snprintf(o2, sizeof(o2), "Go to bookmark (chapter %d, page %d)", sv->bm_chapter + 1, sv->bm_page + 1);
                else strcpy(o2, "Go to bookmark (none set)");
                const char *opts[] = {o0, o1, o2, "Back to the library"};
                for (int i = 0; i < 4; i++) {
                    int yy = 80 + i * 44;
                    fill(60, yy - 6, W - 120, 36, i == sel ? C_SEL : C_CARD);
                    frame(60, yy - 6, W - 120, 36, C_BORDER);
                    draw_text(FM(), 80, yy, opts[i], C_TEXT, 0);
                }
                draw_text(FS(), 80, 280, save_ok ? "Progress, theme and text size are saved to the VMU." : save_msg, C_MUTED, 0);
                static const char *ho[] = {"^v", "Select", "<> A", "Change", "B", "Done"};
                hints(ho, 6);
                present();
                uint32_t c = wait_input();
                if (c & B_UP && sel > 0) sel--;
                if (c & B_DOWN && sel < 3) sel++;
                if (c & (B_A | B_LEFT | B_RIGHT)) {
                    int d = (c & B_LEFT) ? -1 : 1;
                    if (sel == 0) { text_size = (text_size + d + 3) % 3; reload = 1; write_saves(); }
                    if (sel == 1 && (c & B_A)) theme_screen();
                    else if (sel == 1) { cur_theme = (cur_theme + d + nthemes) % nthemes; set_theme(); write_saves(); }
                    if (sel == 2 && sv->bm_chapter >= 0) { ci = sv->bm_chapter; page = sv->bm_page; reload = 1; break; }
                    if (sel == 3) { sv->chapter = ci; sv->page = page; write_saves(); return; }
                }
                if (c & (B_B | B_START)) break;
            }
        } else if (b & B_B) {
            sv->chapter = ci; sv->page = page;
            write_saves();
            return;
        }
    }
}

/* ------------------------------------------------------------------ search keyboard */
static void search_screen(void) {
    static const char *keys = "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789 -'";
    int nk = (int)strlen(keys), sel = 0, cols = 10;
    for (;;) {
        fill(0, 0, W, H, C_BG);
        topbar("Search titles and authors", NULL);
        fill(40, 60, W - 80, 40, C_CARD);
        frame(40, 60, W - 80, 40, C_LINK);
        char shown[48];
        snprintf(shown, sizeof(shown), "%s_", search);
        draw_text(FL(), 56, 64, shown, C_TEXT, 0);
        for (int i = 0; i < nk; i++) {
            int x = 70 + (i % cols) * 50, y = 130 + (i / cols) * 50;
            fill(x, y, 44, 44, i == sel ? C_LINK : C_CARD);
            frame(x, y, 44, 44, C_BORDER);
            char k[8];
            if (keys[i] == ' ') strcpy(k, "SP"); else { k[0] = keys[i]; k[1] = 0; }
            draw_text(FM(), x + 22 - text_w(FM(), k, -1) / 2, y + 10, k, i == sel ? RGB(255, 255, 255) : C_TEXT, 0);
        }
        static const char *hs[] = {"D-pad", "Move", "A", "Type", "X", "Delete", "Y", "Clear", "START", "Search", "B", "Cancel"};
        hints(hs, 12);
        present();
        uint32_t b = wait_input();
        if (b & B_LEFT && sel % cols) sel--;
        if (b & B_RIGHT && sel % cols < cols - 1 && sel + 1 < nk) sel++;
        if (b & B_UP && sel >= cols) sel -= cols;
        if (b & B_DOWN && sel + cols < nk) sel += cols;
        if (b & B_A && strlen(search) < 24) { size_t l = strlen(search); search[l] = (char)tolower((unsigned char)keys[sel]); search[l + 1] = 0; }
        if (b & B_X && search[0]) search[strlen(search) - 1] = 0;
        if (b & B_Y) search[0] = 0;
        if (b & B_START) { rebuild_view(); return; }
        if (b & B_B) { search[0] = 0; rebuild_view(); return; }
    }
}

/* ------------------------------------------------------------------ folder browser */
static void folder_screen(void) {
    int sel = 0, topi = 0;
    /* ordered tree: parent before children, with depth */
    int *order = malloc(sizeof(int) * (nfolders + 1)), *depth = malloc(sizeof(int) * (nfolders + 1)), n = 0;
    int stack[64], dstack[64], sp = 0;
    for (int i = nfolders - 1; i >= 0; i--) if (folders[i].parent < 0) { stack[sp] = i; dstack[sp++] = 0; }
    while (sp > 0 && n < nfolders) {
        int f = stack[--sp], dd = dstack[sp];
        order[n] = f; depth[n++] = dd;
        for (int i = nfolders - 1; i >= 0 && sp < 63; i--)
            if (folders[i].parent == folders[f].index) { stack[sp] = i; dstack[sp++] = dd + 1; }
    }
    for (;;) {
        fill(0, 0, W, H, C_BG);
        topbar("Collections", NULL);
        int rows = 14;
        if (sel < topi) topi = sel;
        if (sel >= topi + rows) topi = sel - rows + 1;
        for (int i = 0; i < rows && topi + i <= n; i++) {
            int k = topi + i, yy = 54 + i * 28;
            if (k == sel) fill(20, yy - 3, W - 40, 28, C_SEL);
            char t[160];
            if (k == 0) snprintf(t, sizeof(t), "All stories  (%d)", nstories);
            else snprintf(t, sizeof(t), "%s  (%d)", folders[order[k - 1]].name, folders[order[k - 1]].nmembers);
            int x = 32 + (k ? depth[k - 1] * 22 : 0);
            if (k && depth[k - 1]) draw_text(FM(), x - 16, yy, "\xe2\x80\xba", C_MUTED, 0);
            draw_text(FM(), x, yy, t, C_TEXT, W - x - 40);
        }
        static const char *hf[] = {"^v", "Select", "L R", "Page", "A", "Open", "B", "Back"};
        hints(hf, 8);
        present();
        uint32_t b = wait_input();
        if (b & B_UP && sel > 0) sel--;
        if (b & B_DOWN && sel < n) sel++;
        if (b & B_L) sel = sel > rows ? sel - rows : 0;
        if (b & B_R) sel = sel + rows <= n ? sel + rows : n;
        if (b & B_A) { cur_folder = sel == 0 ? -1 : order[sel - 1]; rebuild_view(); break; }
        if (b & B_B) break;
    }
    free(order);
    free(depth);
}

/* ------------------------------------------------------------------ library */
/* theme chooser (library: B at the top level; reader: START > Theme) */
static void theme_screen(void) {
    int sel = cur_theme, orig = cur_theme;
    for (;;) {
        fill(0, 0, W, H, C_BG);
        topbar("Theme", "saved to the VMU");
        for (int i = 0; i < nthemes && i < 9; i++) {
            int yy = 56 + i * 42;
            theme_t *t = &themes[i];
            fill(40, yy, W - 80, 36, i == sel ? C_SEL : C_CARD);
            frame(40, yy, W - 80, 36, i == sel ? C_LINK : C_BORDER);
            for (int k = 0; k < 4; k++) {                 /* swatches: background, top bar, paper, accent */
                static const int idx[4] = {0, 6, 10, 12};
                fill(52 + k * 22, yy + 8, 18, 20, t->c[idx[k]]);
                frame(52 + k * 22, yy + 8, 18, 20, C_BORDER);
            }
            draw_text(FM(), 150, yy + 6, t->name, i == cur_theme ? C_LINK : C_TEXT, W - 260);
            if (t->has_bg) draw_text(FS(), W - 150, yy + 10, "background", C_MUTED, 0);
        }
        static const char *ht[] = {"^v", "Preview", "A", "Use", "B", "Cancel"};
        hints(ht, 6);
        present();
        uint32_t c = wait_input();
        if (c & B_UP && sel > 0) sel--;
        if (c & B_DOWN && sel + 1 < nthemes && sel < 8) sel++;
        if (c & (B_UP | B_DOWN)) { cur_theme = sel; set_theme(); }        /* live preview */
        if (c & B_A) { cur_theme = sel; set_theme(); write_saves(); return; }
        if (c & B_B) { cur_theme = orig; set_theme(); return; }
    }
}

static void library_screen(void) {
    int sel = 0, rows = 7;
    rebuild_view();
    for (;;) {
        int pages = (nview + rows - 1) / rows;
        if (pages < 1) pages = 1;
        if (sel >= nview) sel = nview ? nview - 1 : 0;
        int pg = sel / rows;
        fill(0, 0, W, H, C_BG);
        char right[64];
        snprintf(right, sizeof(right), "%d stories  \xc2\xb7  EXPERIMENTAL", nstories);
        topbar("FAG Reader", right);
        char sub[160];
        snprintf(sub, sizeof(sub), "%s  \xc2\xb7  sorted by %s%s%s  \xc2\xb7  page %d/%d",
                 cur_folder >= 0 ? folders[cur_folder].name : "All stories", sort_by_author ? "author" : "title",
                 search[0] ? "  \xc2\xb7  search: " : "", search, pg + 1, pages);
        draw_text(FS(), 16, 50, sub, C_MUTED, W - 32);
        /* list */
        for (int i = 0; i < rows; i++) {
            int k = pg * rows + i;
            if (k >= nview) break;
            story_t *s = &stories[view[k]];
            int y = 74 + i * 50;
            fill(12, y, 380, 46, k == sel ? C_SEL : C_CARD);
            frame(12, y, 380, 46, k == sel ? C_LINK : C_BORDER);
            fill(20, y + 8, 16, 16, rating_col(s->rating));
            char r[2] = {s->rating[0] ? s->rating[0] : '?', 0};
            draw_text(FS(), 24, y + 7, r, RGB(255, 255, 255), 0);
            draw_text(FM(), 44, y + 5, s->title, C_LINK, 340);
            char meta[96];
            snprintf(meta, sizeof(meta), "by %s", s->author);
            draw_text(FS(), 44, y + 26, meta, C_MUTED, 340);
        }
        if (nview == 0) draw_text(FM(), 30, 120, search[0] ? "No stories match the search." : "This collection is empty.", C_MUTED, 0);
        /* details of the selected story */
        fill(404, 74, W - 416, 346, C_PANEL);
        frame(404, 74, W - 416, 346, C_BORDER);
        if (nview) {
            story_t *s = &stories[view[sel]];
            draw_cover(416, 86, s);
            int x = 524;
            draw_text(FS(), x, 90, s->rating, rating_col(s->rating), 0);
            char t[64];
            if (s->words >= 1000000) snprintf(t, sizeof(t), "%d.%dM words", s->words / 1000000, (s->words / 100000) % 10);
            else if (s->words >= 10000) snprintf(t, sizeof(t), "%dk words", s->words / 1000);
            else snprintf(t, sizeof(t), "%d words", s->words);
            draw_text(FS(), x, 112, t, C_TEXT, W - x - 16);
            snprintf(t, sizeof(t), "%d chapters", s->chapters); draw_text(FS(), x, 134, t, C_TEXT, W - x - 16);
            draw_text(FS(), x, 156, s->status, C_MUTED, W - x - 16);
            save_t *sv = save_for(s->id, 0);
            if (sv) {
                snprintf(t, sizeof(t), "Ch. %d, p. %d", sv->chapter + 1, sv->page + 1);
                draw_text(FS(), x, 186, t, C_LINK, 0);
            }
            /* full title, wrapped */
            int yy = 236;
            const char *p = s->title;
            while (*p && yy < 400) {
                int n = 0, w = 0;
                const char *q = p, *lastsp = NULL;
                while (*q) { const char *b4 = q; uint32_t cp = utf8_next(&q); int a = glyph_adv(FM(), cp);
                    if (w + a > W - 440) { q = b4; break; } if (cp == ' ') lastsp = q; w += a; }
                n = (int)((*q && lastsp ? lastsp : q) - p);
                if (n <= 0) n = (int)(q - p);
                char tmp[256]; memcpy(tmp, p, n < 255 ? n : 255); tmp[n < 255 ? n : 255] = 0;
                draw_text(FM(), 416, yy, tmp, C_TEXT, 0);
                p += n; yy += FM()->line;
            }
            char by[96];
            snprintf(by, sizeof(by), "by %s", s->author);
            draw_text(FS(), 416, yy + 4, by, C_MUTED, W - 440);
        }
        static const char *hl[] = {"L R", "Page", "A", "Read", "Y", "Collections", "X", "Sort", "START", "Search", "B", "Theme"};
        static const char *hb[] = {"L R", "Page", "A", "Read", "Y", "Collections", "X", "Sort", "START", "Search", "B", "Back"};
        hints(cur_folder >= 0 || search[0] ? hb : hl, 12);
        present();
        uint32_t b = wait_input();
        if (b & B_UP && sel > 0) sel--;
        if (b & B_DOWN && sel + 1 < nview) sel++;
        if (b & (B_L | B_LEFT)) sel = sel >= rows ? sel - rows : 0;
        if (b & (B_R | B_RIGHT)) sel = sel + rows < nview ? sel + rows : (nview ? nview - 1 : 0);
        if (b & B_A && nview) reader(&stories[view[sel]]);
        if (b & B_X) { sort_by_author = !sort_by_author; rebuild_view(); }
        if (b & B_Y) { folder_screen(); sel = 0; }
        if (b & B_START) { search_screen(); sel = 0; }
        if (b & B_B) {
            if (cur_folder >= 0 || search[0]) { cur_folder = -1; search[0] = 0; rebuild_view(); sel = 0; }
            else theme_screen();
        }
    }
}

int main(int argc, char **argv) {
    (void)argc; (void)argv;
    vid_set_mode(DM_640x480, PM_RGB565);
    back = memalign(32, W * H * 2);
    builtin_themes();                       /* until the disc's THEMES.TXT is read */
    set_theme();
    const char *fn[3] = {ROOT "F16.FNT", ROOT "F20.FNT", ROOT "F26.FNT"};
    for (int i = 0; i < 3; i++) {
        if (load_font(&fonts[i], fn[i]) < 0) {
            /* no fonts = cannot draw text: show a red screen so the failure is visible */
            for (int k = 0; k < W * H; k++) vram_s[k] = RGB(160, 0, 0);
            for (;;) thd_sleep(1000);
        }
    }
    fill(0, 0, W, H, C_BG);
    topbar("FAG Reader", "EXPERIMENTAL");
    draw_text(FM(), 40, 100, "Loading library\xe2\x80\xa6", C_TEXT, 0);
    present();
    nthemes = 0;
    load_themes();
    set_theme();
    load_library();
    load_saves();
    if (nstories == 0) {
        fill(0, 0, W, H, C_BG);
        topbar("FAG Reader", "EXPERIMENTAL");
        draw_text(FM(), 40, 100, "No stories found on this disc (/FAG/LIBRARY.TXT).", C_TEXT, 0);
        present();
        for (;;) thd_sleep(1000);
    }
    library_screen();
    return 0;
}
