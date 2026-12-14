/* Data-driven runtime UI loader (AIUI-UI-BIN v1) for LVGL 9.5.0.
 *
 * The UI is data: the host compiler emits ui.bin (see docs/UI-BIN.md) and this
 * file parses/validates it, then builds the real LVGL widget tree on the
 * desktop sim or the device. It replaces generated UI C without touching M.
 *
 * Scope of this file:
 *   - strict parse + validation (header, CRC32, sections, 72 B nodes, tree,
 *     contract names, style props) with no LVGL side effects in aiui_ui_load();
 *   - widget construction for all node types of UI-BIN.md §10;
 *   - layout (abs / flex row / flex column, gap/pad/align/size);
 *   - curated style props only, applied with lv_obj_set_style_*();
 *   - aiui_bind table + EVENTS -> aiui_post_cmd()/aiui_post_event() wiring;
 *   - aiui_view integration: screen defs, binds, view create, per-screen build
 *     and hot reload.
 *
 * One active db/view per process (same limitation as lvgl_view).
 * All memory goes through aiui_port_alloc/free; the core ABI never calls libc.
 */
#include "aiui/ui_data.h"

#include "aiui/port.h"
#include "aiui/schema.h"
#include "aiui_util.h"

/* The bin is pinned to 9.5.0; refuse to compile the loader against anything
 * else (the header version record is checked at run time too). */
#if !defined(LVGL_VERSION_MAJOR) || !defined(LVGL_VERSION_MINOR) || !defined(LVGL_VERSION_PATCH)
#error "ui_data.c needs lvgl.h (LVGL_VERSION_* macros)"
#endif
#if LVGL_VERSION_MAJOR != 9 || LVGL_VERSION_MINOR != 5 || LVGL_VERSION_PATCH != 0
#error "ui_data.c must be built against the pinned LVGL 9.5.0"
#endif

/* ---------------------------------------------------------------- layout */
#define UI_MAGIC "AIUIBIN\0"
#define UI_HEADER_SIZE 48u
#define UI_NODE_STRIDE 72u
#define UI_PROP_STRIDE 16u
#define UI_STYLE_STRIDE 16u
#define UI_BIND_STRIDE 20u
#define UI_EVENT_STRIDE 12u
#define UI_SCREEN_STRIDE 12u
#define UI_ASSET_STRIDE 20u
#define UI_MAX_SECTIONS 13
#define UI_MAX_STRINGS 65535u
#define UI_MAX_STRING_BYTES 512u
#define UI_MAX_POINTS 4096u
#define UI_MAX_VALUES 8192u

/* section ids (UI-BIN.md §3) */
#define SEC_STRINGS 0x0001u
#define SEC_THEME 0x0002u
#define SEC_ASSETS 0x0003u
#define SEC_CONTRACT 0x0004u
#define SEC_SCREENS 0x0005u
#define SEC_NODES 0x0006u
#define SEC_PROPS 0x0007u
#define SEC_STYLES 0x0008u
#define SEC_BINDS 0x0009u
#define SEC_EVENTS 0x000Au
#define SEC_NAV 0x000Bu
#define SEC_POINTS 0x000Cu
#define SEC_VALUES 0x000Du

/* node types (UI-BIN.md §10) */
enum {
    NT_OBJ = 0, NT_LABEL, NT_BUTTON, NT_IMAGE, NT_SLIDER, NT_ARC, NT_BAR,
    NT_SWITCH, NT_CHECKBOX, NT_DROPDOWN, NT_ROLLER, NT_LED, NT_LINE, NT_COUNT
};
/* node layouts */
enum { NL_ABS = 0, NL_ROW = 1, NL_COLUMN = 2 };
/* node flags */
#define NF_HIDDEN 0x0001u
#define NF_DISABLED 0x0002u
/* property keys (UI-BIN.md §11) */
enum {
    PK_TEXT = 1, PK_SRC, PK_CHECKED, PK_VALUE, PK_MIN, PK_MAX, PK_OPTIONS,
    PK_SELECTED, PK_VISIBLE_ROWS, PK_COLOR, PK_POINTS
};
/* property value types */
enum { PT_INT = 0, PT_BOOL = 1, PT_STRING = 2, PT_POINTS = 3 };
/* style value types */
enum { SV_INT = 0, SV_COLOR = 1, SV_STRING = 2, SV_OPA = 3 };
/* EVENTS on/kinds (§14) */
enum { EV_ON_CLICK = 0, EV_ON_LONG_PRESS, EV_ON_VALUE_CHANGED, EV_ON_CHECKED };
enum { EVK_CMD = 0, EVK_EVENT = 1 };

typedef struct {
    uint16_t id;
    uint16_t flags;
    uint32_t off;
    uint32_t size;
} ui_section;

typedef struct {
    uint32_t node;
    uint8_t kind;   /* EVK_CMD / EVK_EVENT */
    aiui_id id;
} ui_longpress;

struct aiui_ui_db {
    uint8_t  *blob;      /* private copy of the ui.bin */
    uint32_t  size;
    uint32_t  node_count;
    uint32_t  screen_count;

    ui_section sections[UI_MAX_SECTIONS];
    int        n_sections;

    /* STRINGS */
    uint32_t str_count;
    uint32_t str_offsets_off;  /* absolute file offsets */
    uint32_t str_data_off;
    uint32_t str_data_size;

    /* THEME records (pointers into blob) */
    const uint8_t *theme_colors;
    uint32_t       color_count;
    const uint8_t *theme_fonts;
    uint32_t       font_count;
    const uint8_t *theme_radii;
    uint32_t       radius_count;
    const uint8_t *theme_spaces;
    uint32_t       space_count;

    /* ASSETS */
    const uint8_t *assets;
    uint32_t       asset_count;

    /* CONTRACT */
    const uint8_t *contract;
    uint32_t       c_subject_count;
    uint32_t       c_cmd_count;
    uint32_t       c_event_count;

    /* SCREENS (u32 count then 12 B records) */
    const uint8_t *screens;

    /* NODES */
    const uint8_t *nodes;
    uint32_t      *node_screen;  /* NODES -> screen index */

    /* optional sections (payload pointers + sizes) */
    const uint8_t *styles;  uint32_t styles_size;
    const uint8_t *props;   uint32_t props_size;
    const uint8_t *binds;   uint32_t binds_size;
    const uint8_t *events;  uint32_t events_size;
    const uint8_t *points;  uint32_t points_size;
    const uint8_t *values;  uint32_t values_size;

    /* runtime tables */
    aiui_screen_def *defs;
    aiui_bind       *binds_tbl;
    int              bind_count;
    const char     **bind_values;   /* decoded VALUES strings */
    uint32_t         bind_values_count;
    ui_longpress    *longpress;
    int              longpress_count;
    lv_point_precise_t **line_points;   /* per node; built lazily */
};

/* ------------------------------------------------------------- read helpers */
static uint16_t rd_u16(const uint8_t *p)
{
    return (uint16_t)((uint16_t)p[0] | ((uint16_t)p[1] << 8));
}

static int16_t rd_i16(const uint8_t *p)
{
    return (int16_t)rd_u16(p);
}

static uint32_t rd_u32(const uint8_t *p)
{
    return (uint32_t)p[0] | ((uint32_t)p[1] << 8) | ((uint32_t)p[2] << 16) | ((uint32_t)p[3] << 24);
}

static int32_t rd_i32(const uint8_t *p)
{
    return (int32_t)rd_u32(p);
}

static bool range_ok(uint32_t off, uint32_t len, uint32_t size)
{
    return off <= size && len <= size - off;
}

static void generic_build(aiui_view *v);

/* ------------------------------------------------------------ diagnostics */
static void diag_set(aiui_ui_diag *d, aiui_ui_status status, uint32_t off, const char *msg)
{
    size_t i = 0;
    if (!d) return;
    d->code = (uint16_t)status;
    d->flags = 0;
    d->offset = off;
    if (msg) {
        while (msg[i] && i + 1 < AIUI_UI_DIAG_MESSAGE) {
            d->message[i] = msg[i];
            i++;
        }
    }
    d->message[i] = '\0';
}

static bool dfail(aiui_ui_diag *d, aiui_ui_status st, uint32_t off, const char *msg)
{
    diag_set(d, st, off, msg);
    return false;
}

/* ------------------------------------------------------------------ strings */
static const char *db_str(const aiui_ui_db *db, uint32_t idx)
{
    uint32_t rel;
    if (!db || idx >= db->str_count) return NULL;
    rel = rd_u32(db->blob + db->str_offsets_off + 4u * idx);
    if (rel >= db->str_data_size) return NULL;
    return (const char *)(db->blob + db->str_data_off + rel);
}

/* --------------------------------------------------------------- node reads */
static const uint8_t *node_rec(const aiui_ui_db *db, uint32_t i)
{
    return db->nodes + (size_t)i * UI_NODE_STRIDE;
}
static uint8_t  nod_type(const uint8_t *n)    { return n[0]; }
static uint8_t  nod_layout(const uint8_t *n)  { return n[1]; }
static uint16_t nod_flags(const uint8_t *n)   { return rd_u16(n + 2); }
static uint32_t nod_id_str(const uint8_t *n)  { return rd_u32(n + 4); }
static uint32_t nod_parent(const uint8_t *n)  { return rd_u32(n + 8); }
static uint32_t nod_first(const uint8_t *n)   { return rd_u32(n + 12); }
static uint32_t nod_next(const uint8_t *n)    { return rd_u32(n + 16); }
static int16_t  nod_x(const uint8_t *n)       { return rd_i16(n + 20); }
static int16_t  nod_y(const uint8_t *n)       { return rd_i16(n + 22); }
static int16_t  nod_w(const uint8_t *n)       { return rd_i16(n + 24); }
static int16_t  nod_h(const uint8_t *n)       { return rd_i16(n + 26); }
static uint16_t nod_gap(const uint8_t *n)     { return rd_u16(n + 28); }
static uint16_t nod_pad_row(const uint8_t *n) { return rd_u16(n + 30); }
static uint16_t nod_pad_col(const uint8_t *n) { return rd_u16(n + 32); }
static uint8_t  nod_align_main(const uint8_t *n) { return n[34]; }
static uint8_t  nod_align_cross(const uint8_t *n) { return n[35]; }
static uint16_t nod_pad_top(const uint8_t *n) { return rd_u16(n + 36); }
static uint16_t nod_pad_bottom(const uint8_t *n) { return rd_u16(n + 38); }
static uint16_t nod_pad_left(const uint8_t *n) { return rd_u16(n + 40); }
static uint16_t nod_pad_right(const uint8_t *n) { return rd_u16(n + 42); }
static uint32_t nod_style_off(const uint8_t *n) { return rd_u32(n + 44); }
static uint16_t nod_style_count(const uint8_t *n) { return rd_u16(n + 48); }
static uint16_t nod_prop_count(const uint8_t *n) { return rd_u16(n + 50); }
static uint32_t nod_prop_off(const uint8_t *n)  { return rd_u32(n + 52); }
static uint32_t nod_bind_off(const uint8_t *n)  { return rd_u32(n + 56); }
static uint16_t nod_bind_count(const uint8_t *n) { return rd_u16(n + 60); }
static uint16_t nod_event_count(const uint8_t *n) { return rd_u16(n + 62); }
static uint32_t nod_event_off(const uint8_t *n) { return rd_u32(n + 64); }
static uint32_t nod_reserved(const uint8_t *n) { return rd_u32(n + 68); }

static bool node_id_ok(const aiui_ui_db *db, uint32_t i);

/* ------------------------------------------------------------ theme lookup */
static bool theme_has_font(const aiui_ui_db *db, uint32_t name_idx)
{
    uint32_t i;
    const char *want = db_str(db, name_idx);
    if (!want) return false;
    for (i = 0; i < db->font_count; i++) {
        const uint8_t *rec = db->theme_fonts + (size_t)i * 16u;
        const char *name = db_str(db, rd_u32(rec));
        if (name && aiui_str_cmp(name, want) == 0) return true;
    }
    return false;
}

static const char *theme_font_name(const aiui_ui_db *db, uint32_t name_idx)
{
    return db_str(db, name_idx);
}

/* ------------------------------------------------------------- style props */
/* The curated subset of UI-BIN §12 / ui_vocab.SPEC_STYLE_PROPS, expressed as
 * the pinned lv_style_prop_t values. */
static bool style_prop_allowed(uint16_t prop)
{
    switch (prop) {
    case LV_STYLE_BG_COLOR:
    case LV_STYLE_BG_OPA:
    case LV_STYLE_TEXT_COLOR:
    case LV_STYLE_TEXT_OPA:
    case LV_STYLE_BORDER_COLOR:
    case LV_STYLE_BORDER_WIDTH:
    case LV_STYLE_BORDER_OPA:
    case LV_STYLE_RADIUS:
    case LV_STYLE_PAD_TOP:
    case LV_STYLE_PAD_BOTTOM:
    case LV_STYLE_PAD_LEFT:
    case LV_STYLE_PAD_RIGHT:
    case LV_STYLE_OPA:
    case LV_STYLE_TEXT_FONT:
    case LV_STYLE_TEXT_ALIGN:
    case LV_STYLE_TEXT_LETTER_SPACE:
    case LV_STYLE_TEXT_LINE_SPACE:
    case LV_STYLE_SHADOW_WIDTH:
    case LV_STYLE_SHADOW_COLOR:
    case LV_STYLE_SHADOW_OPA:
        return true;
    default:
        return false;
    }
}

static bool style_prop_type_ok(uint16_t prop, uint8_t type)
{
    switch (prop) {
    case LV_STYLE_BG_COLOR:
    case LV_STYLE_TEXT_COLOR:
    case LV_STYLE_BORDER_COLOR:
    case LV_STYLE_SHADOW_COLOR:
        return type == SV_COLOR;
    case LV_STYLE_BG_OPA:
    case LV_STYLE_TEXT_OPA:
    case LV_STYLE_BORDER_OPA:
    case LV_STYLE_OPA:
    case LV_STYLE_SHADOW_OPA:
        return type == SV_OPA;
    case LV_STYLE_TEXT_FONT:
        return type == SV_STRING;
    default:
        return type == SV_INT;
    }
}

/* ------------------------------------------------------------------ loading */

static bool parse_sections(aiui_ui_db *db, aiui_ui_diag *d)
{
    uint32_t count = rd_u32(db->blob + 20);
    uint32_t table = rd_u32(db->blob + 24);
    uint32_t i, j;
    int      known = 0;

    if (count == 0 || count > UI_MAX_SECTIONS) {
        return dfail(d, AIUI_UI_ERR_FORMAT, 20, "bad section_count");
    }
    if (table != UI_HEADER_SIZE) {
        return dfail(d, AIUI_UI_ERR_FORMAT, 24, "bad section_table_offset");
    }
    if (!range_ok(table, count * 16u, db->size)) {
        return dfail(d, AIUI_UI_ERR_TRUNCATED, 24, "section table outside file");
    }
    db->n_sections = 0;
    for (i = 0; i < count; i++) {
        const uint8_t *e = db->blob + table + i * 16u;
        uint16_t id = rd_u16(e);
        uint16_t flags = rd_u16(e + 2);
        uint32_t off = rd_u32(e + 4);
        uint32_t size = rd_u32(e + 8);
        uint32_t reserved = rd_u32(e + 12);

        if (reserved != 0) return dfail(d, AIUI_UI_ERR_FORMAT, table + i * 16u, "section reserved != 0");
        if (flags & ~1u) return dfail(d, AIUI_UI_ERR_FORMAT, table + i * 16u, "section flags != 0");
        if (i > 0 && id <= db->sections[db->n_sections - 1].id) {
            return dfail(d, AIUI_UI_ERR_FORMAT, table + i * 16u, "sections not ascending");
        }
        if (id < SEC_STRINGS || id > SEC_VALUES) {
            if (flags & 1u) continue;  /* forward-compatible optional section */
            return dfail(d, AIUI_UI_ERR_FORMAT, table + i * 16u, "unknown section id");
        }
        if (off < table + count * 16u) {
            return dfail(d, AIUI_UI_ERR_TRUNCATED, off, "section overlaps header/table");
        }
        if (!range_ok(off, size, db->size)) {
            return dfail(d, AIUI_UI_ERR_TRUNCATED, off, "section outside file");
        }
        for (j = 0; j < (uint32_t)db->n_sections; j++) {
            const ui_section *s = &db->sections[j];
            if (size == 0 || s->size == 0) continue;
            if (off < s->off + s->size && s->off < off + size) {
                return dfail(d, AIUI_UI_ERR_FORMAT, off, "overlapping sections");
            }
        }
        db->sections[db->n_sections].id = id;
        db->sections[db->n_sections].flags = flags;
        db->sections[db->n_sections].off = off;
        db->sections[db->n_sections].size = size;
        db->n_sections++;
        known++;
    }
    if (known <= 0) return dfail(d, AIUI_UI_ERR_FORMAT, 20, "no known sections");
    return true;
}

static const ui_section *find_section(const aiui_ui_db *db, uint16_t id)
{
    int i;
    for (i = 0; i < db->n_sections; i++) {
        if (db->sections[i].id == id) return &db->sections[i];
    }
    return NULL;
}

static bool parse_strings(aiui_ui_db *db, aiui_ui_diag *d)
{
    const ui_section *s = find_section(db, SEC_STRINGS);
    uint32_t count, table_bytes, data_bytes, i, prev = 0;

    if (!s) return dfail(d, AIUI_UI_ERR_FORMAT, 0, "missing STRINGS section");
    if (rd_u32(db->blob + 28) != s->off || rd_u32(db->blob + 32) != s->size) {
        return dfail(d, AIUI_UI_ERR_FORMAT, 28, "STRINGS section != header string_table_*");
    }
    if (s->size < 4) return dfail(d, AIUI_UI_ERR_TRUNCATED, s->off, "STRINGS too small");
    count = rd_u32(db->blob + s->off);
    if (count == 0 || count > UI_MAX_STRINGS) {
        return dfail(d, AIUI_UI_ERR_FORMAT, s->off, "bad STRINGS count");
    }
    if (count > (s->size - 4u) / 4u) {
        return dfail(d, AIUI_UI_ERR_TRUNCATED, s->off, "STRINGS offset table outside section");
    }
    table_bytes = 4u + 4u * count;
    data_bytes = s->size - table_bytes;
    if (data_bytes == 0) return dfail(d, AIUI_UI_ERR_TRUNCATED, s->off, "STRINGS data empty");
    db->str_count = count;
    db->str_offsets_off = s->off + 4u;
    db->str_data_off = s->off + table_bytes;
    db->str_data_size = data_bytes;
    for (i = 0; i < count; i++) {
        uint32_t rel = rd_u32(db->blob + db->str_offsets_off + 4u * i);
        uint32_t k = rel;
        bool terminated = false;
        if (rel >= data_bytes) return dfail(d, AIUI_UI_ERR_STRING, s->off, "string offset outside data");
        if (i == 0 && rel != 0) return dfail(d, AIUI_UI_ERR_STRING, s->off, "empty string must be index 0");
        if (i > 0 && rel <= prev) return dfail(d, AIUI_UI_ERR_STRING, s->off, "string offsets not ascending");
        prev = rel;
        while (k < data_bytes) {
            if (db->blob[db->str_data_off + k] == 0) { terminated = true; break; }
            k++;
        }
        if (!terminated) return dfail(d, AIUI_UI_ERR_STRING, s->off, "unterminated string");
        if (k - rel > UI_MAX_STRING_BYTES) return dfail(d, AIUI_UI_ERR_STRING, s->off, "string too long");
    }
    if (db->blob[db->str_data_off] != 0) return dfail(d, AIUI_UI_ERR_STRING, s->off, "empty string not NUL");
    return true;
}

static bool parse_theme(aiui_ui_db *db, aiui_ui_diag *d)
{
    const ui_section *s = find_section(db, SEC_THEME);
    uint32_t pos = 0, i;

    if (!s) return dfail(d, AIUI_UI_ERR_FORMAT, 0, "missing THEME section");
    if (s->size < 16) return dfail(d, AIUI_UI_ERR_TRUNCATED, s->off, "THEME too small");
#define THEME_TAKE(n) \
    do { \
        if (!range_ok(pos, (n), s->size)) return dfail(d, AIUI_UI_ERR_TRUNCATED, s->off + pos, "THEME truncated"); \
    } while (0)
    db->color_count = rd_u32(db->blob + s->off + pos);
    pos += 4;
    THEME_TAKE((size_t)db->color_count * 8u);
    db->theme_colors = db->blob + s->off + pos;
    pos += db->color_count * 8u;
    db->font_count = rd_u32(db->blob + s->off + pos);
    pos += 4;
    THEME_TAKE((size_t)db->font_count * 16u);
    db->theme_fonts = db->blob + s->off + pos;
    pos += db->font_count * 16u;
    db->radius_count = rd_u32(db->blob + s->off + pos);
    pos += 4;
    THEME_TAKE((size_t)db->radius_count * 8u);
    db->theme_radii = db->blob + s->off + pos;
    pos += db->radius_count * 8u;
    db->space_count = rd_u32(db->blob + s->off + pos);
    pos += 4;
    THEME_TAKE((size_t)db->space_count * 8u);
    db->theme_spaces = db->blob + s->off + pos;
    pos += db->space_count * 8u;
#undef THEME_TAKE
    if (pos != s->size) return dfail(d, AIUI_UI_ERR_FORMAT, s->off, "THEME trailing bytes");
    for (i = 0; i < db->color_count; i++) {
        if (!db_str(db, rd_u32(db->theme_colors + (size_t)i * 8u))) {
            return dfail(d, AIUI_UI_ERR_STRING, s->off, "THEME color name string");
        }
    }
    for (i = 0; i < db->font_count; i++) {
        const uint8_t *rec = db->theme_fonts + (size_t)i * 16u;
        if (!db_str(db, rd_u32(rec)) || !db_str(db, rd_u32(rec + 4)) || !db_str(db, rd_u32(rec + 12))) {
            return dfail(d, AIUI_UI_ERR_STRING, s->off, "THEME font strings");
        }
    }
    for (i = 0; i < db->radius_count; i++) {
        if (!db_str(db, rd_u32(db->theme_radii + (size_t)i * 8u))) {
            return dfail(d, AIUI_UI_ERR_STRING, s->off, "THEME radius name string");
        }
    }
    for (i = 0; i < db->space_count; i++) {
        if (!db_str(db, rd_u32(db->theme_spaces + (size_t)i * 8u))) {
            return dfail(d, AIUI_UI_ERR_STRING, s->off, "THEME space name string");
        }
    }
    return true;
}

static bool parse_assets(aiui_ui_db *db, aiui_ui_diag *d)
{
    const ui_section *s = find_section(db, SEC_ASSETS);
    uint32_t i;

    if (!s) { db->asset_count = 0; db->assets = NULL; return true; }
    if (s->size < 4) return dfail(d, AIUI_UI_ERR_TRUNCATED, s->off, "ASSETS too small");
    db->asset_count = rd_u32(db->blob + s->off);
    if (s->size != 4u + (size_t)db->asset_count * UI_ASSET_STRIDE) {
        return dfail(d, AIUI_UI_ERR_FORMAT, s->off, "ASSETS size/count mismatch");
    }
    db->assets = db->blob + s->off + 4u;
    for (i = 0; i < db->asset_count; i++) {
        const uint8_t *rec = db->assets + (size_t)i * UI_ASSET_STRIDE;
        if (rec[1] > 2) return dfail(d, AIUI_UI_ERR_FORMAT, s->off, "ASSETS kind invalid");
        if (rec[2] || rec[3] || rec[4]) return dfail(d, AIUI_UI_ERR_FORMAT, s->off, "ASSETS reserved != 0");
        if (!db_str(db, rd_u32(rec)) || !db_str(db, rd_u32(rec + 4)) ||
            !db_str(db, rd_u32(rec + 8)) || !db_str(db, rd_u32(rec + 12))) {
            return dfail(d, AIUI_UI_ERR_STRING, s->off, "ASSETS string index");
        }
    }
    return true;
}

static bool asset_exists(const aiui_ui_db *db, uint32_t id_str)
{
    uint32_t i;
    const char *want = db_str(db, id_str);
    if (!want) return false;
    for (i = 0; i < db->asset_count; i++) {
        const uint8_t *rec = db->assets + (size_t)i * UI_ASSET_STRIDE;
        const char *id = db_str(db, rd_u32(rec));
        if (id && aiui_str_cmp(id, want) == 0) return true;
    }
    return false;
}

static bool parse_contract(aiui_ui_db *db, aiui_ui_diag *d)
{
    const ui_section *s = find_section(db, SEC_CONTRACT);
    uint32_t pos = 0, i;

    if (!s) return dfail(d, AIUI_UI_ERR_FORMAT, 0, "missing CONTRACT section");
    if (s->size < 12) return dfail(d, AIUI_UI_ERR_TRUNCATED, s->off, "CONTRACT too small");
    db->contract = db->blob + s->off;
    db->c_subject_count = rd_u32(db->contract + pos);
    pos += 4;
    if (!range_ok(pos, db->c_subject_count * 4u, s->size)) {
        return dfail(d, AIUI_UI_ERR_TRUNCATED, s->off, "CONTRACT subjects truncated");
    }
    for (i = 0; i < db->c_subject_count; i++) {
        const char *name = db_str(db, rd_u32(db->contract + pos + 4u * i));
        if (!name) return dfail(d, AIUI_UI_ERR_STRING, s->off, "CONTRACT subject string");
        if (aiui_subject_by_name(name) == AIUI_ID_NONE) {
            return dfail(d, AIUI_UI_ERR_SCHEMA, s->off, "subject not in aiui_schema");
        }
    }
    pos += db->c_subject_count * 4u;
    if (!range_ok(pos, 4, s->size)) return dfail(d, AIUI_UI_ERR_TRUNCATED, s->off, "CONTRACT cmds truncated");
    db->c_cmd_count = rd_u32(db->contract + pos);
    pos += 4;
    if (!range_ok(pos, db->c_cmd_count * 4u, s->size)) {
        return dfail(d, AIUI_UI_ERR_TRUNCATED, s->off, "CONTRACT cmds truncated");
    }
    for (i = 0; i < db->c_cmd_count; i++) {
        const char *name = db_str(db, rd_u32(db->contract + pos + 4u * i));
        if (!name) return dfail(d, AIUI_UI_ERR_STRING, s->off, "CONTRACT cmd string");
        if (aiui_cmd_by_name(name) == AIUI_ID_NONE) {
            return dfail(d, AIUI_UI_ERR_SCHEMA, s->off, "command not in aiui_schema");
        }
    }
    pos += db->c_cmd_count * 4u;
    if (!range_ok(pos, 4, s->size)) return dfail(d, AIUI_UI_ERR_TRUNCATED, s->off, "CONTRACT events truncated");
    db->c_event_count = rd_u32(db->contract + pos);
    pos += 4;
    if (!range_ok(pos, db->c_event_count * 4u, s->size)) {
        return dfail(d, AIUI_UI_ERR_TRUNCATED, s->off, "CONTRACT events truncated");
    }
    for (i = 0; i < db->c_event_count; i++) {
        const char *name = db_str(db, rd_u32(db->contract + pos + 4u * i));
        if (!name) return dfail(d, AIUI_UI_ERR_STRING, s->off, "CONTRACT event string");
        if (aiui_event_by_name(name) == AIUI_ID_NONE) {
            return dfail(d, AIUI_UI_ERR_SCHEMA, s->off, "event not in aiui_schema");
        }
    }
    pos += db->c_event_count * 4u;
    if (pos != s->size) return dfail(d, AIUI_UI_ERR_FORMAT, s->off, "CONTRACT trailing bytes");
    return true;
}

static bool parse_screens(aiui_ui_db *db, aiui_ui_diag *d)
{
    const ui_section *s = find_section(db, SEC_SCREENS);
    uint32_t count, i;

    if (!s) return dfail(d, AIUI_UI_ERR_FORMAT, 0, "missing SCREENS section");
    if (s->size < 4) return dfail(d, AIUI_UI_ERR_TRUNCATED, s->off, "SCREENS too small");
    count = rd_u32(db->blob + s->off);
    if (count == 0) return dfail(d, AIUI_UI_ERR_SCREEN, s->off, "no screens");
    if (s->size != 4u + (size_t)count * UI_SCREEN_STRIDE) {
        return dfail(d, AIUI_UI_ERR_SCREEN, s->off, "SCREENS size/count mismatch");
    }
    if (count != db->screen_count) {
        return dfail(d, AIUI_UI_ERR_SCREEN, s->off, "SCREENS count != header screen_count");
    }
    db->screens = db->blob + s->off + 4u;
    for (i = 0; i < count; i++) {
        const uint8_t *rec = db->screens + (size_t)i * UI_SCREEN_STRIDE;
        uint32_t root = rd_u32(rec + 4);
        uint32_t j;
        if (!db_str(db, rd_u32(rec))) {
            return dfail(d, AIUI_UI_ERR_STRING, s->off, "SCREENS id string");
        }
        if (root >= db->node_count) {
            return dfail(d, AIUI_UI_ERR_SCREEN, s->off, "screen root out of range");
        }
        if (rd_u16(rec + 10) != 0) {
            return dfail(d, AIUI_UI_ERR_SCREEN, s->off, "SCREENS reserved != 0");
        }
        for (j = 0; j < i; j++) {
            const char *a = db_str(db, rd_u32(rec));
            const char *b = db_str(db, rd_u32(db->screens + (size_t)j * UI_SCREEN_STRIDE));
            if (a && b && aiui_str_cmp(a, b) == 0) {
                return dfail(d, AIUI_UI_ERR_SCREEN, s->off, "duplicate screen name");
            }
        }
    }
    return true;
}

/* Validate the optional sections' structure and their relation to the nodes. */
static bool parse_optional_sections(aiui_ui_db *db, aiui_ui_diag *d)
{
    const ui_section *s;

    s = find_section(db, SEC_STYLES);
    if (s) { db->styles = db->blob + s->off; db->styles_size = s->size; }
    s = find_section(db, SEC_PROPS);
    if (s) { db->props = db->blob + s->off; db->props_size = s->size; }
    s = find_section(db, SEC_BINDS);
    if (s) { db->binds = db->blob + s->off; db->binds_size = s->size; }
    s = find_section(db, SEC_EVENTS);
    if (s) { db->events = db->blob + s->off; db->events_size = s->size; }
    s = find_section(db, SEC_POINTS);
    if (s) {
        uint32_t n;
        if (s->size < 4) return dfail(d, AIUI_UI_ERR_TRUNCATED, s->off, "POINTS too small");
        n = rd_u32(db->blob + s->off);
        if (n > UI_MAX_POINTS) return dfail(d, AIUI_UI_ERR_FORMAT, s->off, "POINTS count too large");
        if (s->size != 4u + (size_t)n * 4u) {
            return dfail(d, AIUI_UI_ERR_FORMAT, s->off, "POINTS size/count mismatch");
        }
        db->points = db->blob + s->off;
        db->points_size = s->size;
    }
    s = find_section(db, SEC_VALUES);
    if (s) {
        uint32_t n, i;
        if (s->size < 4) return dfail(d, AIUI_UI_ERR_TRUNCATED, s->off, "VALUES too small");
        n = rd_u32(db->blob + s->off);
        if (n > UI_MAX_VALUES) return dfail(d, AIUI_UI_ERR_FORMAT, s->off, "VALUES count too large");
        if (s->size != 4u + (size_t)n * 4u) {
            return dfail(d, AIUI_UI_ERR_FORMAT, s->off, "VALUES size/count mismatch");
        }
        for (i = 0; i < n; i++) {
            if (!db_str(db, rd_u32(db->blob + s->off + 4u + 4u * i))) {
                return dfail(d, AIUI_UI_ERR_STRING, s->off, "VALUES string index");
            }
        }
        db->values = db->blob + s->off;
        db->values_size = s->size;
    }
    s = find_section(db, SEC_NAV);
    if (s) {
        uint32_t n, i;
        if (s->size < 4) return dfail(d, AIUI_UI_ERR_TRUNCATED, s->off, "NAV too small");
        n = rd_u32(db->blob + s->off);
        if (s->size != 4u + (size_t)n * 8u) return dfail(d, AIUI_UI_ERR_FORMAT, s->off, "NAV size/count mismatch");
        for (i = 0; i < n; i++) {
            if (!db_str(db, rd_u32(db->blob + s->off + 4u + 8u * i)) ||
                !db_str(db, rd_u32(db->blob + s->off + 8u + 8u * i))) {
                return dfail(d, AIUI_UI_ERR_STRING, s->off, "NAV string index");
            }
        }
    }
    return true;
}

/* ------------------------------------------------------------ node records */
static bool node_id_ok(const aiui_ui_db *db, uint32_t i)
{
    return db_str(db, nod_id_str(node_rec(db, i))) != NULL;
}

static bool validate_props(aiui_ui_db *db, uint32_t idx, aiui_ui_diag *d)
{
    const uint8_t *n = node_rec(db, idx);
    uint16_t count = nod_prop_count(n);
    uint32_t off = nod_prop_off(n);
    uint16_t i;

    if (count == 0) return true;
    if (!db->props) return dfail(d, AIUI_UI_ERR_FORMAT, idx, "node props but no PROPS section");
    if ((off % UI_PROP_STRIDE) != 0) return dfail(d, AIUI_UI_ERR_FORMAT, idx, "prop_off misaligned");
    if (!range_ok(off, (size_t)count * UI_PROP_STRIDE, db->props_size)) {
        return dfail(d, AIUI_UI_ERR_TRUNCATED, idx, "node props outside PROPS section");
    }
    for (i = 0; i < count; i++) {
        const uint8_t *p = db->props + off + (size_t)i * UI_PROP_STRIDE;
        uint16_t key = rd_u16(p);
        uint8_t type = p[2];
        uint32_t value = rd_u32(p + 4);
        uint32_t aux = rd_u32(p + 8);
        if (p[3] != 0 || rd_u32(p + 12) != 0) {
            return dfail(d, AIUI_UI_ERR_FORMAT, idx, "prop reserved != 0");
        }
        switch (key) {
        case PK_TEXT:
        case PK_SRC:
        case PK_OPTIONS:
            if (type != PT_STRING) return dfail(d, AIUI_UI_ERR_FORMAT, idx, "prop type != string");
            if (!db_str(db, value)) return dfail(d, AIUI_UI_ERR_STRING, idx, "prop string index");
            if (key == PK_SRC && !asset_exists(db, value)) {
                return dfail(d, AIUI_UI_ERR_ASSET, idx, "PROPS src not in ASSETS");
            }
            break;
        case PK_CHECKED:
            if (type != PT_BOOL || value > 1) return dfail(d, AIUI_UI_ERR_FORMAT, idx, "prop checked invalid");
            break;
        case PK_VALUE:
        case PK_MIN:
        case PK_MAX:
        case PK_SELECTED:
        case PK_VISIBLE_ROWS:
            if (type != PT_INT) return dfail(d, AIUI_UI_ERR_FORMAT, idx, "prop int type invalid");
            if ((key == PK_SELECTED || key == PK_VISIBLE_ROWS) && (int32_t)value < 0) {
                return dfail(d, AIUI_UI_ERR_FORMAT, idx, "prop value negative");
            }
            break;
        case PK_COLOR:
            if (type != PT_BOOL) return dfail(d, AIUI_UI_ERR_FORMAT, idx, "prop color type invalid");
            break;
        case PK_POINTS: {
            uint32_t first_x = value;
            uint32_t total;
            if (type != PT_POINTS) return dfail(d, AIUI_UI_ERR_FORMAT, idx, "prop points type invalid");
            if (!db->points) return dfail(d, AIUI_UI_ERR_FORMAT, idx, "prop points but no POINTS section");
            if (aux == 0 || aux > UI_MAX_POINTS) return dfail(d, AIUI_UI_ERR_FORMAT, idx, "points count invalid");
            total = rd_u32(db->points);
            if (aux > total) return dfail(d, AIUI_UI_ERR_FORMAT, idx, "points count > section count");
            if (first_x < 4 || (first_x % 4u) != 0) return dfail(d, AIUI_UI_ERR_FORMAT, idx, "points offset invalid");
            if (!range_ok(first_x, (size_t)aux * 4u, db->points_size)) {
                return dfail(d, AIUI_UI_ERR_TRUNCATED, idx, "points outside POINTS section");
            }
            break;
        }
        default:
            return dfail(d, AIUI_UI_ERR_FORMAT, idx, "unknown PROP key");
        }
    }
    return true;
}

static bool validate_styles(aiui_ui_db *db, uint32_t idx, aiui_ui_diag *d)
{
    const uint8_t *n = node_rec(db, idx);
    uint16_t count = nod_style_count(n);
    uint32_t off = nod_style_off(n);
    uint16_t i;

    if (count == 0) return true;
    if (!db->styles) return dfail(d, AIUI_UI_ERR_STYLE, idx, "node styles but no STYLES section");
    if ((off % UI_STYLE_STRIDE) != 0) return dfail(d, AIUI_UI_ERR_STYLE, idx, "style_off misaligned");
    if (!range_ok(off, (size_t)count * UI_STYLE_STRIDE, db->styles_size)) {
        return dfail(d, AIUI_UI_ERR_TRUNCATED, idx, "node styles outside STYLES section");
    }
    for (i = 0; i < count; i++) {
        const uint8_t *p = db->styles + off + (size_t)i * UI_STYLE_STRIDE;
        uint16_t prop = rd_u16(p);
        uint16_t part = rd_u16(p + 2);
        uint16_t state = rd_u16(p + 4);
        uint8_t type = p[6];
        uint32_t value = rd_u32(p + 8);
        if (p[7] != 0) return dfail(d, AIUI_UI_ERR_STYLE, idx, "style reserved != 0");
        if (part != (uint16_t)LV_PART_MAIN || state != (uint16_t)LV_STATE_DEFAULT) {
            return dfail(d, AIUI_UI_ERR_STYLE, idx, "style part/state unsupported in v1");
        }
        if (!style_prop_allowed(prop)) {
            return dfail(d, AIUI_UI_ERR_STYLE, idx, "style prop not exposed by 9.5.0 vocab");
        }
        if (!style_prop_type_ok(prop, type)) {
            return dfail(d, AIUI_UI_ERR_STYLE, idx, "style value type mismatch");
        }
        if (type == SV_STRING) {
            if (!db_str(db, value)) return dfail(d, AIUI_UI_ERR_STRING, idx, "style font string index");
            if (!theme_has_font(db, value)) {
                return dfail(d, AIUI_UI_ERR_STYLE, idx, "style font token not in THEME");
            }
        } else if (type == SV_OPA) {
            if (value > 255u) return dfail(d, AIUI_UI_ERR_STYLE, idx, "style opacity out of range");
        } else if (type == SV_INT && prop == (uint16_t)LV_STYLE_TEXT_ALIGN) {
            if (value > 3u) return dfail(d, AIUI_UI_ERR_STYLE, idx, "text_align out of range");
        }
    }
    return true;
}

static bool validate_node_table(aiui_ui_db *db, aiui_ui_diag *d)
{
    const ui_section *s = find_section(db, SEC_NODES);
    uint32_t i, total_styles = 0, total_props = 0, total_binds = 0, total_events = 0;

    if (!s) return dfail(d, AIUI_UI_ERR_FORMAT, 0, "missing NODES section");
    if (db->node_count == 0) return dfail(d, AIUI_UI_ERR_NODE, s->off, "no nodes");
    if (s->size % UI_NODE_STRIDE != 0) return dfail(d, AIUI_UI_ERR_NODE, s->off, "NODES size not a multiple of 72");
    if (s->size / UI_NODE_STRIDE != db->node_count) {
        return dfail(d, AIUI_UI_ERR_NODE, s->off, "NODES count != header node_count");
    }
    db->nodes = db->blob + s->off;
    db->node_screen = (uint32_t *)aiui_port_alloc((size_t)db->node_count * sizeof(uint32_t));
    if (!db->node_screen) return dfail(d, AIUI_UI_ERR_OOM, s->off, "node_screen alloc failed");
    for (i = 0; i < db->node_count; i++) db->node_screen[i] = AIUI_UI_NONE;

    for (i = 0; i < db->node_count; i++) {
        const uint8_t *n = node_rec(db, i);
        uint8_t type = nod_type(n);
        uint8_t layout = nod_layout(n);
        if (type >= NT_COUNT) return dfail(d, AIUI_UI_ERR_NODE, s->off, "unknown node type");
        if (layout > NL_COLUMN) return dfail(d, AIUI_UI_ERR_LAYOUT, s->off, "unknown node layout");
        if (nod_flags(n) & ~(NF_HIDDEN | NF_DISABLED)) {
            return dfail(d, AIUI_UI_ERR_NODE, s->off, "unknown node flags");
        }
        if (nod_align_main(n) > 5) return dfail(d, AIUI_UI_ERR_LAYOUT, s->off, "align_main invalid");
        if (nod_align_cross(n) > 3) return dfail(d, AIUI_UI_ERR_LAYOUT, s->off, "align_cross invalid");
        if (nod_w(n) < -1 || nod_h(n) < -1) return dfail(d, AIUI_UI_ERR_LAYOUT, s->off, "negative node size");
        if (!node_id_ok(db, i)) return dfail(d, AIUI_UI_ERR_STRING, s->off, "node id string");
        if (nod_reserved(n) != 0) return dfail(d, AIUI_UI_ERR_NODE, s->off, "node reserved != 0");
        if (nod_parent(n) != AIUI_UI_NONE && nod_parent(n) >= db->node_count) {
            return dfail(d, AIUI_UI_ERR_NODE, s->off, "node parent out of range");
        }
        if (nod_first(n) != AIUI_UI_NONE && nod_first(n) >= db->node_count) {
            return dfail(d, AIUI_UI_ERR_NODE, s->off, "node first_child out of range");
        }
        if (nod_next(n) != AIUI_UI_NONE && nod_next(n) >= db->node_count) {
            return dfail(d, AIUI_UI_ERR_NODE, s->off, "node next_sibling out of range");
        }
        if (!validate_props(db, i, d)) return false;
        if (!validate_styles(db, i, d)) return false;
        total_styles += nod_style_count(n);
        total_props += nod_prop_count(n);
        total_binds += nod_bind_count(n);
        total_events += nod_event_count(n);
    }
    if (total_styles && (!db->styles || db->styles_size != (size_t)total_styles * UI_STYLE_STRIDE)) {
        return dfail(d, AIUI_UI_ERR_STYLE, s->off, "STYLES size != sum(style_count)");
    }
    if (total_props && (!db->props || db->props_size != (size_t)total_props * UI_PROP_STRIDE)) {
        return dfail(d, AIUI_UI_ERR_FORMAT, s->off, "PROPS size != sum(prop_count)");
    }
    if (total_binds && (!db->binds || db->binds_size != (size_t)total_binds * UI_BIND_STRIDE)) {
        return dfail(d, AIUI_UI_ERR_FORMAT, s->off, "BINDS size != sum(bind_count)");
    }
    if (total_events && (!db->events || db->events_size != (size_t)total_events * UI_EVENT_STRIDE)) {
        return dfail(d, AIUI_UI_ERR_FORMAT, s->off, "EVENTS size != sum(event_count)");
    }
    if (!total_styles && db->styles) return dfail(d, AIUI_UI_ERR_STYLE, s->off, "STYLES present but unused");
    if (!total_binds && db->binds) return dfail(d, AIUI_UI_ERR_FORMAT, s->off, "BINDS present but unused");
    if (!total_events && db->events) return dfail(d, AIUI_UI_ERR_FORMAT, s->off, "EVENTS present but unused");
    return true;
}

static bool validate_bind_records(aiui_ui_db *db, aiui_ui_diag *d)
{
    uint32_t i;
    if (!db->binds) return true;
    if (db->binds_size % UI_BIND_STRIDE != 0) return dfail(d, AIUI_UI_ERR_FORMAT, 0, "BINDS size invalid");
    for (i = 0; i < db->binds_size / UI_BIND_STRIDE; i++) {
        const uint8_t *p = db->binds + (size_t)i * UI_BIND_STRIDE;
        uint32_t node = rd_u32(p);
        uint16_t kind = rd_u16(p + 4);
        uint32_t target = rd_u32(p + 8);
        uint32_t fmt = rd_u32(p + 12);
        uint32_t values_off = rd_u32(p + 16);
        if (node >= db->node_count) return dfail(d, AIUI_UI_ERR_FORMAT, 0, "BINDS node out of range");
        if (kind > (uint16_t)AIUI_BIND_VALUE_CMD) return dfail(d, AIUI_UI_ERR_FORMAT, 0, "BINDS kind invalid");
        if (p[7] != 0) return dfail(d, AIUI_UI_ERR_FORMAT, 0, "BINDS reserved != 0");
        if (!db_str(db, target)) return dfail(d, AIUI_UI_ERR_STRING, 0, "BINDS target string");
        if (fmt != 0 && !db_str(db, fmt)) return dfail(d, AIUI_UI_ERR_STRING, 0, "BINDS fmt string");
        if (values_off != 0) {
            if (!db->values) return dfail(d, AIUI_UI_ERR_FORMAT, 0, "BINDS values but no VALUES section");
            if (values_off < 4 || (values_off % 4u) != 0 || values_off >= db->values_size) {
                return dfail(d, AIUI_UI_ERR_FORMAT, 0, "BINDS values_off invalid");
            }
        }
        if (kind == (uint16_t)AIUI_BIND_TEXT_MAP && values_off == 0) {
            return dfail(d, AIUI_UI_ERR_FORMAT, 0, "TEXT_MAP bind without values");
        }
    }
    return true;
}

static bool validate_event_records(aiui_ui_db *db, aiui_ui_diag *d)
{
    uint32_t i;
    if (!db->events) return true;
    if (db->events_size % UI_EVENT_STRIDE != 0) return dfail(d, AIUI_UI_ERR_FORMAT, 0, "EVENTS size invalid");
    for (i = 0; i < db->events_size / UI_EVENT_STRIDE; i++) {
        const uint8_t *p = db->events + (size_t)i * UI_EVENT_STRIDE;
        uint32_t node = rd_u32(p);
        uint8_t on = p[4];
        uint8_t kind = p[5];
        uint32_t target = rd_u32(p + 8);
        if (node >= db->node_count) return dfail(d, AIUI_UI_ERR_FORMAT, 0, "EVENTS node out of range");
        if (on > EV_ON_CHECKED) return dfail(d, AIUI_UI_ERR_FORMAT, 0, "EVENTS on invalid");
        if (kind > EVK_EVENT) return dfail(d, AIUI_UI_ERR_FORMAT, 0, "EVENTS kind invalid");
        if (rd_u16(p + 6) != 0) return dfail(d, AIUI_UI_ERR_FORMAT, 0, "EVENTS reserved != 0");
        if (!db_str(db, target)) return dfail(d, AIUI_UI_ERR_STRING, 0, "EVENTS target string");
    }
    return true;
}

/* Tree consistency: parent/child/sibling links, one tree per screen, no cycles. */
static bool validate_tree(aiui_ui_db *db, aiui_ui_diag *d)
{
    uint8_t *visited;
    uint32_t *stack;
    uint32_t s, top;

    visited = (uint8_t *)aiui_port_alloc(db->node_count);
    stack = (uint32_t *)aiui_port_alloc((size_t)db->node_count * sizeof(uint32_t));
    if (!visited || !stack) {
        aiui_port_free(visited);
        aiui_port_free(stack);
        return dfail(d, AIUI_UI_ERR_OOM, 0, "tree validation alloc failed");
    }
    aiui_mem_zero(visited, db->node_count);

    for (s = 0; s < db->screen_count; s++) {
        const uint8_t *srec = db->screens + (size_t)s * UI_SCREEN_STRIDE;
        uint32_t root = rd_u32(srec + 4);
        const uint8_t *rn = node_rec(db, root);
        uint32_t widgets = 0;

        if (nod_parent(rn) != AIUI_UI_NONE) {
            aiui_port_free(visited); aiui_port_free(stack);
            return dfail(d, AIUI_UI_ERR_SCREEN, s, "screen root has a parent");
        }
        if (nod_type(rn) != NT_OBJ || nod_layout(rn) != NL_ABS) {
            aiui_port_free(visited); aiui_port_free(stack);
            return dfail(d, AIUI_UI_ERR_SCREEN, s, "screen root must be an absolute obj");
        }
        top = 0;
        stack[top++] = root;
        while (top > 0) {
            uint32_t idx = stack[--top];
            const uint8_t *n;
            uint32_t c;
            if (idx >= db->node_count) {
                aiui_port_free(visited); aiui_port_free(stack);
                return dfail(d, AIUI_UI_ERR_NODE, idx, "tree child out of range");
            }
            if (visited[idx]) {
                aiui_port_free(visited); aiui_port_free(stack);
                return dfail(d, AIUI_UI_ERR_NODE, idx, "node reachable twice / cycle");
            }
            visited[idx] = 1;
            db->node_screen[idx] = s;
            widgets++;
            if (widgets > AIUI_MAX_WIDGETS_PER_SCREEN) {
                aiui_port_free(visited); aiui_port_free(stack);
                return dfail(d, AIUI_UI_ERR_SCREEN, s, "too many widgets on one screen");
            }
            n = node_rec(db, idx);
            c = nod_first(n);
            {
                uint32_t guard = 0;
                while (c != AIUI_UI_NONE) {
                    const uint8_t *cn;
                    if (c >= db->node_count || ++guard > db->node_count) {
                        aiui_port_free(visited); aiui_port_free(stack);
                        return dfail(d, AIUI_UI_ERR_NODE, idx, "broken sibling chain");
                    }
                    cn = node_rec(db, c);
                    if (nod_parent(cn) != idx) {
                        aiui_port_free(visited); aiui_port_free(stack);
                        return dfail(d, AIUI_UI_ERR_NODE, c, "child.parent mismatch");
                    }
                    if (top >= db->node_count) {
                        aiui_port_free(visited); aiui_port_free(stack);
                        return dfail(d, AIUI_UI_ERR_NODE, c, "tree depth overflow");
                    }
                    stack[top++] = c;
                    c = nod_next(cn);
                }
            }
        }
    }
    for (uint32_t i = 0; i < db->node_count; i++) {
        if (!visited[i]) {
            aiui_port_free(visited); aiui_port_free(stack);
            return dfail(d, AIUI_UI_ERR_NODE, i, "orphan node");
        }
    }
    aiui_port_free(visited);
    aiui_port_free(stack);
    return true;
}

/* ------------------------------------------------------------ runtime tables */
static aiui_id resolve_target(uint16_t kind, const char *name, bool *ok)
{
    aiui_id id = AIUI_ID_NONE;
    *ok = true;
    switch (kind) {
    case AIUI_BIND_CLICK_CMD:
    case AIUI_BIND_VALUE_CMD:
        id = aiui_cmd_by_name(name);
        break;
    case AIUI_BIND_CLICK_EVENT:
    case AIUI_BIND_VALUE_EVENT:
        id = aiui_event_by_name(name);
        break;
    default:
        id = aiui_subject_by_name(name);
        break;
    }
    if (id == AIUI_ID_NONE) *ok = false;
    return id;
}

static uint32_t values_len_for(const aiui_ui_db *db, uint32_t off)
{
    uint32_t i, end = db->values_size;
    if (!db->values || off == 0 || off >= db->values_size) return 0;
    /* maps are contiguous and in ascending order: the next distinct offset
     * (or the end of the section) terminates this map. */
    for (i = 0; i < db->binds_size / UI_BIND_STRIDE; i++) {
        uint32_t o = rd_u32(db->binds + (size_t)i * UI_BIND_STRIDE + 16);
        if (o > off && o < end) end = o;
    }
    if (end <= off) return 0;
    return (end - off) / 4u;
}

static bool build_tables(aiui_ui_db *db, aiui_ui_diag *d)
{
    uint32_t i, bind_total = 0, lp_total = 0, vtotal = 0;
    uint32_t bi = 0, li = 0;

    for (i = 0; i < db->node_count; i++) {
        const uint8_t *n = node_rec(db, i);
        bind_total += nod_bind_count(n);
        {
            uint16_t ec = nod_event_count(n);
            uint32_t off = nod_event_off(n);
            uint16_t k;
            for (k = 0; k < ec; k++) {
                const uint8_t *p = db->events + off + (size_t)k * UI_EVENT_STRIDE;
                if (p[4] == EV_ON_LONG_PRESS) lp_total++;
                else bind_total++;
            }
        }
    }
    if (db->values) vtotal = (db->values_size - 4u) / 4u;

    db->defs = (aiui_screen_def *)aiui_port_alloc((size_t)db->screen_count * sizeof(aiui_screen_def));
    db->binds_tbl = bind_total ? (aiui_bind *)aiui_port_alloc((size_t)bind_total * sizeof(aiui_bind)) : NULL;
    db->bind_values = vtotal ? (const char **)aiui_port_alloc((size_t)vtotal * sizeof(char *)) : NULL;
    db->longpress = lp_total ? (ui_longpress *)aiui_port_alloc((size_t)lp_total * sizeof(ui_longpress)) : NULL;
    db->line_points = (lv_point_precise_t **)aiui_port_alloc((size_t)db->node_count * sizeof(lv_point_precise_t *));
    if (!db->defs || (bind_total && !db->binds_tbl) || (vtotal && !db->bind_values) ||
        (lp_total && !db->longpress) || !db->line_points) {
        return dfail(d, AIUI_UI_ERR_OOM, 0, "table alloc failed");
    }
    db->bind_count = (int)bind_total;
    db->bind_values_count = vtotal;
    aiui_mem_zero(db->line_points, (size_t)db->node_count * sizeof(lv_point_precise_t *));
    aiui_mem_zero(db->binds_tbl, (size_t)bind_total * sizeof(aiui_bind));

    for (i = 0; i < db->screen_count; i++) {
        db->defs[i].name = db_str(db, rd_u32(db->screens + (size_t)i * UI_SCREEN_STRIDE));
        db->defs[i].build = generic_build;
    }

    /* decode the flat VALUES table once */
    for (i = 0; i < vtotal; i++) {
        db->bind_values[i] = db_str(db, rd_u32(db->values + 4u + 4u * i));
        if (!db->bind_values[i]) return dfail(d, AIUI_UI_ERR_STRING, 0, "VALUES string index");
    }

    for (i = 0; i < db->node_count; i++) {
        const uint8_t *n = node_rec(db, i);
        const char *widget = db_str(db, nod_id_str(n));
        const char *screen = db->defs[db->node_screen[i]].name;
        uint16_t k;
        /* subject/component data binds */
        for (k = 0; k < nod_bind_count(n); k++) {
            const uint8_t *p = db->binds + nod_bind_off(n) + (size_t)k * UI_BIND_STRIDE;
            aiui_bind *b = &db->binds_tbl[bi++];
            uint16_t kind = rd_u16(p + 4);
            const char *target = db_str(db, rd_u32(p + 8));
            uint32_t values_off = rd_u32(p + 16);
            bool ok = true;
            b->screen = screen;
            b->widget = widget;
            b->kind = (aiui_bind_kind)kind;
            b->id = resolve_target(kind, target, &ok);
            if (!ok) return dfail(d, AIUI_UI_ERR_SCHEMA, i, "bind target not in aiui_schema");
            if (kind == (uint16_t)AIUI_BIND_TEXT_INT) {
                uint32_t fmt_idx = rd_u32(p + 12);
                b->fmt = fmt_idx ? db_str(db, fmt_idx) : "%d";
                if (!b->fmt) return dfail(d, AIUI_UI_ERR_STRING, i, "bind fmt string");
            } else {
                uint32_t fmt_idx = rd_u32(p + 12);
                b->fmt = fmt_idx ? db_str(db, fmt_idx) : NULL;
            }
            b->values = NULL;
            b->n_values = 0;
            if (kind == (uint16_t)AIUI_BIND_TEXT_MAP) {
                uint32_t len = values_len_for(db, values_off);
                if (len == 0) return dfail(d, AIUI_UI_ERR_FORMAT, i, "TEXT_MAP has no values");
                b->values = db->bind_values + (values_off - 4u) / 4u;
                b->n_values = (int)len;
            }
        }
        /* author events -> the same aiui_bind kinds lvgl_view knows, or a
         * direct LV_EVENT_LONG_PRESSED hook (not representable in aiui_bind). */
        for (k = 0; k < nod_event_count(n); k++) {
            const uint8_t *p = db->events + nod_event_off(n) + (size_t)k * UI_EVENT_STRIDE;
            uint8_t on = p[4];
            uint8_t ekind = p[5];
            const char *target = db_str(db, rd_u32(p + 8));
            aiui_id id = AIUI_ID_NONE;
            bool ok = true;
            if (on == EV_ON_LONG_PRESS) {
                id = (ekind == EVK_CMD) ? aiui_cmd_by_name(target) : aiui_event_by_name(target);
                if (id == AIUI_ID_NONE) return dfail(d, AIUI_UI_ERR_SCHEMA, i, "long_press target not in schema");
                db->longpress[li].node = i;
                db->longpress[li].kind = ekind;
                db->longpress[li].id = id;
                li++;
                continue;
            }
            {
                aiui_bind *b = &db->binds_tbl[bi++];
                uint16_t kind;
                if (on == EV_ON_CLICK) {
                    kind = (ekind == EVK_CMD) ? (uint16_t)AIUI_BIND_CLICK_CMD : (uint16_t)AIUI_BIND_CLICK_EVENT;
                } else {
                    kind = (ekind == EVK_CMD) ? (uint16_t)AIUI_BIND_VALUE_CMD : (uint16_t)AIUI_BIND_VALUE_EVENT;
                }
                b->screen = screen;
                b->widget = widget;
                b->kind = (aiui_bind_kind)kind;
                b->id = resolve_target(kind, target, &ok);
                if (!ok) return dfail(d, AIUI_UI_ERR_SCHEMA, i, "event target not in aiui_schema");
                b->fmt = NULL;
                b->values = NULL;
                b->n_values = 0;
            }
        }
    }
    db->longpress_count = (int)li;
    return true;
}

static aiui_ui_db *g_active_db;
static aiui_ui_image_resolver g_image_resolver;
static void *g_image_ctx;
static aiui_ui_font_resolver g_font_resolver;
static void *g_font_ctx;
static bool g_build_failed;
static aiui_ui_diag g_build_diag;

/* Implemented in lvgl_view.c: re-run the binding table for one screen after a
 * direct (live-console) build.  The normal screen_def build path is bound by
 * lvgl_view itself, so it must not call this. */
extern void aiui_view_apply_screen_binds(aiui_view *v, const char *screen_name);

void aiui_ui_set_resolvers(aiui_ui_image_resolver images, void *image_ctx,
                           aiui_ui_font_resolver fonts, void *font_ctx)
{
    g_image_resolver = images;
    g_image_ctx = image_ctx;
    g_font_resolver = fonts;
    g_font_ctx = font_ctx;
}

/* ---------------------------------------------------------------- lifecycle */
void aiui_ui_free(aiui_ui_db *db)
{
    if (!db) return;
    if (db->line_points) {
        uint32_t i;
        for (i = 0; i < db->node_count; i++) {
            if (db->line_points[i]) aiui_port_free(db->line_points[i]);
        }
        aiui_port_free(db->line_points);
    }
    aiui_port_free(db->defs);
    aiui_port_free(db->binds_tbl);
    aiui_port_free(db->bind_values);
    aiui_port_free(db->longpress);
    aiui_port_free(db->node_screen);
    aiui_port_free(db->blob);
    if (g_active_db == db) g_active_db = NULL;
    aiui_port_free(db);
}

static bool load_header(aiui_ui_db *db, aiui_ui_diag *d)
{
    uint32_t file_size, section_count, crc, calc, i;

    if (db->size < UI_HEADER_SIZE) return dfail(d, AIUI_UI_ERR_TRUNCATED, 0, "file smaller than header");
    if (aiui_mem_cmp(db->blob, UI_MAGIC, 8) != 0) return dfail(d, AIUI_UI_ERR_FORMAT, 0, "bad magic");
    if (rd_u16(db->blob + 8) != AIUI_UI_BIN_VERSION) {
        return dfail(d, AIUI_UI_ERR_VERSION, 8, "unsupported bin version");
    }
    if (rd_u16(db->blob + 10) != UI_HEADER_SIZE) {
        return dfail(d, AIUI_UI_ERR_FORMAT, 10, "bad header_size");
    }
    if (db->blob[12] != (uint8_t)LVGL_VERSION_MAJOR ||
        db->blob[13] != (uint8_t)LVGL_VERSION_MINOR ||
        db->blob[14] != (uint8_t)LVGL_VERSION_PATCH) {
        return dfail(d, AIUI_UI_ERR_LVGL_VERSION, 12, "bin built for another LVGL version");
    }
    if (db->blob[15] != 0) return dfail(d, AIUI_UI_ERR_FORMAT, 15, "header flags != 0");
    file_size = rd_u32(db->blob + 16);
    if (file_size != db->size) {
        return dfail(d, file_size > db->size ? AIUI_UI_ERR_TRUNCATED : AIUI_UI_ERR_FORMAT, 16,
                     "file_size mismatch");
    }
    section_count = rd_u32(db->blob + 20);
    if (section_count == 0 || section_count > UI_MAX_SECTIONS) {
        return dfail(d, AIUI_UI_ERR_FORMAT, 20, "bad section_count");
    }
    db->node_count = rd_u32(db->blob + 36);
    db->screen_count = rd_u32(db->blob + 40);
    if (db->screen_count == 0) return dfail(d, AIUI_UI_ERR_SCREEN, 40, "no screens");

    /* CRC32/IEEE over the file with the checksum field zeroed */
    crc = 0xFFFFFFFFu;
    for (i = 0; i < db->size; i++) {
        uint8_t byte = db->blob[i];
        int bit;
        if (i >= 44 && i < 48) byte = 0;
        crc ^= byte;
        for (bit = 0; bit < 8; bit++) {
            crc = (crc >> 1) ^ (0xEDB88320u & (uint32_t)(-(int32_t)(crc & 1u)));
        }
    }
    calc = crc ^ 0xFFFFFFFFu;
    if (calc != rd_u32(db->blob + 44)) {
        return dfail(d, AIUI_UI_ERR_CHECKSUM, 44, "CRC32 mismatch");
    }
    return true;
}

aiui_ui_db *aiui_ui_load(const void *blob, size_t size, aiui_ui_diag *diag)
{
    aiui_ui_db *db;
    const ui_section *strings;

    if (diag) { diag->code = 0; diag->flags = 0; diag->offset = 0; diag->message[0] = '\0'; }
    if (!blob || size == 0) {
        dfail(diag, AIUI_UI_ERR_ARGS, 0, "null ui.bin blob");
        return NULL;
    }
    if (size > 0xFFFFFFFFu) {
        dfail(diag, AIUI_UI_ERR_ARGS, 0, "ui.bin too large for 32-bit format");
        return NULL;
    }
    db = (aiui_ui_db *)aiui_port_alloc(sizeof(*db));
    if (!db) {
        dfail(diag, AIUI_UI_ERR_OOM, 0, "db alloc failed");
        return NULL;
    }
    aiui_mem_zero(db, sizeof(*db));
    db->size = (uint32_t)size;
    db->blob = (uint8_t *)aiui_port_alloc(size);
    if (!db->blob) {
        aiui_port_free(db);
        dfail(diag, AIUI_UI_ERR_OOM, 0, "blob alloc failed");
        return NULL;
    }
    aiui_mem_copy(db->blob, blob, size);

    if (!load_header(db, diag) || !parse_sections(db, diag) || !parse_strings(db, diag) ||
        !parse_theme(db, diag) || !parse_assets(db, diag) || !parse_contract(db, diag) ||
        !parse_screens(db, diag) || !parse_optional_sections(db, diag) ||
        !validate_node_table(db, diag) || !validate_bind_records(db, diag) ||
        !validate_event_records(db, diag) || !validate_tree(db, diag) ||
        !build_tables(db, diag)) {
        aiui_ui_free(db);
        return NULL;
    }
    strings = find_section(db, SEC_STRINGS);
    if (!strings) {  /* unreachable: parse_strings requires it */
        aiui_ui_free(db);
        return NULL;
    }
    return db;
}

/* ------------------------------------------------------------ introspection */
uint32_t aiui_ui_screen_count(const aiui_ui_db *db) { return db ? db->screen_count : 0; }
uint32_t aiui_ui_node_count(const aiui_ui_db *db) { return db ? db->node_count : 0; }

const char *aiui_ui_screen_name(const aiui_ui_db *db, uint32_t index)
{
    if (!db || index >= db->screen_count) return NULL;
    return db_str(db, rd_u32(db->screens + (size_t)index * UI_SCREEN_STRIDE));
}

int32_t aiui_ui_screen_index(const aiui_ui_db *db, const char *name)
{
    uint32_t i;
    if (!db || !name) return -1;
    for (i = 0; i < db->screen_count; i++) {
        const char *n = aiui_ui_screen_name(db, i);
        if (n && aiui_str_cmp(n, name) == 0) return (int32_t)i;
    }
    return -1;
}

const char *aiui_ui_node_id(const aiui_ui_db *db, uint32_t index)
{
    if (!db || index >= db->node_count) return NULL;
    return db_str(db, nod_id_str(node_rec(db, index)));
}

uint32_t aiui_ui_node_screen(const aiui_ui_db *db, uint32_t index)
{
    if (!db || index >= db->node_count || !db->node_screen) return AIUI_UI_NONE;
    return db->node_screen[index];
}

const aiui_screen_def *aiui_ui_screen_defs(const aiui_ui_db *db, int *count)
{
    if (count) *count = db ? (int)db->screen_count : 0;
    return db ? db->defs : NULL;
}

const aiui_bind *aiui_ui_binds(const aiui_ui_db *db, int *count)
{
    if (count) *count = db ? db->bind_count : 0;
    return db ? db->binds_tbl : NULL;
}

const char *aiui_ui_status_name(aiui_ui_status status)
{
    switch (status) {
    case AIUI_UI_OK: return "AIUI_UI_OK";
    case AIUI_UI_ERR_ARGS: return "AIUI_UI_ERR_ARGS";
    case AIUI_UI_ERR_FORMAT: return "AIUI_UI_ERR_FORMAT";
    case AIUI_UI_ERR_VERSION: return "AIUI_UI_ERR_VERSION";
    case AIUI_UI_ERR_LVGL_VERSION: return "AIUI_UI_ERR_LVGL_VERSION";
    case AIUI_UI_ERR_TRUNCATED: return "AIUI_UI_ERR_TRUNCATED";
    case AIUI_UI_ERR_CHECKSUM: return "AIUI_UI_ERR_CHECKSUM";
    case AIUI_UI_ERR_STRING: return "AIUI_UI_ERR_STRING";
    case AIUI_UI_ERR_NODE: return "AIUI_UI_ERR_NODE";
    case AIUI_UI_ERR_SCREEN: return "AIUI_UI_ERR_SCREEN";
    case AIUI_UI_ERR_LAYOUT: return "AIUI_UI_ERR_LAYOUT";
    case AIUI_UI_ERR_STYLE: return "AIUI_UI_ERR_STYLE";
    case AIUI_UI_ERR_SCHEMA: return "AIUI_UI_ERR_SCHEMA";
    case AIUI_UI_ERR_ASSET: return "AIUI_UI_ERR_ASSET";
    case AIUI_UI_ERR_OOM: return "AIUI_UI_ERR_OOM";
    case AIUI_UI_ERR_STATE: return "AIUI_UI_ERR_STATE";
    default: return "AIUI_UI_ERR_UNKNOWN";
    }
}

const char *aiui_ui_lvgl_version(void) { return "9.5.0"; }
uint16_t aiui_ui_bin_version(void) { return (uint16_t)AIUI_UI_BIN_VERSION; }

/* ======================================================================= */
/*                            LVGL widget build                             */
/* ======================================================================= */

typedef struct {
    aiui_ui_db *db;
    aiui_view  *view;
    lv_obj_t  **made;
    uint32_t    made_count;
    uint32_t    root_index;
    aiui_ui_status err;
    uint32_t    err_off;
    char        err_msg[AIUI_UI_DIAG_MESSAGE];
    bool        failed;
} build_ctx;

static bool bfail(build_ctx *b, aiui_ui_status st, uint32_t off, const char *msg)
{
    if (!b->failed) {
        b->failed = true;
        b->err = st;
        b->err_off = off;
        aiui_str_copy(b->err_msg, msg, sizeof(b->err_msg));
    }
    return false;
}

static const char *node_id(const build_ctx *b, uint32_t idx)
{
    return db_str(b->db, nod_id_str(node_rec(b->db, idx)));
}

static lv_obj_t *create_widget(uint8_t type, lv_obj_t *parent)
{
    switch (type) {
    case NT_OBJ: return lv_obj_create(parent);
    case NT_LABEL: return lv_label_create(parent);
    case NT_BUTTON: return lv_button_create(parent);
    case NT_IMAGE: return lv_image_create(parent);
    case NT_SLIDER: return lv_slider_create(parent);
    case NT_ARC: return lv_arc_create(parent);
    case NT_BAR: return lv_bar_create(parent);
    case NT_SWITCH: return lv_switch_create(parent);
    case NT_CHECKBOX: return lv_checkbox_create(parent);
    case NT_DROPDOWN: return lv_dropdown_create(parent);
    case NT_ROLLER: return lv_roller_create(parent);
    case NT_LED: return lv_led_create(parent);
    case NT_LINE: return lv_line_create(parent);
    default: return NULL;
    }
}

static const lv_flex_align_t FLEX_MAIN[6] = {
    LV_FLEX_ALIGN_START, LV_FLEX_ALIGN_CENTER, LV_FLEX_ALIGN_END,
    LV_FLEX_ALIGN_SPACE_BETWEEN, LV_FLEX_ALIGN_SPACE_AROUND, LV_FLEX_ALIGN_SPACE_EVENLY
};
static const lv_flex_align_t FLEX_CROSS[4] = {
    LV_FLEX_ALIGN_START, LV_FLEX_ALIGN_CENTER, LV_FLEX_ALIGN_END, LV_FLEX_ALIGN_START
};

static bool apply_layout(const build_ctx *b, uint32_t idx, lv_obj_t *obj, bool is_root)
{
    const uint8_t *n = node_rec(b->db, idx);
    uint8_t layout = nod_layout(n);
    int16_t w = nod_w(n), h = nod_h(n);

    lv_obj_remove_flag(obj, LV_OBJ_FLAG_SCROLLABLE);
    if (is_root) {
        lv_obj_set_pos(obj, 0, 0);
        if (w > 0 && h > 0) lv_obj_set_size(obj, w, h);
    } else if (layout == NL_ABS) {
        int16_t x = nod_x(n), y = nod_y(n);
        if (x >= 0 || y >= 0) lv_obj_set_pos(obj, x < 0 ? 0 : x, y < 0 ? 0 : y);
        if (w >= 0 || h >= 0) {
            lv_obj_set_size(obj, w < 0 ? LV_SIZE_CONTENT : w, h < 0 ? LV_SIZE_CONTENT : h);
        }
    } else {
        lv_flex_flow_t flow = (layout == NL_ROW) ? LV_FLEX_FLOW_ROW : LV_FLEX_FLOW_COLUMN;
        uint16_t gap = nod_gap(n);
        uint16_t prow = nod_pad_row(n), pcol = nod_pad_col(n);
        uint8_t amain = nod_align_main(n), across = nod_align_cross(n);
        if (amain > 5) amain = 0;
        if (across > 3) across = 0;
        lv_obj_set_flex_flow(obj, flow);
        lv_obj_set_flex_align(obj, FLEX_MAIN[amain], FLEX_CROSS[across], FLEX_CROSS[across]);
        if (prow == 0) prow = gap;
        if (pcol == 0) pcol = gap;
        if (prow) lv_obj_set_style_pad_row(obj, (int32_t)prow, 0);
        if (pcol) lv_obj_set_style_pad_column(obj, (int32_t)pcol, 0);
        if (w >= 0 || h >= 0) {
            lv_obj_set_size(obj, w < 0 ? LV_SIZE_CONTENT : w, h < 0 ? LV_SIZE_CONTENT : h);
        }
    }
    {
        uint16_t pt = nod_pad_top(n), pb = nod_pad_bottom(n);
        uint16_t pl = nod_pad_left(n), pr = nod_pad_right(n);
        if (pt || pb || pl || pr) {
            lv_obj_set_style_pad_top(obj, (int32_t)pt, 0);
            lv_obj_set_style_pad_bottom(obj, (int32_t)pb, 0);
            lv_obj_set_style_pad_left(obj, (int32_t)pl, 0);
            lv_obj_set_style_pad_right(obj, (int32_t)pr, 0);
        }
    }
    return true;
}

static bool resolve_font(build_ctx *b, uint32_t name_idx, lv_obj_t *obj)
{
    const char *name = theme_font_name(b->db, name_idx);
    const lv_font_t *font;
    if (!name) return bfail(b, AIUI_UI_ERR_STRING, name_idx, "font name missing");
    if (!g_font_resolver) return bfail(b, AIUI_UI_ERR_ASSET, name_idx, "font resolver not installed");
    font = g_font_resolver(g_font_ctx, name);
    if (!font) return bfail(b, AIUI_UI_ERR_ASSET, name_idx, "font resolver returned NULL");
    lv_obj_set_style_text_font(obj, font, 0);
    return true;
}

typedef struct {
    bool have_bg, have_text, have_border, have_shadow;
    bool have_bg_opa, have_text_opa, have_border_opa, have_shadow_opa, have_opa;
    uint8_t a_bg, a_text, a_border, a_shadow;
    uint8_t bg_opa, text_opa, border_opa, shadow_opa, opa;
} style_acc;

static void take_color(lv_obj_t *obj, uint16_t prop, uint32_t value, style_acc *acc)
{
    uint8_t alpha = (uint8_t)(value & 0xFFu);
    uint32_t rgb = (value >> 8) & 0xFFFFFFu;
    switch (prop) {
    case LV_STYLE_BG_COLOR:
        lv_obj_set_style_bg_color(obj, lv_color_hex(rgb), 0);
        acc->have_bg = true; acc->a_bg = alpha;
        break;
    case LV_STYLE_TEXT_COLOR:
        lv_obj_set_style_text_color(obj, lv_color_hex(rgb), 0);
        acc->have_text = true; acc->a_text = alpha;
        break;
    case LV_STYLE_BORDER_COLOR:
        lv_obj_set_style_border_color(obj, lv_color_hex(rgb), 0);
        acc->have_border = true; acc->a_border = alpha;
        break;
    case LV_STYLE_SHADOW_COLOR:
        lv_obj_set_style_shadow_color(obj, lv_color_hex(rgb), 0);
        acc->have_shadow = true; acc->a_shadow = alpha;
        break;
    default: break;
    }
}

/* Derived opacity: a token RGBA alpha and an explicit *_opa multiply, like the
 * generated C (codegen.emit_style). */
static int32_t eff_opa(uint8_t alpha, bool have_opa, uint8_t opa)
{
    if (have_opa) return (int32_t)(((uint32_t)alpha * opa) / 255u);
    return (int32_t)alpha;
}

static bool apply_styles(build_ctx *b, uint32_t idx, lv_obj_t *obj)
{
    const uint8_t *n = node_rec(b->db, idx);
    uint16_t count = nod_style_count(n);
    uint32_t off = nod_style_off(n);
    style_acc acc;
    uint16_t i;

    aiui_mem_zero(&acc, sizeof(acc));
    if (!count) return true;
    /* pass 1: colors, font, non-opacity props */
    for (i = 0; i < count; i++) {
        const uint8_t *p = b->db->styles + off + (size_t)i * UI_STYLE_STRIDE;
        uint16_t prop = rd_u16(p);
        uint8_t type = p[6];
        uint32_t value = rd_u32(p + 8);
        switch (prop) {
        case LV_STYLE_BG_COLOR:
        case LV_STYLE_TEXT_COLOR:
        case LV_STYLE_BORDER_COLOR:
        case LV_STYLE_SHADOW_COLOR:
            if (type == SV_COLOR) take_color(obj, prop, value, &acc);
            break;
        case LV_STYLE_BG_OPA: acc.have_bg_opa = true; acc.bg_opa = (uint8_t)value; break;
        case LV_STYLE_TEXT_OPA: acc.have_text_opa = true; acc.text_opa = (uint8_t)value; break;
        case LV_STYLE_BORDER_OPA: acc.have_border_opa = true; acc.border_opa = (uint8_t)value; break;
        case LV_STYLE_SHADOW_OPA: acc.have_shadow_opa = true; acc.shadow_opa = (uint8_t)value; break;
        case LV_STYLE_OPA: acc.have_opa = true; acc.opa = (uint8_t)value; break;
        case LV_STYLE_RADIUS:
            lv_obj_set_style_radius(obj, (int32_t)value, 0);
            break;
        case LV_STYLE_PAD_TOP: lv_obj_set_style_pad_top(obj, (int32_t)value, 0); break;
        case LV_STYLE_PAD_BOTTOM: lv_obj_set_style_pad_bottom(obj, (int32_t)value, 0); break;
        case LV_STYLE_PAD_LEFT: lv_obj_set_style_pad_left(obj, (int32_t)value, 0); break;
        case LV_STYLE_PAD_RIGHT: lv_obj_set_style_pad_right(obj, (int32_t)value, 0); break;
        case LV_STYLE_BORDER_WIDTH: lv_obj_set_style_border_width(obj, (int32_t)value, 0); break;
        case LV_STYLE_SHADOW_WIDTH: lv_obj_set_style_shadow_width(obj, (int32_t)value, 0); break;
        case LV_STYLE_TEXT_ALIGN:
            lv_obj_set_style_text_align(obj, (lv_text_align_t)value, 0);
            break;
        case LV_STYLE_TEXT_LETTER_SPACE:
            lv_obj_set_style_text_letter_space(obj, (int32_t)value, 0);
            break;
        case LV_STYLE_TEXT_LINE_SPACE:
            lv_obj_set_style_text_line_space(obj, (int32_t)value, 0);
            break;
        case LV_STYLE_TEXT_FONT:
            if (!resolve_font(b, value, obj)) return false;
            break;
        default:
            break;
        }
    }
    /* pass 2: opacities (explicit and/or derived from the RGBA alpha) */
    if (acc.have_bg || acc.have_bg_opa) {
        lv_obj_set_style_bg_opa(obj, eff_opa(acc.a_bg, acc.have_bg_opa, acc.bg_opa), 0);
    }
    if (acc.have_text || acc.have_text_opa) {
        lv_obj_set_style_text_opa(obj, eff_opa(acc.a_text, acc.have_text_opa, acc.text_opa), 0);
    }
    if (acc.have_border || acc.have_border_opa) {
        lv_obj_set_style_border_opa(obj, eff_opa(acc.a_border, acc.have_border_opa, acc.border_opa), 0);
    }
    if (acc.have_shadow || acc.have_shadow_opa) {
        lv_obj_set_style_shadow_opa(obj, eff_opa(acc.a_shadow, acc.have_shadow_opa, acc.shadow_opa), 0);
    }
    if (acc.have_opa) lv_obj_set_style_opa(obj, (lv_opa_t)acc.opa, 0);
    return true;
}

static char *csv_to_newlines(const char *src)
{
    size_t len = aiui_str_len(src);
    char *out = (char *)aiui_port_alloc(len + 1);
    size_t i;
    if (!out) return NULL;
    for (i = 0; i < len; i++) out[i] = (src[i] == ',') ? '\n' : src[i];
    out[len] = '\0';
    return out;
}

static bool apply_props(build_ctx *b, uint32_t idx, lv_obj_t *obj)
{
    const uint8_t *n = node_rec(b->db, idx);
    uint8_t type = nod_type(n);
    uint16_t count = nod_prop_count(n);
    uint32_t off = nod_prop_off(n);
    bool have_min = false, have_max = false, have_value = false;
    int32_t vmin = 0, vmax = 100, value = 0;
    uint16_t i;

    for (i = 0; i < count; i++) {
        const uint8_t *p = b->db->props + off + (size_t)i * UI_PROP_STRIDE;
        uint16_t key = rd_u16(p);
        if (key == PK_MIN) { have_min = true; vmin = rd_i32(p + 4); }
        else if (key == PK_MAX) { have_max = true; vmax = rd_i32(p + 4); }
        else if (key == PK_VALUE) { have_value = true; value = rd_i32(p + 4); }
    }
    if (type == NT_SLIDER || type == NT_ARC || type == NT_BAR) {
        if (have_min || have_max) {
            int32_t lo = have_min ? vmin : 0;
            int32_t hi = have_max ? vmax : 100;
            if (hi <= lo) hi = lo + 1;
            if (type == NT_SLIDER) lv_slider_set_range(obj, lo, hi);
            else if (type == NT_ARC) lv_arc_set_range(obj, lo, hi);
            else lv_bar_set_range(obj, lo, hi);
        }
        if (have_value) {
            if (type == NT_SLIDER) lv_slider_set_value(obj, value, LV_ANIM_OFF);
            else if (type == NT_ARC) lv_arc_set_value(obj, value);
            else lv_bar_set_value(obj, value, LV_ANIM_OFF);
        }
    }

    for (i = 0; i < count; i++) {
        const uint8_t *p = b->db->props + off + (size_t)i * UI_PROP_STRIDE;
        uint16_t key = rd_u16(p);
        uint32_t v = rd_u32(p + 4);
        uint32_t aux = rd_u32(p + 8);
        switch (key) {
        case PK_TEXT: {
            const char *text = db_str(b->db, v);
            if (!text) return bfail(b, AIUI_UI_ERR_STRING, idx, "text string missing");
            if (type == NT_LABEL) lv_label_set_text(obj, text);
            else if (type == NT_CHECKBOX) lv_checkbox_set_text(obj, text);
            else if (type == NT_BUTTON) {
                lv_obj_t *label = lv_obj_get_child_count(obj) > 0 ? lv_obj_get_child(obj, 0)
                                                                 : lv_label_create(obj);
                if (!label) return bfail(b, AIUI_UI_ERR_OOM, idx, "button label alloc failed");
                lv_label_set_text(label, text);
                lv_obj_center(label);
            }
            break;
        }
        case PK_SRC: {
            const char *id = db_str(b->db, v);
            const lv_image_dsc_t *dsc;
            if (!id) return bfail(b, AIUI_UI_ERR_STRING, idx, "image id missing");
            if (type != NT_IMAGE) break;
            if (!g_image_resolver) return bfail(b, AIUI_UI_ERR_ASSET, idx, "image resolver not installed");
            dsc = g_image_resolver(g_image_ctx, id);
            if (!dsc) return bfail(b, AIUI_UI_ERR_ASSET, idx, "image resolver returned NULL");
            lv_image_set_src(obj, dsc);
            lv_image_set_inner_align(obj, LV_IMAGE_ALIGN_CONTAIN);
            break;
        }
        case PK_CHECKED:
            if (type == NT_SWITCH || type == NT_CHECKBOX) {
                if (v) lv_obj_add_state(obj, LV_STATE_CHECKED);
                else lv_obj_remove_state(obj, LV_STATE_CHECKED);
            }
            break;
        case PK_VALUE:
        case PK_MIN:
        case PK_MAX:
            break;  /* applied above */
        case PK_OPTIONS: {
            const char *options = db_str(b->db, v);
            char *nl;
            if (!options) return bfail(b, AIUI_UI_ERR_STRING, idx, "options string missing");
            if (type != NT_DROPDOWN && type != NT_ROLLER) break;
            nl = csv_to_newlines(options);
            if (!nl) return bfail(b, AIUI_UI_ERR_OOM, idx, "options alloc failed");
            if (type == NT_DROPDOWN) lv_dropdown_set_options(obj, nl);
            else lv_roller_set_options(obj, nl, LV_ROLLER_MODE_NORMAL);
            aiui_port_free(nl);
            break;
        }
        case PK_SELECTED:
            if (type == NT_DROPDOWN) lv_dropdown_set_selected(obj, v);
            else if (type == NT_ROLLER) lv_roller_set_selected(obj, v, LV_ANIM_OFF);
            break;
        case PK_VISIBLE_ROWS:
            if (type == NT_ROLLER && v > 0) lv_roller_set_visible_row_count(obj, v);
            break;
        case PK_COLOR: {
            uint32_t rgb = (v >> 8) & 0xFFFFFFu;
            if (type == NT_LED) lv_led_set_color(obj, lv_color_hex(rgb));
            break;
        }
        case PK_POINTS: {
            lv_point_precise_t *pts;
            uint32_t k;
            if (type != NT_LINE) break;
            if (!b->db->points) return bfail(b, AIUI_UI_ERR_FORMAT, idx, "points section missing");
            if (b->db->line_points[idx]) {
                pts = b->db->line_points[idx];
            } else {
                pts = (lv_point_precise_t *)aiui_port_alloc((size_t)aux * sizeof(lv_point_precise_t));
                if (!pts) return bfail(b, AIUI_UI_ERR_OOM, idx, "line points alloc failed");
                b->db->line_points[idx] = pts;
            }
            for (k = 0; k < aux; k++) {
                pts[k].x = rd_i16(b->db->points + v + (size_t)k * 4u);
                pts[k].y = rd_i16(b->db->points + v + (size_t)k * 4u + 2u);
            }
            lv_line_set_points(obj, pts, aux);
            break;
        }
        default:
            break;
        }
    }
    return true;
}

static void apply_flags(const uint8_t *n, lv_obj_t *obj)
{
    uint16_t flags = nod_flags(n);
    if (flags & NF_HIDDEN) lv_obj_add_flag(obj, LV_OBJ_FLAG_HIDDEN);
    if (flags & NF_DISABLED) lv_obj_add_state(obj, LV_STATE_DISABLED);
}

static bool build_node(build_ctx *b, uint32_t idx, lv_obj_t *parent, bool is_root)
{
    const uint8_t *n = node_rec(b->db, idx);
    lv_obj_t *obj;
    uint32_t child;

    if (idx >= b->made_count) return bfail(b, AIUI_UI_ERR_NODE, idx, "node index out of range");
    if (is_root) {
        obj = parent;
    } else {
        obj = create_widget(nod_type(n), parent);
        if (!obj) return bfail(b, AIUI_UI_ERR_OOM, idx, "widget create failed");
    }
    b->made[idx] = obj;
    if (!apply_layout(b, idx, obj, is_root) ||
        !apply_styles(b, idx, obj) ||
        !apply_props(b, idx, obj)) {
        return false;
    }
    if (nod_type(n) == NT_ARC) {
        lv_arc_set_bg_angles(obj, 0, 360);
        lv_arc_set_rotation(obj, 270);
    }
    apply_flags(n, obj);
    if (b->view) aiui_view_add(b->view, node_id(b, idx), obj);
    for (child = nod_first(n); child != AIUI_UI_NONE; child = nod_next(node_rec(b->db, child))) {
        if (!build_node(b, child, obj, false)) return false;
    }
    return true;
}

static void on_long_press_cb(lv_event_t *e)
{
    uintptr_t v = (uintptr_t)lv_event_get_user_data(e);
    aiui_id id = (aiui_id)(v >> 1);
    if (v & 1u) aiui_post_event(id, 0);
    else aiui_post_cmd(id, 0);
}

static void wire_longpress(build_ctx *b)
{
    int i;
    for (i = 0; i < b->db->longpress_count; i++) {
        const ui_longpress *lp = &b->db->longpress[i];
        if (lp->node >= b->db->node_count) continue;
        if (!b->made[lp->node]) continue;
        lv_obj_add_event_cb(b->made[lp->node], on_long_press_cb, LV_EVENT_LONG_PRESSED,
                            (void *)(uintptr_t)(((uintptr_t)lp->id << 1) | (lp->kind == EVK_EVENT ? 1u : 0u)));
    }
}

static void fill_diag_from_build(aiui_ui_diag *diag, const build_ctx *b)
{
    if (!diag) return;
    diag->code = (uint16_t)b->err;
    diag->flags = 0;
    diag->offset = b->err_off;
    aiui_str_copy(diag->message, b->err_msg, sizeof(diag->message));
}

static lv_obj_t *build_tree(aiui_ui_db *db, aiui_view *view, uint32_t index,
                            lv_obj_t *parent, aiui_ui_diag *diag)
{
    build_ctx b;
    const uint8_t *srec;
    uint32_t root;
    uint32_t i;

    if (diag) { diag->code = 0; diag->flags = 0; diag->offset = 0; diag->message[0] = '\0'; }
    if (!db || !parent || index >= db->screen_count || db->node_count == 0) {
        diag_set(diag, AIUI_UI_ERR_ARGS, index, "invalid build args");
        return NULL;
    }
    aiui_mem_zero(&b, sizeof(b));
    b.db = db;
    b.view = view;
    b.made = (lv_obj_t **)aiui_port_alloc((size_t)db->node_count * sizeof(lv_obj_t *));
    if (!b.made) {
        diag_set(diag, AIUI_UI_ERR_OOM, 0, "build alloc failed");
        return NULL;
    }
    aiui_mem_zero(b.made, (size_t)db->node_count * sizeof(lv_obj_t *));
    b.made_count = db->node_count;
    srec = db->screens + (size_t)index * UI_SCREEN_STRIDE;
    b.root_index = rd_u32(srec + 4);
    root = b.root_index;
    g_active_db = db;
    if (!build_node(&b, root, parent, true)) {
        /* no half-built screen: drop every object we created under parent */
        for (i = 0; i < db->node_count; i++) {
            lv_obj_t *o = b.made[i];
            if (o && o != parent && lv_obj_is_valid(o) && lv_obj_get_parent(o) == parent) {
                lv_obj_delete(o);
            }
        }
        fill_diag_from_build(diag, &b);
        aiui_port_free(b.made);
        return NULL;
    }
    wire_longpress(&b);
    aiui_port_free(b.made);
    return parent;
}

/* screen_def build callback: lvgl_view set cur_screen before calling us. */
static void generic_build(aiui_view *v)
{
    aiui_ui_diag diag;
    int idx = aiui_view_screen_index(v);
    lv_obj_t *root = aiui_view_root(v);
    g_build_failed = false;
    if (!g_active_db || !root || idx < 0) {
        g_build_failed = true;
        diag_set(&g_build_diag, AIUI_UI_ERR_STATE, 0, "no active ui db / screen index");
        if (root) lv_obj_clean(root);
        return;
    }
    if (!build_tree(g_active_db, v, (uint32_t)idx, root, &diag)) {
        g_build_failed = true;
        g_build_diag = diag;
        lv_obj_clean(root);
    }
}

aiui_view *aiui_ui_view_create(const aiui_ui_db *db, lv_display_t *display,
                               lv_obj_t *viewport, aiui_ui_diag *diag)
{
    aiui_view_cfg cfg;
    aiui_view *v;
    const uint8_t *rn;
    int width = 480, height = 480;

    if (diag) { diag->code = 0; diag->flags = 0; diag->offset = 0; diag->message[0] = '\0'; }
    if (!db || db->screen_count == 0 || !db->defs) {
        diag_set(diag, AIUI_UI_ERR_ARGS, 0, "invalid db for view_create");
        return NULL;
    }
    rn = node_rec(db, rd_u32(db->screens + 4));
    if (nod_w(rn) > 0 && nod_h(rn) > 0) {
        width = nod_w(rn);
        height = nod_h(rn);
    }
    /* the generic build callback resolves the db via g_active_db */
    g_active_db = (aiui_ui_db *)db;
    aiui_mem_zero(&cfg, sizeof(cfg));
    cfg.width = width;
    cfg.height = height;
    cfg.screens = db->defs;
    cfg.n_screens = (int)db->screen_count;
    cfg.binds = db->binds_tbl;
    cfg.n_binds = db->bind_count;
    cfg.screen_subject = aiui_subject_by_name("SCREEN");
    cfg.screen_ready_event = aiui_event_by_name("SCREEN_READY");
    cfg.display = display;
    cfg.viewport = viewport;
    g_build_failed = false;
    v = aiui_view_create(&cfg);
    if (!v) {
        diag_set(diag, AIUI_UI_ERR_OOM, 0, "aiui_view_create failed");
        return NULL;
    }
    if (g_build_failed) {
        aiui_view_destroy(v);
        if (diag) *diag = g_build_diag;
        return NULL;
    }
    return v;
}

lv_obj_t *aiui_ui_build_screen(aiui_ui_db *db, aiui_view *view, uint32_t index,
                               lv_obj_t *parent, aiui_ui_diag *diag)
{
    lv_obj_t *root;
    if (!db || !view) {
        diag_set(diag, AIUI_UI_ERR_ARGS, index, "invalid build_screen args");
        return NULL;
    }
    if (parent == NULL) parent = aiui_view_root(view);
    root = build_tree(db, view, index, parent, diag);
    if (!root) return NULL;
    /* direct build path: lvgl_view never sees this screen build, so bind here */
    aiui_view_apply_screen_binds(view, db->defs[index].name);
    return root;
}

bool aiui_ui_reload(aiui_ui_db **db, const void *blob, size_t size, aiui_ui_diag *diag)
{
    aiui_ui_db *next;
    if (!db) {
        dfail(diag, AIUI_UI_ERR_ARGS, 0, "null db pointer");
        return false;
    }
    next = aiui_ui_load(blob, size, diag);
    if (!next) return false;
    if (*db) {
        bool was_active = (g_active_db == *db);
        aiui_ui_free(*db);
        if (was_active) g_active_db = next;
    }
    *db = next;
    return true;
}
