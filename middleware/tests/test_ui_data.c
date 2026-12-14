/* Tests for the data-driven UI loader (src/ui_data.c), AIUI-UI-BIN v1.
 *
 * Covers: load/validate (node types, sections, tree, contract names, styles),
 * version/LVGL/CRC gates, LVGL widget construction, layout/style application,
 * the aiui_bind table (subject bindings + events), screen switching, direct
 * per-screen build, hot reload semantics, OOM paths and leak accounting.
 *
 * The port allocator is overridden (the host port symbols are weak) so the
 * test can count live allocations and inject OOM failures.
 */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "aiui/bus.h"
#include "aiui/port.h"
#include "aiui/schema.h"
#include "aiui/ui_data.h"
#include "lvgl.h"

static int g_failures;
static void check_impl(int ok, const char *expr, int line)
{
    if (!ok) {
        printf("  FAIL %s:%d %s\n", __FILE__, line, expr);
        g_failures++;
    }
}
#define CHECK(expr) check_impl((expr), #expr, __LINE__)

/* ------------------------------------------------------------ test schema */
enum {
    S_TARGET_C = 0, S_BRIGHTNESS, S_CHILD_LOCK, S_STATUS, S_MODE, S_SCREEN, S_COUNT
};
enum {
    C_TEMP_UP = 0, C_TEMP_DOWN, C_GO_HOME, C_GO_SETTINGS, C_SET_RAW, C_COUNT
};
enum {
    E_TEMP_SET = 0, E_BRIGHTNESS_SET, E_CHILD_LOCK_CHANGED, E_TEMP_SENSOR,
    E_SCREEN_READY, E_COUNT
};

static const aiui_subject_desc SUBJECTS[S_COUNT] = {
    { "target_c",   AIUI_VAL_INT,  21, 10, 30, "",   0 },
    { "brightness", AIUI_VAL_INT,  70, 0, 100, "",   0 },
    { "child_lock", AIUI_VAL_BOOL, 0,  0, 0,   "",   0 },
    { "status",     AIUI_VAL_STR,  0,  0, 0,   "--", 0 },
    { "mode",       AIUI_VAL_INT,  1,  0, 2,   "",   0 },
    { "SCREEN",     AIUI_VAL_INT,  0,  0, 1,   "",   0 },
};
static const char *const CMDS[C_COUNT] = {
    "TEMP_UP", "TEMP_DOWN", "GO_HOME", "GO_SETTINGS", "SET_RAW"
};
static const char *const EVENTS[E_COUNT] = {
    "TEMP_SET", "BRIGHTNESS_SET", "CHILD_LOCK_CHANGED", "TEMP_SENSOR", "SCREEN_READY"
};
static const aiui_schema_t SCHEMA = {
    .version = 1,
    .n_subjects = S_COUNT, .subjects = SUBJECTS,
    .n_cmds = C_COUNT, .cmd_names = CMDS,
    .n_events = E_COUNT, .event_names = EVENTS,
};
const aiui_schema_t *aiui_schema(void) { return &SCHEMA; }

/* ------------------------------------------------ port override: counting */
static size_t g_live_allocs;
static int g_fail_after = -1; /* >=0: fail the (n+1)-th allocation, -1: never */

void *aiui_port_alloc(size_t n)
{
    void *base;
    if (g_fail_after >= 0) {
        if (g_fail_after == 0) return NULL;
        g_fail_after--;
    }
    base = malloc(n + 16);
    if (!base) return NULL;
    ((size_t *)base)[0] = n;
    g_live_allocs++;
    return (char *)base + 16;
}

void aiui_port_free(void *p)
{
    if (!p) return;
    free((char *)p - 16);
    g_live_allocs--;
}

/* ------------------------------------------------------------ resolvers */
static const uint8_t IMG_DATA[4] = { 0xFF, 0x00, 0x00, 0xFF };
static const lv_image_dsc_t IMG_DSC = {
    .header = { .magic = LV_IMAGE_HEADER_MAGIC, .cf = LV_COLOR_FORMAT_ARGB8888,
                .flags = 0, .w = 1, .h = 1, .stride = 4, .reserved_2 = 0 },
    .data_size = 4,
    .data = IMG_DATA,
    .reserved = NULL,
    .reserved_2 = NULL,
};

static const lv_image_dsc_t *image_resolver(void *ctx, const char *id)
{
    (void)ctx;
    return (id && strcmp(id, "logo") == 0) ? &IMG_DSC : NULL;
}

static const lv_font_t *font_resolver(void *ctx, const char *name)
{
    (void)ctx;
    if (!name) return NULL;
    return &lv_font_montserrat_28;
}

/* ----------------------------------------------------------------- fixture */
#ifndef AIUI_UI_FIXTURE_DIR
#define AIUI_UI_FIXTURE_DIR "tests/fixtures"
#endif
#define FIXTURE_PATH AIUI_UI_FIXTURE_DIR "/ui.bin"
/* Optional: the Python serializer's golden fixture (workstream B).  Loaded as
 * an interop cross-check when present. */
#ifndef AIUI_UI_EXTRA_FIXTURE
#define AIUI_UI_EXTRA_FIXTURE ""
#endif

static uint8_t *read_file(const char *path, size_t *out_n)
{
    FILE *f = fopen(path, "rb");
    uint8_t *buf;
    long n;
    if (!f) return NULL;
    if (fseek(f, 0, SEEK_END) != 0) { fclose(f); return NULL; }
    n = ftell(f);
    if (n <= 0) { fclose(f); return NULL; }
    if (fseek(f, 0, SEEK_SET) != 0) { fclose(f); return NULL; }
    buf = (uint8_t *)malloc((size_t)n);
    if (!buf) { fclose(f); return NULL; }
    if (fread(buf, 1, (size_t)n, f) != (size_t)n) { free(buf); fclose(f); return NULL; }
    fclose(f);
    *out_n = (size_t)n;
    return buf;
}

static uint16_t r16(const uint8_t *p) { return (uint16_t)(p[0] | (p[1] << 8)); }
static uint32_t r32(const uint8_t *p)
{
    return (uint32_t)p[0] | ((uint32_t)p[1] << 8) | ((uint32_t)p[2] << 16) | ((uint32_t)p[3] << 24);
}
static void w16(uint8_t *p, uint16_t v) { p[0] = (uint8_t)(v & 0xFF); p[1] = (uint8_t)(v >> 8); }
static void w32(uint8_t *p, uint32_t v)
{
    p[0] = (uint8_t)(v & 0xFF); p[1] = (uint8_t)((v >> 8) & 0xFF);
    p[2] = (uint8_t)((v >> 16) & 0xFF); p[3] = (uint8_t)((v >> 24) & 0xFF);
}

static uint32_t crc32_ieee(const uint8_t *data, size_t n)
{
    uint32_t crc = 0xFFFFFFFFu;
    size_t i;
    int bit;
    for (i = 0; i < n; i++) {
        uint8_t byte = data[i];
        if (i >= 44 && i < 48) byte = 0;
        crc ^= byte;
        for (bit = 0; bit < 8; bit++) {
            crc = (crc >> 1) ^ (0xEDB88320u & (uint32_t)(-(int32_t)(crc & 1u)));
        }
    }
    return crc ^ 0xFFFFFFFFu;
}

static void fix_crc(uint8_t *blob, size_t n)
{
    w32(blob + 44, 0);
    w32(blob + 44, crc32_ieee(blob, n));
}

static uint8_t *clone_blob(const uint8_t *src, size_t n)
{
    uint8_t *c = (uint8_t *)malloc(n);
    if (c) memcpy(c, src, n);
    return c;
}

static uint32_t sec_off(const uint8_t *blob, uint16_t want)
{
    uint32_t count = r32(blob + 20);
    uint32_t i;
    for (i = 0; i < count; i++) {
        const uint8_t *e = blob + 48 + 16 * i;
        if (r16(e) == want) return r32(e + 4);
    }
    return 0;
}

static uint32_t sec_size(const uint8_t *blob, uint16_t want)
{
    uint32_t count = r32(blob + 20);
    uint32_t i;
    for (i = 0; i < count; i++) {
        const uint8_t *e = blob + 48 + 16 * i;
        if (r16(e) == want) return r32(e + 8);
    }
    return 0;
}

static aiui_ui_status load_status(const uint8_t *blob, size_t n, aiui_ui_diag *out)
{
    aiui_ui_diag diag;
    aiui_ui_db *db = aiui_ui_load(blob, n, &diag);
    if (out) *out = diag;
    if (db) {
        aiui_ui_free(db);
        return AIUI_UI_OK;
    }
    return (aiui_ui_status)diag.code;
}

static aiui_ui_db *load_fixture(aiui_ui_diag *diag)
{
    size_t n = 0;
    uint8_t *blob = read_file(FIXTURE_PATH, &n);
    aiui_ui_db *db;
    if (!blob) {
        printf("  FAIL cannot read fixture %s\n", FIXTURE_PATH);
        g_failures++;
        return NULL;
    }
    db = aiui_ui_load(blob, n, diag);
    free(blob);
    return db;
}

/* --------------------------------------------------------------- bus helpers */
static void drain_bus(void)
{
    aiui_state s;
    aiui_cmd c;
    aiui_event e;
    while (aiui_take_state(&s)) { }
    while (aiui_pop_cmd(&c)) { }
    while (aiui_pop_event(&e)) { }
}

static void drain_events(void)
{
    aiui_event e;
    while (aiui_pop_event(&e)) { }
}

static bool pop_cmd(aiui_cmd *out)
{
    return aiui_pop_cmd(out);
}

static bool pop_event(aiui_event *out)
{
    return aiui_pop_event(out);
}

/* --------------------------------------------------------------- test cases */
static void test_contract(void)
{
    printf("test_contract\n");
    CHECK(aiui_ui_bin_version() == 1);
    CHECK(strcmp(aiui_ui_lvgl_version(), "9.5.0") == 0);
    CHECK(strcmp(aiui_ui_status_name(AIUI_UI_ERR_CHECKSUM), "AIUI_UI_ERR_CHECKSUM") == 0);
    CHECK(strcmp(aiui_ui_status_name(AIUI_UI_ERR_NODE), "AIUI_UI_ERR_NODE") == 0);
}

static void test_load_valid(void)
{
    aiui_ui_diag diag;
    aiui_ui_db *db;
    int n = 0;
    const aiui_bind *binds;
    int found_text_int = 0, found_click = 0, found_longpress = 0, found_map = 0;
    int i;

    printf("test_load_valid\n");
    db = load_fixture(&diag);
    CHECK(db != NULL);
    if (!db) return;

    CHECK(aiui_ui_screen_count(db) == 2);
    CHECK(aiui_ui_node_count(db) == 26);
    CHECK(strcmp(aiui_ui_screen_name(db, 0), "home") == 0);
    CHECK(strcmp(aiui_ui_screen_name(db, 1), "settings") == 0);
    CHECK(aiui_ui_screen_index(db, "home") == 0);
    CHECK(aiui_ui_screen_index(db, "settings") == 1);
    CHECK(aiui_ui_screen_index(db, "nope") == -1);

    CHECK(strcmp(aiui_ui_node_id(db, 0), "home") == 0);
    CHECK(aiui_ui_node_screen(db, 0) == 0);
    CHECK(aiui_ui_node_screen(db, 1) == 0);
    CHECK(aiui_ui_node_screen(db, 22) == 1);
    CHECK(aiui_ui_node_screen(db, 999) == AIUI_UI_NONE);
    CHECK(aiui_ui_node_id(db, 999) == NULL);

    CHECK(aiui_ui_screen_defs(db, &n) != NULL);
    CHECK(n == 2);
    binds = aiui_ui_binds(db, &n);
    CHECK(binds != NULL);
    CHECK(n == 21); /* 14 subject binds + 7 representable EVENTS (long_press excluded) */
    for (i = 0; i < n; i++) {
        const aiui_bind *b = &binds[i];
        if (b->kind == AIUI_BIND_TEXT_INT && b->id == S_TARGET_C &&
            strcmp(b->fmt, "%d\xC2\xB0" "C") == 0) {
            found_text_int = 1;
        }
        if (b->kind == AIUI_BIND_CLICK_CMD && b->id == C_TEMP_UP) found_click = 1;
        if (b->kind == AIUI_BIND_VALUE_CMD && b->id == C_SET_RAW) found_longpress = 1;
        if (b->kind == AIUI_BIND_TEXT_MAP && b->id == S_MODE && b->n_values == 2 &&
            strcmp(b->values[1], "Heat") == 0) {
            found_map = 1;
        }
        CHECK(b->screen != NULL && b->widget != NULL);
    }
    CHECK(found_text_int);
    CHECK(found_click);
    CHECK(found_longpress);
    CHECK(found_map);
    aiui_ui_free(db);
}

static void test_reject_bad(void)
{
    size_t n = 0;
    uint8_t *base = read_file(FIXTURE_PATH, &n);
    uint8_t *m;
    aiui_ui_diag diag;
    uint32_t off;

    printf("test_reject_bad\n");
    CHECK(base != NULL);
    if (!base) return;

    CHECK(load_status(NULL, 0, &diag) == AIUI_UI_ERR_ARGS);
    CHECK(load_status(base, 10, &diag) == AIUI_UI_ERR_TRUNCATED);

    /* bad magic */
    m = clone_blob(base, n);
    m[0] = 'X';
    fix_crc(m, n);
    CHECK(load_status(m, n, &diag) == AIUI_UI_ERR_FORMAT);
    free(m);

    /* bin format version */
    m = clone_blob(base, n);
    m[8] = 2;
    fix_crc(m, n);
    CHECK(load_status(m, n, &diag) == AIUI_UI_ERR_VERSION);
    free(m);

    /* LVGL version */
    m = clone_blob(base, n);
    m[12] = 8;
    fix_crc(m, n);
    CHECK(load_status(m, n, &diag) == AIUI_UI_ERR_LVGL_VERSION);
    free(m);

    /* header size */
    m = clone_blob(base, n);
    w16(m + 10, 44);
    fix_crc(m, n);
    CHECK(load_status(m, n, &diag) == AIUI_UI_ERR_FORMAT);
    free(m);

    /* corrupted payload -> CRC gate */
    m = clone_blob(base, n);
    m[n - 1] ^= 0xFF;
    CHECK(load_status(m, n, &diag) == AIUI_UI_ERR_CHECKSUM);
    CHECK(strcmp(aiui_ui_status_name((aiui_ui_status)diag.code),
                 "AIUI_UI_ERR_CHECKSUM") == 0);
    free(m);

    /* declared file_size larger than available data */
    m = clone_blob(base, n);
    w32(m + 16, (uint32_t)n + 1);
    CHECK(load_status(m, (size_t)n - 1, &diag) == AIUI_UI_ERR_TRUNCATED);
    free(m);

    /* unknown node type */
    m = clone_blob(base, n);
    off = sec_off(m, 0x0006);
    m[off + 0] = 99;
    fix_crc(m, n);
    CHECK(load_status(m, n, &diag) == AIUI_UI_ERR_NODE);
    free(m);

    /* screen root with a parent */
    m = clone_blob(base, n);
    off = sec_off(m, 0x0006);
    w32(m + off + 8, 1);
    fix_crc(m, n);
    CHECK(load_status(m, n, &diag) == AIUI_UI_ERR_SCREEN);
    free(m);

    /* screen root out of range */
    m = clone_blob(base, n);
    off = sec_off(m, 0x0005);
    w32(m + off + 8, 9999); /* first screen record's root_node (count is 4 B) */
    fix_crc(m, n);
    CHECK(load_status(m, n, &diag) == AIUI_UI_ERR_SCREEN);
    free(m);

    /* unknown style prop */
    m = clone_blob(base, n);
    off = sec_off(m, 0x0008);
    w16(m + off, 9999);
    fix_crc(m, n);
    CHECK(load_status(m, n, &diag) == AIUI_UI_ERR_STYLE);
    free(m);

    /* contract name not in aiui_schema(): rewrite string "mode" -> "moxe" */
    m = clone_blob(base, n);
    {
        uint32_t soff = sec_off(m, 0x0001);
        uint32_t count = r32(m + soff);
        uint32_t data_off = soff + 4 + 4 * count;
        uint32_t data_size = sec_size(m, 0x0001) - (4 + 4 * count);
        uint32_t k;
        int patched = 0;
        for (k = 0; k + 5 <= data_size; k++) {
            if (memcmp(m + data_off + k, "mode", 4) == 0 && m[data_off + k + 4] == 0) {
                m[data_off + k + 3] = 'x';
                patched = 1;
                break;
            }
        }
        CHECK(patched == 1);
        fix_crc(m, n);
        CHECK(load_status(m, n, &diag) == AIUI_UI_ERR_SCHEMA);
    }
    free(m);

    free(base);
}

static void test_reload(void)
{
    size_t n = 0;
    uint8_t *base = read_file(FIXTURE_PATH, &n);
    uint8_t *bad;
    aiui_ui_diag diag;
    aiui_ui_db *db;

    printf("test_reload\n");
    CHECK(base != NULL);
    if (!base) return;

    db = aiui_ui_load(base, n, &diag);
    CHECK(db != NULL);
    if (!db) { free(base); return; }

    /* failure keeps the old db untouched and valid */
    bad = clone_blob(base, n);
    bad[n - 1] ^= 0xFF;
    CHECK(aiui_ui_reload(&db, bad, n, &diag) == false);
    CHECK((aiui_ui_status)diag.code == AIUI_UI_ERR_CHECKSUM);
    CHECK(db != NULL);
    CHECK(aiui_ui_screen_count(db) == 2);
    CHECK(strcmp(aiui_ui_screen_name(db, 0), "home") == 0);
    free(bad);

    /* wrong version is rejected too */
    bad = clone_blob(base, n);
    bad[8] = 7;
    fix_crc(bad, n);
    CHECK(aiui_ui_reload(&db, bad, n, &diag) == false);
    CHECK((aiui_ui_status)diag.code == AIUI_UI_ERR_VERSION);
    CHECK(aiui_ui_node_count(db) == 26);
    free(bad);

    /* success swaps the db (and frees the old one) */
    CHECK(aiui_ui_reload(&db, base, n, &diag) == true);
    CHECK(db != NULL);
    CHECK(aiui_ui_screen_count(db) == 2);
    CHECK(strcmp(aiui_ui_screen_name(db, 1), "settings") == 0);
    aiui_ui_free(db);
    free(base);
}

/* helpers for the view test */
static int find_bind(const aiui_bind *binds, int n, aiui_bind_kind kind, aiui_id id)
{
    int i;
    for (i = 0; i < n; i++) {
        if (binds[i].kind == kind && binds[i].id == id) return 1;
    }
    return 0;
}

static void test_view(void)
{
    aiui_ui_diag diag;
    aiui_ui_db *db;
    aiui_view *v;
    int n = 0;
    const aiui_bind *binds;
    aiui_cmd cmd;
    aiui_event ev;
    lv_obj_t *obj;

    printf("test_view\n");
    db = load_fixture(&diag);
    CHECK(db != NULL);
    if (!db) return;
    binds = aiui_ui_binds(db, &n);
    CHECK(find_bind(binds, n, AIUI_BIND_VALUE_EVENT, E_TEMP_SET));
    CHECK(find_bind(binds, n, AIUI_BIND_CHECKED, S_CHILD_LOCK));

    /* no resolvers -> build fails cleanly (font style on screen 0) */
    aiui_ui_set_resolvers(NULL, NULL, NULL, NULL);
    v = aiui_ui_view_create(db, NULL, NULL, &diag);
    CHECK(v == NULL);
    CHECK((aiui_ui_status)diag.code == AIUI_UI_ERR_ASSET);

    /* install resolvers and create the real view */
    aiui_ui_set_resolvers(image_resolver, NULL, font_resolver, NULL);
    aiui_bus_init();
    v = aiui_ui_view_create(db, NULL, NULL, &diag);
    CHECK(v != NULL);
    if (!v) { aiui_ui_free(db); return; }
    /* initial screen ready event */
    CHECK(pop_event(&ev) && ev.id == E_SCREEN_READY && ev.arg == 0);
    drain_events();

    CHECK(aiui_view_screen_index(v) == 0);
    CHECK(strcmp(aiui_view_text(v, "temp_value"), "21\xC2\xB0" "C") == 0);
    CHECK(strcmp(aiui_view_text(v, "track_label"), "--") == 0);
    CHECK(strcmp(aiui_view_text(v, "map_label"), "Heat") == 0);
    CHECK(strcmp(aiui_view_text(v, "zero_hint"), "on") == 0);
    CHECK(aiui_view_value(v, "temp_slider") == 21);
    CHECK(aiui_view_value(v, "temp_arc") == 21);
    CHECK(aiui_view_value(v, "temp_bar") == 21);
    CHECK(aiui_view_value(v, "lock_switch") == 0);
    CHECK(aiui_view_value(v, "mute_check") == 0);
    CHECK(aiui_view_value(v, "mode_dd") == 1);
    CHECK(aiui_view_value(v, "mode_roller") == 1);

    /* button text prop -> centered child label */
    obj = aiui_view_obj(v, "btn_plus");
    CHECK(obj != NULL);
    CHECK(lv_obj_get_child_count(obj) >= 1);
    if (obj && lv_obj_get_child_count(obj) >= 1) {
        lv_obj_t *label = lv_obj_get_child(obj, 0);
        CHECK(lv_obj_check_type(label, &lv_label_class));
        CHECK(strcmp(lv_label_get_text(label), "+") == 0);
    }
    /* image + line + led widgets exist with the right classes */
    obj = aiui_view_obj(v, "logo");
    CHECK(obj != NULL && lv_obj_check_type(obj, &lv_image_class));
    {
        const void *src = lv_image_get_src(obj);
        CHECK(src == (const void *)&IMG_DSC);
    }
    obj = aiui_view_obj(v, "spark");
    CHECK(obj != NULL && lv_obj_check_type(obj, &lv_line_class));
    obj = aiui_view_obj(v, "status_led");
    CHECK(obj != NULL && lv_obj_check_type(obj, &lv_led_class));
    obj = aiui_view_obj(v, "settings_title");
    CHECK(obj == NULL); /* lazy: settings screen not built yet */

    /* flex container layout: column flow + gap */
    obj = aiui_view_obj(v, "flex_col");
    CHECK(obj != NULL);
    CHECK(lv_obj_get_style_flex_flow(obj, LV_PART_MAIN) == LV_FLEX_FLOW_COLUMN);
    CHECK(lv_obj_get_style_pad_row(obj, LV_PART_MAIN) == 8);
    CHECK(lv_obj_get_style_pad_column(obj, LV_PART_MAIN) == 8);
    /* abs position/size on the root and children */
    obj = aiui_view_obj(v, "temp_slider");
    CHECK(obj != NULL);
    CHECK(lv_obj_get_x(obj) == 20 && lv_obj_get_y(obj) == 80);
    CHECK(lv_obj_get_width(obj) == 200 && lv_obj_get_height(obj) == 32);
    /* curated style props */
    obj = aiui_view_obj(v, "btn_plus");
    CHECK(obj != NULL);
    CHECK(lv_obj_get_style_radius(obj, LV_PART_MAIN) == 16);
    CHECK(lv_obj_get_style_border_width(obj, LV_PART_MAIN) == 2);
    CHECK(lv_obj_get_style_pad_top(obj, LV_PART_MAIN) == 4);
    CHECK(lv_obj_get_style_opa(obj, LV_PART_MAIN) == 240);
    /* font style resolved through the resolver */
    obj = aiui_view_obj(v, "temp_value");
    CHECK(obj != NULL);
    CHECK(lv_obj_get_style_text_font(obj, LV_PART_MAIN) == &lv_font_montserrat_28);
    /* hidden/disabled flags from the bin (none set) */
    CHECK(!lv_obj_has_flag(aiui_view_obj(v, "hint_label"), LV_OBJ_FLAG_HIDDEN));
    CHECK(!lv_obj_has_state(aiui_view_obj(v, "disabled_btn"), LV_STATE_DISABLED));

    /* M -> V: publish subjects and pump */
    aiui_pub_i(S_TARGET_C, 25);
    aiui_view_pump(v);
    CHECK(strcmp(aiui_view_text(v, "temp_value"), "25\xC2\xB0" "C") == 0);
    CHECK(aiui_view_value(v, "temp_slider") == 25);
    CHECK(aiui_view_value(v, "temp_arc") == 25);
    CHECK(aiui_view_value(v, "temp_bar") == 25);
    aiui_pub_b(S_CHILD_LOCK, true);
    aiui_view_pump(v);
    CHECK(aiui_view_value(v, "lock_switch") == 1);
    CHECK(aiui_view_value(v, "mute_check") == 1);
    CHECK(lv_obj_has_flag(aiui_view_obj(v, "hint_label"), LV_OBJ_FLAG_HIDDEN));
    CHECK(lv_obj_has_state(aiui_view_obj(v, "disabled_btn"), LV_STATE_DISABLED));
    aiui_pub_i(S_MODE, 0);
    aiui_pub_s(S_STATUS, "playing");
    aiui_view_pump(v);
    CHECK(strcmp(aiui_view_text(v, "map_label"), "Cool") == 0);
    CHECK(strcmp(aiui_view_text(v, "track_label"), "playing") == 0);

    /* V -> M: tap / long press / value change */
    drain_bus();
    aiui_view_tap(v, "btn_plus");
    CHECK(pop_cmd(&cmd) && cmd.id == C_TEMP_UP);
    aiui_view_tap(v, "btn_minus");
    CHECK(pop_cmd(&cmd) && cmd.id == C_TEMP_DOWN);
    aiui_view_tap(v, "flex_btn");
    CHECK(pop_event(&ev) && ev.id == E_TEMP_SET);
    drain_bus();
    lv_obj_send_event(aiui_view_obj(v, "btn_plus"), LV_EVENT_LONG_PRESSED, NULL);
    CHECK(pop_cmd(&cmd) && cmd.id == C_SET_RAW);
    /* switch/checked event: aiui_view_tap toggles and raises VALUE_CHANGED */
    aiui_view_tap(v, "lock_switch");
    CHECK(pop_event(&ev) && ev.id == E_CHILD_LOCK_CHANGED);
    CHECK(aiui_view_value(v, "lock_switch") == 0);
    drain_bus();

    /* screen switch keeps subjects but rebuilds widgets */
    aiui_view_set_screen(v, 1);
    CHECK(aiui_view_screen_index(v) == 1);
    CHECK(pop_event(&ev) && ev.id == E_SCREEN_READY && ev.arg == 1);
    drain_events();
    CHECK(aiui_view_obj(v, "temp_slider") == NULL);
    CHECK(strcmp(aiui_view_text(v, "settings_title"), "Settings") == 0);
    CHECK(strcmp(aiui_view_text(v, "settings_status"), "playing") == 0);
    aiui_pub_s(S_STATUS, "idle");
    aiui_view_pump(v);
    CHECK(strcmp(aiui_view_text(v, "settings_status"), "idle") == 0);
    aiui_view_tap(v, "back_btn");
    CHECK(pop_cmd(&cmd) && cmd.id == C_GO_HOME);
    drain_bus();

    /* direct per-screen build (live-console path) applies bindings too */
    CHECK(aiui_ui_build_screen(db, v, 0, NULL, &diag) != NULL);
    CHECK(aiui_view_obj(v, "temp_value") != NULL);
    CHECK(strcmp(aiui_view_text(v, "temp_value"), "25\xC2\xB0" "C") == 0);
    obj = aiui_view_obj(v, "mute_check");
    CHECK(obj != NULL && lv_obj_check_type(obj, &lv_checkbox_class));
    CHECK(obj != NULL && strcmp(lv_checkbox_get_text(obj), "Mute") == 0);
    aiui_view_tap(v, "btn_plus");
    CHECK(pop_cmd(&cmd) && cmd.id == C_TEMP_UP);

    aiui_view_destroy(v);
    drain_bus();
    aiui_ui_free(db);
}

static void test_cross_fixture(void)
{
    aiui_ui_diag diag;
    aiui_ui_db *db;
    aiui_view *v;
    size_t n = 0;
    uint8_t *blob;
    int n_binds = 0;

    printf("test_cross_fixture (%s)\n", AIUI_UI_EXTRA_FIXTURE);
    if (!AIUI_UI_EXTRA_FIXTURE[0]) {
        printf("  skip: no extra fixture configured\n");
        return;
    }
    blob = read_file(AIUI_UI_EXTRA_FIXTURE, &n);
    if (!blob) {
        printf("  skip: not present\n");
        return;
    }
    db = aiui_ui_load(blob, n, &diag);
    free(blob);
    if (!db) {
        if ((aiui_ui_status)diag.code == AIUI_UI_ERR_SCHEMA) {
            printf("  skip: fixture contract names not in this test schema\n");
            return;
        }
        printf("  FAIL python fixture load: %s (%s)\n", diag.message,
               aiui_ui_status_name((aiui_ui_status)diag.code));
        g_failures++;
        return;
    }
    CHECK(aiui_ui_screen_count(db) >= 1);
    CHECK(aiui_ui_node_count(db) > 0);
    CHECK(aiui_ui_screen_name(db, 0) != NULL);
    (void)aiui_ui_binds(db, &n_binds);
    CHECK(n_binds > 0);
    /* build the same tree path from the Python-emitted bytes */
    aiui_ui_set_resolvers(image_resolver, NULL, font_resolver, NULL);
    v = aiui_ui_view_create(db, NULL, NULL, &diag);
    CHECK(v != NULL);
    if (v) {
        CHECK(aiui_view_widget_count(v) > 0);
        aiui_view_destroy(v);
    }
    drain_bus();
    aiui_ui_free(db);
}

static void test_oom(void)
{
    size_t n = 0;
    uint8_t *base = read_file(FIXTURE_PATH, &n);
    aiui_ui_diag diag;
    aiui_ui_db *db;

    printf("test_oom\n");
    CHECK(base != NULL);
    if (!base) return;

    g_fail_after = 0; /* first allocation (db) fails */
    CHECK(aiui_ui_load(base, n, &diag) == NULL);
    CHECK((aiui_ui_status)diag.code == AIUI_UI_ERR_OOM);
    g_fail_after = -1;

    g_fail_after = 1; /* db ok, blob copy fails */
    CHECK(aiui_ui_load(base, n, &diag) == NULL);
    CHECK((aiui_ui_status)diag.code == AIUI_UI_ERR_OOM);
    g_fail_after = -1;

    db = aiui_ui_load(base, n, &diag);
    CHECK(db != NULL);
    g_fail_after = 0;
    CHECK(aiui_ui_reload(&db, base, n, &diag) == false);
    CHECK((aiui_ui_status)diag.code == AIUI_UI_ERR_OOM);
    CHECK(db != NULL && aiui_ui_screen_count(db) == 2);
    g_fail_after = -1;
    aiui_ui_free(db);
    free(base);
}

static void test_leaks(size_t baseline)
{
    printf("test_leaks\n");
    if (g_live_allocs != baseline) {
        printf("  FAIL live port allocations after teardown: %zu (baseline %zu)\n",
               g_live_allocs, baseline);
        g_failures++;
    }
}

int main(void)
{
    size_t baseline = g_live_allocs;

    aiui_bus_init();

    test_contract();
    test_load_valid();
    test_reject_bad();
    test_reload();
    test_view();
    test_cross_fixture();
    test_oom();

    /* view/subject/db allocations must all be released on the port */
    test_leaks(baseline);
    if (g_failures) {
        printf("FAILED: %d check(s)\n", g_failures);
        return 1;
    }
    printf("OK: ui_data tests passed\n");
    return 0;
}
