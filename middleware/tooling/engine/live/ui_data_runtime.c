/* Data-driven live runtime on top of ui_data.c (AIUI-UI-BIN v1).
 *
 * See ui_data_runtime.h.  This file is part of the *live sandbox* only: the
 * generated-C sims keep using their generated ui_runtime.c.  It is deliberately
 * free of project symbols so the same binary works for any markup project.
 */
#include "ui_data_runtime.h"

#include "aiui/port.h"
#include "aiui/schema.h"
#include "aiui/types.h"

#include <stdbool.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#ifdef _WIN32
#include <windows.h>
#else
#include <time.h>
#endif

#define LIVE_MAX_SAVED 64

static aiui_ui_db  *g_db;
static aiui_view   *g_view;
static lv_display_t *g_disp;
static char         g_bin_path[1024];

static uint32_t g_reload_count;
static uint32_t g_reload_last_ms;
static int      g_reload_last_ok = 1;

static uint64_t now_us(void)
{
#ifdef _WIN32
    LARGE_INTEGER f, c;
    QueryPerformanceFrequency(&f);
    QueryPerformanceCounter(&c);
    return (uint64_t)((double)c.QuadPart * 1000000.0 / (double)f.QuadPart);
#else
    struct timespec ts;
    clock_gettime(CLOCK_MONOTONIC, &ts);
    return (uint64_t)ts.tv_sec * 1000000u + (uint64_t)ts.tv_nsec / 1000u;
#endif
}

static void live_str_copy(char *dst, const char *src, size_t cap)
{
    size_t i = 0;
    if (!dst || !cap) return;
    if (src) {
        while (i + 1 < cap && src[i]) { dst[i] = src[i]; i++; }
    }
    dst[i] = '\0';
}

/* ------------------------------------------------------------- bin access */

void aiui_ui_set_bin_path(const char *path)
{
    if (!path || !path[0]) {
        const char *env = getenv("AIUI_LIVE_UI_BIN");
        path = (env && env[0]) ? env : "ui.bin";
    }
    live_str_copy(g_bin_path, path, sizeof(g_bin_path));
}

const char *aiui_ui_bin_path(void)
{
    if (!g_bin_path[0]) aiui_ui_set_bin_path(NULL);
    return g_bin_path;
}

/* Read the whole file.  Returns NULL on error; *size receives the length. */
static uint8_t *read_file(const char *path, size_t *size)
{
    FILE *fp;
    long len;
    uint8_t *data;

    *size = 0;
    fp = fopen(path, "rb");
    if (!fp) return NULL;
    if (fseek(fp, 0, SEEK_END) != 0) { fclose(fp); return NULL; }
    len = ftell(fp);
    if (len < 0) { fclose(fp); return NULL; }
    if (fseek(fp, 0, SEEK_SET) != 0) { fclose(fp); return NULL; }
    data = (uint8_t *)malloc((size_t)len ? (size_t)len : 1u);
    if (!data) { fclose(fp); return NULL; }
    if (len > 0 && fread(data, 1, (size_t)len, fp) != (size_t)len) {
        free(data);
        fclose(fp);
        return NULL;
    }
    fclose(fp);
    *size = (size_t)len;
    return data;
}

static void json_escape(char *dst, size_t cap, const char *src)
{
    size_t n = 0;
    if (!cap) return;
    if (!src) src = "";
    for (; *src && n + 1 < cap; src++) {
        unsigned char c = (unsigned char)*src;
        if (c == '"' || c == '\\') {
            if (n + 2 >= cap) break;
            dst[n++] = '\\';
            dst[n++] = (char)c;
        } else if (c < 0x20) {
            if (n + 6 >= cap) break;
            n += (size_t)snprintf(dst + n, cap - n, "\\u%04x", c);
        } else {
            dst[n++] = (char)c;
        }
    }
    dst[n] = '\0';
}

/* --------------------------------------------------------- subject state */

typedef struct {
    aiui_state state;
    char       sval[AIUI_STR_LEN > 128 ? AIUI_STR_LEN : 128];
} saved_state;

static int capture_subjects(saved_state *out, int cap)
{
    const aiui_schema_t *schema = aiui_schema();
    int n = 0;
    if (!schema) return 0;
    for (uint16_t i = 0; i < schema->n_subjects && n < cap; i++) {
        aiui_state st;
        if (!aiui_latest((aiui_id)i, &st)) continue;
        out[n].state = st;
        if (st.type == AIUI_VAL_STR) {
            /* copy: the cached pointer may belong to a caller buffer */
            live_str_copy(out[n].sval, st.v.s ? st.v.s : "", sizeof(out[n].sval));
            out[n].state.v.s = out[n].sval;
        }
        n++;
    }
    return n;
}

static void restore_subjects(const saved_state *saved, int n)
{
    for (int i = 0; i < n; i++) {
        const aiui_state *st = &saved[i].state;
        switch (st->type) {
        case AIUI_VAL_INT: aiui_pub_i(st->id, st->v.i); break;
        case AIUI_VAL_BOOL: aiui_pub_b(st->id, st->v.b); break;
        case AIUI_VAL_STR: aiui_pub_s(st->id, st->v.s ? st->v.s : ""); break;
        default: break;
        }
    }
    aiui_view_pump(g_view);
}

/* ------------------------------------------------------------- the view */

static aiui_view *create_view(lv_display_t *disp, aiui_ui_diag *diag)
{
    aiui_view *v;
    const aiui_ui_db *db = g_db;
    if (!db) return NULL;
    v = aiui_ui_view_create(db, disp, NULL, diag);
    return v;
}

aiui_view *aiui_ui_create(lv_display_t *disp)
{
    aiui_ui_diag diag;
    size_t size = 0;
    uint8_t *blob;

    if (g_view) aiui_ui_destroy();
    if (!g_bin_path[0]) aiui_ui_set_bin_path(NULL);
    blob = read_file(g_bin_path, &size);
    if (!blob) {
        fprintf(stderr, "[live] cannot read ui.bin: %s\n", g_bin_path);
        return NULL;
    }
    g_db = aiui_ui_load(blob, size, &diag);
    free(blob);
    if (!g_db) {
        fprintf(stderr, "[live] ui.bin rejected (%s): %s @%u\n",
                aiui_ui_status_name((aiui_ui_status)diag.code), diag.message,
                (unsigned)diag.offset);
        return NULL;
    }
    g_disp = disp;
    g_view = create_view(disp, &diag);
    if (!g_view) {
        fprintf(stderr, "[live] view create failed (%s): %s\n",
                aiui_ui_status_name((aiui_ui_status)diag.code), diag.message);
        aiui_ui_free(g_db);
        g_db = NULL;
        return NULL;
    }
    return g_view;
}

void aiui_ui_destroy(void)
{
    if (g_view) {
        lv_obj_t *root = aiui_view_root(g_view);
        /* Delete widgets *before* freeing the view's subjects: LVGL observer
         * teardown touches the subjects (see aiui_view_destroy's own note). */
        if (root && g_disp != NULL && lv_obj_is_valid(root)) lv_obj_delete(root);
        aiui_view_destroy(g_view);
        g_view = NULL;
    }
    if (g_db) {
        aiui_ui_free(g_db);
        g_db = NULL;
    }
    g_disp = NULL;
}

void aiui_ui_pump(void) { aiui_view_pump(g_view); }

const char *aiui_ui_text(const char *widget) { return aiui_view_text(g_view, widget); }
int32_t aiui_ui_value(const char *widget) { return aiui_view_value(g_view, widget); }
void aiui_ui_tap(const char *widget) { aiui_view_tap(g_view, widget); }
void aiui_ui_set_value(const char *widget, int32_t value) { aiui_view_set_value(g_view, widget, value); }
int aiui_ui_screen(void) { return aiui_view_screen_index(g_view); }

int aiui_ui_screen_by_name(const char *name)
{
    if (!g_db || !name) return -1;
    int32_t idx = aiui_ui_screen_index(g_db, name);
    return idx;
}

int aiui_ui_set_screen(int index)
{
    if (!g_view) return -1;
    if (index < 0 || (g_db && (uint32_t)index >= aiui_ui_screen_count(g_db))) return -1;
    aiui_view_set_screen(g_view, index);
    return 0;
}

int aiui_ui_hit_test(int x, int y, char *name, size_t cap)
{
    return aiui_view_hit_test(g_view, x, y, name, cap);
}

aiui_view *aiui_ui_view(void) { return g_view; }
const aiui_ui_db *aiui_ui_data(void) { return g_db; }

/* ---------------------------------------------------------------- reload */

void aiui_ui_reload_metrics(uint32_t *count, uint32_t *last_ms, int *ok)
{
    if (count) *count = g_reload_count;
    if (last_ms) *last_ms = g_reload_last_ms;
    if (ok) *ok = g_reload_last_ok;
}

int aiui_ui_reload_from_file(char *info, size_t cap)
{
    uint64_t t0 = now_us();
    size_t size = 0;
    uint8_t *blob;
    aiui_ui_diag diag;
    aiui_view *old_view;
    aiui_view *new_view;
    lv_display_t *disp;
    lv_obj_t *old_root = NULL;
    saved_state saved[LIVE_MAX_SAVED];
    int n_saved = 0;
    char old_screen_name[128];
    int old_screen = -1;
    int new_screen = -1;
    int ok;
    uint32_t ms;

    if (info && cap) info[0] = '\0';
    memset(&diag, 0, sizeof(diag));
    memset(old_screen_name, 0, sizeof(old_screen_name));

    blob = read_file(aiui_ui_bin_path(), &size);
    if (!blob) {
        g_reload_last_ok = 0;
        if (info && cap) {
            snprintf(info, cap, "{\"ok\":false,\"code\":16,\"message\":\"cannot read %s\"}",
                     aiui_ui_bin_path());
        }
        return -1;
    }
    if (!g_view) {
        free(blob);
        g_reload_last_ok = 0;
        if (info && cap) snprintf(info, cap, "{\"ok\":false,\"code\":15,\"message\":\"no active view\"}");
        return -1;
    }

    /* remember what must survive the swap (before the old db goes away) */
    old_screen = aiui_view_screen_index(g_view);
    if (g_db && old_screen >= 0) {
        const char *name = aiui_ui_screen_name(g_db, (uint32_t)old_screen);
        if (name) live_str_copy(old_screen_name, name, sizeof(old_screen_name));
    }
    n_saved = capture_subjects(saved, LIVE_MAX_SAVED);
    old_view = g_view;
    old_root = aiui_view_root(g_view);
    disp = aiui_view_display(g_view);

    /* swap the data first: on a bad bin the old db stays and nothing is rebuilt */
    if (!aiui_ui_reload(&g_db, blob, size, &diag)) {
        free(blob);
        g_reload_last_ok = 0;
        if (info && cap) {
            char msg[AIUI_UI_DIAG_MESSAGE * 2];
            json_escape(msg, sizeof(msg), diag.message);
            snprintf(info, cap,
                     "{\"ok\":false,\"code\":%u,\"message\":\"%s\",\"offset\":%u}",
                     (unsigned)diag.code, msg, (unsigned)diag.offset);
        }
        return -1;
    }
    free(blob);

    /* old db is freed; the view must be recreated from the new db */
    g_view = NULL;
    new_view = create_view(disp, &diag);
    if (!new_view) {
        g_reload_last_ok = 0;
        aiui_view_destroy(old_view);
        if (old_root && lv_obj_is_valid(old_root)) lv_obj_delete(old_root);
        if (info && cap) {
            char msg[AIUI_UI_DIAG_MESSAGE * 2];
            json_escape(msg, sizeof(msg), diag.message);
            snprintf(info, cap, "{\"ok\":false,\"code\":%u,\"message\":\"%s\"}",
                     (unsigned)diag.code, msg);
        }
        return -1;
    }
    g_view = new_view;
    g_disp = disp;

    /* External SDL display: aiui_view_destroy does NOT delete the widgets, and
     * deleting them later would touch subjects the destroy already freed.  So
     * drop the old screen first (its observers still see live subjects), then
     * free the old view. */
    if (old_root && old_root != aiui_view_root(new_view) && lv_obj_is_valid(old_root)) {
        lv_obj_delete(old_root);
    }
    aiui_view_destroy(old_view);

    /* restore the current screen by name (index fallback), then the subjects */
    new_screen = old_screen_name[0] ? aiui_ui_screen_index(g_db, old_screen_name) : -1;
    if (new_screen < 0) new_screen = old_screen;
    if (new_screen < 0 || (uint32_t)new_screen >= aiui_ui_screen_count(g_db)) new_screen = 0;
    aiui_view_set_screen(g_view, new_screen);
    restore_subjects(saved, n_saved);

    ms = (uint32_t)((now_us() - t0) / 1000u);
    g_reload_count++;
    g_reload_last_ms = ms;
    g_reload_last_ok = 1;
    ok = 1;
    if (info && cap) {
        snprintf(info, cap,
                 "{\"ok\":%s,\"ms\":%u,\"count\":%u,\"screen\":%d,\"screens\":%u,"
                 "\"subjects\":%d,\"ui_bin_bytes\":%u}",
                 ok ? "true" : "false", (unsigned)ms, (unsigned)g_reload_count,
                 aiui_view_screen_index(g_view),
                 (unsigned)aiui_ui_screen_count(g_db), n_saved, (unsigned)size);
    }
    return 0;
}
