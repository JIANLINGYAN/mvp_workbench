#ifndef AIUI_UI_DATA_H
#define AIUI_UI_DATA_H

/*
 * Runtime UI data loader (AIUI-UI-BIN v1).
 *
 * The UI is data, not generated C: the host compiler turns design *.ui.xml files into
 * ui.bin, and this loader builds the same LVGL widget tree on the desktop sim
 * and on the device.  Contract names are resolved through aiui_schema(); image
 * and font payloads are supplied by the generated asset/font tables through the
 * resolver callbacks below.
 *
 * Pinned to LVGL 9.5.0 (see middleware/docs/UI-BIN.md and lvgl95_vocab.json).
 *
 * Threading: all functions must be called from the LVGL/UI task, like the rest
 * of lvgl_view.  One active db/view per process (same limitation as lvgl_view).
 */

#include "aiui/bus.h"
#include "aiui/lvgl_view.h"
#include "aiui/schema.h"
#include "aiui/types.h"
#include "lvgl.h"

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

#define AIUI_UI_BIN_VERSION 1u
#define AIUI_UI_LVGL_MAJOR 9u
#define AIUI_UI_LVGL_MINOR 5u
#define AIUI_UI_LVGL_PATCH 0u
#define AIUI_UI_NONE 0xFFFFFFFFu
#define AIUI_UI_DIAG_MESSAGE 160u

typedef struct aiui_ui_db aiui_ui_db;

typedef enum {
    AIUI_UI_OK = 0,
    AIUI_UI_ERR_ARGS = 1,          /* null/oversized input */
    AIUI_UI_ERR_FORMAT = 2,        /* magic/header/segment table */
    AIUI_UI_ERR_VERSION = 3,       /* bin format version mismatch */
    AIUI_UI_ERR_LVGL_VERSION = 4,  /* bin built for another LVGL version */
    AIUI_UI_ERR_TRUNCATED = 5,     /* offset/size outside the file */
    AIUI_UI_ERR_CHECKSUM = 6,      /* CRC32 mismatch */
    AIUI_UI_ERR_STRING = 7,        /* string index out of range */
    AIUI_UI_ERR_NODE = 8,          /* node tree/type/range invalid */
    AIUI_UI_ERR_SCREEN = 9,        /* screen table/root invalid */
    AIUI_UI_ERR_LAYOUT = 10,       /* layout/align/grid invalid */
    AIUI_UI_ERR_STYLE = 11,        /* style prop not 9.5.0/exposed */
    AIUI_UI_ERR_SCHEMA = 12,       /* contract name not in aiui_schema() */
    AIUI_UI_ERR_ASSET = 13,        /* resolver missing/unknown id */
    AIUI_UI_ERR_OOM = 14,          /* aiui_port_alloc failed */
    AIUI_UI_ERR_STATE = 15,        /* bad call order / no active view */
} aiui_ui_status;

typedef struct {
    uint16_t code;      /* aiui_ui_status */
    uint16_t flags;     /* reserved, 0 */
    uint32_t offset;    /* byte offset in ui.bin, 0 if unknown */
    char     message[AIUI_UI_DIAG_MESSAGE];
} aiui_ui_diag;

/* Resolve an image asset id to an LVGL image descriptor (generated tables). */
typedef const lv_image_dsc_t *(*aiui_ui_image_resolver)(void *ctx, const char *id);
/* Resolve a theme font name to an LVGL font (generated tables). */
typedef const lv_font_t *(*aiui_ui_font_resolver)(void *ctx, const char *name);

/* Install asset/font resolvers.  Call before aiui_ui_view_create().  Passing NULL
 * clears a resolver; only assets/fonts actually referenced by the UI are needed. */
void aiui_ui_set_resolvers(aiui_ui_image_resolver images, void *image_ctx,
                           aiui_ui_font_resolver fonts, void *font_ctx);

/* Parse + validate a ui.bin.  Does not touch LVGL.  Returns NULL on error and
 * fills diag (diag may be NULL).  The returned db owns its copies/allocations
 * and must be released with aiui_ui_free(). */
aiui_ui_db *aiui_ui_load(const void *blob, size_t size, aiui_ui_diag *diag);

/* Release a db.  The active view must be destroyed first (or reload used). */
void aiui_ui_free(aiui_ui_db *db);

/* Human-readable error code, e.g. "AIUI_UI_ERR_CHECKSUM". */
const char *aiui_ui_status_name(aiui_ui_status status);

/* Pinned versions, e.g. "9.5.0" / "1". */
const char *aiui_ui_lvgl_version(void);
uint16_t aiui_ui_bin_version(void);

/* ---- introspection (for tests, inspector and the live console) ---------- */

uint32_t aiui_ui_screen_count(const aiui_ui_db *db);
const char *aiui_ui_screen_name(const aiui_ui_db *db, uint32_t index);
int32_t aiui_ui_screen_index(const aiui_ui_db *db, const char *name);

uint32_t aiui_ui_node_count(const aiui_ui_db *db);
const char *aiui_ui_node_id(const aiui_ui_db *db, uint32_t index);
uint32_t aiui_ui_node_screen(const aiui_ui_db *db, uint32_t index);

/* Screen definitions + binding table for aiui_view_cfg.  Pointers are owned by
 * db and stay valid until aiui_ui_free().  The generic build callback needs the
 * screen index; aiui_view sets cur_screen before invoking build (see
 * middleware/docs/UI-BIN.md §18 / lvgl_view build_screen). */
const aiui_screen_def *aiui_ui_screen_defs(const aiui_ui_db *db, int *count);
const aiui_bind *aiui_ui_binds(const aiui_ui_db *db, int *count);

/* Create the aiui_view for this db (screens, binds, screen subject/ready event).
 * The db must stay alive for the lifetime of the view. */
aiui_view *aiui_ui_view_create(const aiui_ui_db *db, lv_display_t *display,
                               lv_obj_t *viewport, aiui_ui_diag *diag);

/* Build one screen under ``parent`` and register the widgets with ``view``.
 * Used by the live console for hot reload of the active screen. */
lv_obj_t *aiui_ui_build_screen(aiui_ui_db *db, aiui_view *view, uint32_t index,
                               lv_obj_t *parent, aiui_ui_diag *diag);

/* Hot-swap the UI data.  On success the old db is released, *db is replaced and
 * the caller must rebuild the active screen (subjects/schema are untouched).
 * On failure the old db stays active and nothing is rebuilt. */
bool aiui_ui_reload(aiui_ui_db **db, const void *blob, size_t size, aiui_ui_diag *diag);

#ifdef __cplusplus
}
#endif

#endif /* AIUI_UI_DATA_H */
