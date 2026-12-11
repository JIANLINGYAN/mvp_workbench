/*
 * LVGL 适配层 v2（中文阅读版）：同一时刻只存在当前屏。
 *
 * RAM 模型（这是 v2 的核心）：
 *   - 只保留 1 个屏幕对象；切屏时先建新屏、加载后再删旧屏；
 *   - lv_subject 只为"绑定表真正引用到"的字段惰性创建，切屏不丢；
 *   - 控件名只存指针（必须是静态字符串），不复制 32 字节；
 *   - 字符串 subject 默认用 pointer 模式（零拷贝零 RAM），
 *     只有契约里 storage="ram" 的才分配两块 AIUI_STR_LEN 缓冲。
 *
 * 一个进程只支持一个视图（LVGL 回调需要 g_view）；所有 lv_* 调用都在
 * pump 的调用线程（UI 线程）。
 */

/* Optional LVGL adapter (v2: one screen alive at a time).
 *
 * Contract in, widgets out. The page owns its widgets and registers them by
 * name; the binding table maps a subject to a widget property (or a widget
 * event to a command). Nothing here knows about the application.
 *
 * RAM model:
 *   - at most one screen object exists; switching builds the new one and then
 *     deletes the old one;
 *   - a lv_subject_t is created only for a subject that a binding actually
 *     references, and only once (subjects survive screen changes);
 *   - widget names are stored as pointers; they must be string literals or
 *     otherwise static (the page's bind table already references literals);
 *   - string subjects with str_ram==0 use a pointer subject (zero copy);
 *     only str_ram==1 subjects get two AIUI_STR_LEN buffers.
 */
#include "aiui/lvgl_view.h"

#include "aiui/port.h"
#include "aiui/schema.h"
#include "aiui_util.h"

typedef struct {
    const char *name;   /* borrowed; must outlive the screen */
    lv_obj_t   *obj;
} widget_slot;

typedef struct {
    aiui_id      id;
    lv_subject_t *subj;
} subject_slot;

typedef struct {
    const char    *screen;
    const char    *widget;
    aiui_id        subject;
    aiui_format_cb cb;
    void          *user;
} fmt_req;

struct aiui_view {
    lv_display_t   *disp;
    uint8_t        *draw_buf;

    const aiui_screen_def *defs;
    int             n_screens;
    lv_obj_t       *root;          /* 当前屏；NULL = 还没建 */

    const aiui_bind *binds;
    int             n_binds;

    widget_slot     widgets[AIUI_MAX_WIDGETS_PER_SCREEN];
    int             n_widgets;

    subject_slot    subjects[AIUI_MAX_BOUND_SUBJECTS];
    int             n_subjects;

    char          (*ram_buf)[AIUI_STR_LEN];
    char          (*ram_prev)[AIUI_STR_LEN];
    int             n_ram_strings;

    fmt_req         fmts[AIUI_MAX_FMT_BINDINGS];
    int             n_fmts;

    aiui_id         screen_subject;
    int             cur_screen;
    bool            owns_display;
};

/* One display per process: the LVGL callbacks below need the view, and a
 * device has a single UI. Documented in README.md. */
static aiui_view *g_view;

static bool build_screen(aiui_view *v, int idx);
static void apply_binds(aiui_view *v, const char *screen_name);
static void apply_fmt_bindings(aiui_view *v, const char *screen_name);

/* 分配并清零（不依赖 calloc，有些嵌入式 libc 没有）。 */
static void *zalloc(size_t n)
{
    void *p = aiui_port_alloc(n);
    if (p) aiui_mem_zero(p, n);
    return p;
}

/* headless display 的 flush：什么都不画，只告诉 LVGL 这帧完成。
 * 真正的像素由 lv_snapshot_take 另外渲染。 */
static void flush_cb(lv_display_t *d, const lv_area_t *area, uint8_t *px)
{
    (void)area;
    (void)px;
    lv_display_flush_ready(d);
}

/* 在当前屏的控件注册表里按名字找控件（名字是指针比较内容）。 */
static lv_obj_t *find_obj(aiui_view *v, const char *name)
{
    for (int i = 0; i < v->n_widgets; i++) {
        if (aiui_str_cmp(v->widgets[i].name, name) == 0) return v->widgets[i].obj;
    }
    return NULL;
}

/* ------------------------------------------------------------- callbacks */

/* 点击 -> 发命令。命令 id 通过 user_data 传入。 */
static void on_click_cmd(lv_event_t *e)
{
    aiui_id id = (aiui_id)(uintptr_t)lv_event_get_user_data(e);
    aiui_post_cmd(id, 0);
}

/* 值变化 -> 发事件（带当前值）。支持滑条/弧/进度条。 */
static void on_value_event(lv_event_t *e)
{
    aiui_view *v = g_view;
    if (!v || v->root == NULL) return;
    lv_obj_t *obj = lv_event_get_target(e);
    aiui_id id = (aiui_id)(uintptr_t)lv_event_get_user_data(e);
    int32_t value = 0;
    if (lv_obj_check_type(obj, &lv_slider_class)) value = lv_slider_get_value(obj);
    else if (lv_obj_check_type(obj, &lv_arc_class)) value = lv_arc_get_value(obj);
    else if (lv_obj_check_type(obj, &lv_bar_class)) value = lv_bar_get_value(obj);
    aiui_post_event(id, value);
}

/* LVGL 9.3 has no lv_bar_bind_value(); a one-line observer is equivalent. */
/* LVGL 9.3 没有 lv_bar_bind_value，用两行观察者等价实现。 */
static void on_bar_value(lv_observer_t *obs, lv_subject_t *subject)
{
    lv_obj_t *obj = lv_observer_get_target_obj(obs);
    if (obj) lv_bar_set_value(obj, lv_subject_get_int(subject), LV_ANIM_OFF);
}

/* 整数 -> 文本映射（如 units 0/1 -> km/h/mph）。映射表由页面提供。 */
static void on_text_map(lv_observer_t *obs, lv_subject_t *subject)
{
    const aiui_bind *b = lv_observer_get_user_data(obs);
    lv_obj_t *obj = lv_observer_get_target_obj(obs);
    int32_t v = lv_subject_get_int(subject);
    if (!obj || !b) return;
    if (v >= 0 && v < b->n_values) lv_label_set_text(obj, b->values[v]);
}

/* 页面自定义格式化的跳板：转给页面注册的回调。 */
static void on_int_format(lv_observer_t *obs, lv_subject_t *subject)
{
    fmt_req *e = lv_observer_get_user_data(obs);
    lv_obj_t *obj = lv_observer_get_target_obj(obs);
    if (e && e->cb) e->cb(obj, lv_subject_get_int(subject), e->user);
}

/* subject 为 0 时隐藏、非 0 时显示（焦点框这类）。 */
static void on_hidden_if_zero(lv_observer_t *obs, lv_subject_t *subject)
{
    lv_obj_t *obj = lv_observer_get_target_obj(obs);
    if (!obj) return;
    if (lv_subject_get_int(subject)) lv_obj_remove_flag(obj, LV_OBJ_FLAG_HIDDEN);
    else lv_obj_add_flag(obj, LV_OBJ_FLAG_HIDDEN);
}

/* screen subject 变化时切屏：
 * 先建新屏并加载，再删除旧屏（LVGL 不能没有活动屏幕）。 */
static void on_screen_changed(lv_observer_t *obs, lv_subject_t *subject)
{
    aiui_view *v = lv_observer_get_user_data(obs);
    if (!v) return;
    int idx = lv_subject_get_int(subject);
    if (idx < 0) idx = 0;
    if (idx >= v->n_screens) idx = v->n_screens - 1;

    if (v->root && idx == v->cur_screen) return;

    lv_obj_t *old = v->root;
    v->root = NULL;
    if (!build_screen(v, idx)) return;
    v->cur_screen = idx;
    /* 先加载新屏，再删旧屏：LVGL 不能没有活动屏幕。 */
    if (old) lv_obj_delete(old);
}

/* 建一屏：创建根对象 -> 页面 build -> 应用这一屏的绑定 -> 加载。 */
/* 建一屏：创建根对象 -> 页面 build -> 应用绑定 -> 加载。 */
static bool build_screen(aiui_view *v, int idx)
{
    v->n_widgets = 0;
    v->root = lv_obj_create(NULL);
    if (!v->root) return false;
    lv_obj_remove_flag(v->root, LV_OBJ_FLAG_SCROLLABLE);
    if (v->defs[idx].build) v->defs[idx].build(v);
    apply_binds(v, v->defs[idx].name);
    apply_fmt_bindings(v, v->defs[idx].name);
    lv_screen_load(v->root);
    return true;
}

/* --------------------------------------------------------------- subjects */

/*
 * 按需创建 subject：只有被绑定表引用到的字段才会分配 lv_subject_t。
 * 同一个 id 只建一次，之后跨屏幕复用（切屏不丢状态）。
 */
/* 按需创建 subject（只有被绑定到的字段才有 lv_subject）：
 *   - int/bool -> 整数 subject
 *   - 字符串 storage=ram -> 分配两块缓冲 + copy_string 模式
 *   - 字符串 storage=flash -> pointer 模式，零拷贝 */
static lv_subject_t *get_subject(aiui_view *v, aiui_id id)
{
    const aiui_schema_t *s = aiui_schema();
    if (id >= s->n_subjects) return NULL;

    for (int i = 0; i < v->n_subjects; i++) {
        if (v->subjects[i].id == id) return v->subjects[i].subj;
    }
    if (v->n_subjects >= AIUI_MAX_BOUND_SUBJECTS) {
        aiui_port_log("aiui: too many bound subjects\n");
        return NULL;
    }

    const aiui_subject_desc *d = &s->subjects[id];
    lv_subject_t *subj = aiui_port_alloc(sizeof(*subj));
    if (!subj) return NULL;

    if (d->type == AIUI_VAL_STR) {
        if (d->str_ram) {
            if (v->n_ram_strings >= AIUI_MAX_RAM_STRINGS) {
                aiui_port_free(subj);
                aiui_port_log("aiui: too many RAM string subjects\n");
                return NULL;
            }
            if (!v->ram_buf) {
                v->ram_buf = zalloc((size_t)AIUI_MAX_RAM_STRINGS * AIUI_STR_LEN);
                v->ram_prev = zalloc((size_t)AIUI_MAX_RAM_STRINGS * AIUI_STR_LEN);
                if (!v->ram_buf || !v->ram_prev) {
                    aiui_port_free(v->ram_buf);
                    aiui_port_free(v->ram_prev);
                    v->ram_buf = v->ram_prev = NULL;
                    aiui_port_free(subj);
                    return NULL;
                }
            }
            int slot = v->n_ram_strings++;
            lv_subject_init_string(subj, v->ram_buf[slot], v->ram_prev[slot],
                                   AIUI_STR_LEN, d->init_s ? d->init_s : "");
        } else {
            /* flash/静态字符串：零拷贝，指针必须稳定 */
            lv_subject_init_pointer(subj, (void *)(d->init_s ? d->init_s : ""));
        }
    } else {
        lv_subject_init_int(subj, d->init_i);
    }

    v->subjects[v->n_subjects].id = id;
    v->subjects[v->n_subjects].subj = subj;
    v->n_subjects++;
    return subj;
}

/* 在当前已创建的 subject 表里查找。 */
static lv_subject_t *find_subject(aiui_view *v, aiui_id id)
{
    for (int i = 0; i < v->n_subjects; i++) {
        if (v->subjects[i].id == id) return v->subjects[i].subj;
    }
    return NULL;
}

/* --------------------------------------------------------------- bindings */

/* 把属于这一屏的绑定落到 LVGL 上。
 * 找不到控件只记日志不中断（页面少注册一个控件不该让 UI 起不来）。 */
static void apply_binds(aiui_view *v, const char *screen_name)
{
    for (int i = 0; i < v->n_binds; i++) {
        const aiui_bind *b = &v->binds[i];
        if (b->screen && b->screen[0] &&
            aiui_str_cmp(b->screen, screen_name) != 0) {
            continue;
        }
        lv_obj_t *obj = find_obj(v, b->widget);
        if (!obj) {
            aiui_port_log("aiui: bind target not found\n");
            continue;
        }

        switch (b->kind) {
        case AIUI_BIND_TEXT:
        case AIUI_BIND_TEXT_INT:
        case AIUI_BIND_TEXT_MAP:
        case AIUI_BIND_SLIDER:
        case AIUI_BIND_ARC:
        case AIUI_BIND_BAR:
        case AIUI_BIND_HIDDEN_IF_ZERO: {
            lv_subject_t *subj = get_subject(v, b->id);
            if (!subj) continue;
            switch (b->kind) {
            case AIUI_BIND_TEXT:      lv_label_bind_text(obj, subj, b->fmt); break;
            case AIUI_BIND_TEXT_INT:  lv_label_bind_text(obj, subj, b->fmt ? b->fmt : "%d"); break;
            case AIUI_BIND_TEXT_MAP:
                lv_subject_add_observer_obj(subj, on_text_map, obj, (void *)b);
                break;
            case AIUI_BIND_SLIDER:     lv_slider_bind_value(obj, subj); break;
            case AIUI_BIND_ARC:        lv_arc_bind_value(obj, subj); break;
            case AIUI_BIND_BAR:
                lv_subject_add_observer_obj(subj, on_bar_value, obj, NULL);
                break;
            case AIUI_BIND_HIDDEN_IF_ZERO:
                lv_subject_add_observer_obj(subj, on_hidden_if_zero, obj, NULL);
                break;
            default: break;
            }
            break;
        }
        case AIUI_BIND_CLICK_CMD:
            lv_obj_add_event_cb(obj, on_click_cmd, LV_EVENT_CLICKED,
                                (void *)(uintptr_t)b->id);
            break;
        case AIUI_BIND_VALUE_EVENT:
            lv_obj_add_event_cb(obj, on_value_event, LV_EVENT_VALUE_CHANGED,
                                (void *)(uintptr_t)b->id);
            break;
        }
    }
}

/* ----------------------------------------------------------------- create */

/* 创建视图：显示（外部给或自建 headless）-> 订阅 screen subject -> 显示第 0 屏。
 * screen subject 的观察者会在订阅时立即回调一次，所以首屏一定会被构建。 */
aiui_view *aiui_view_create(const aiui_view_cfg *cfg)
{
    if (!cfg || cfg->n_screens <= 0) return NULL;

    aiui_view *v = zalloc(sizeof(*v));
    if (!v) return NULL;
    v->defs = cfg->screens;
    v->n_screens = cfg->n_screens;
    v->binds = cfg->binds;
    v->n_binds = cfg->n_binds;
    v->screen_subject = cfg->screen_subject;
    v->cur_screen = -1;
    g_view = v;

    if (cfg->display) {
        v->disp = cfg->display;
        v->owns_display = false;
    } else {
        lv_init();
        v->disp = lv_display_create(cfg->width, cfg->height);
        size_t bytes = (size_t)cfg->width * (size_t)cfg->height * 4u;
        v->draw_buf = aiui_port_alloc(bytes);
        if (!v->draw_buf) {
            aiui_view_destroy(v);
            return NULL;
        }
        lv_display_set_buffers(v->disp, v->draw_buf, NULL, (uint32_t)bytes,
                               LV_DISPLAY_RENDER_MODE_PARTIAL);
        lv_display_set_flush_cb(v->disp, flush_cb);
        v->owns_display = true;
    }

    lv_subject_t *screen_subj = get_subject(v, v->screen_subject);
    if (screen_subj) {
        lv_subject_add_observer(screen_subj, on_screen_changed, v);
    }
    aiui_view_set_screen(v, 0);
    return v;
}

/* 释放 subject、字符串缓冲、draw buffer、结构体。
 * 控件本身归 LVGL 管，这里不逐个删除。 */
void aiui_view_destroy(aiui_view *v)
{
    if (!v) return;
    if (g_view == v) g_view = NULL;
    for (int i = 0; i < v->n_subjects; i++) aiui_port_free(v->subjects[i].subj);
    aiui_port_free(v->ram_buf);
    aiui_port_free(v->ram_prev);
    aiui_port_free(v->draw_buf);
    aiui_port_free(v);
}

/* ------------------------------------------------------------ page helpers */

/* 当前正在构建的屏幕根对象。 */
lv_obj_t *aiui_view_root(aiui_view *v) { return v ? v->root : NULL; }

/* 注册控件名。只存指针不复制——名字必须是静态字符串。 */
void aiui_view_add(aiui_view *v, const char *name, lv_obj_t *obj)
{
    if (!v || !obj || !name || v->n_widgets >= AIUI_MAX_WIDGETS_PER_SCREEN) return;
    v->widgets[v->n_widgets].name = name;   /* 借用指针：必须是静态字符串 */
    v->widgets[v->n_widgets].obj = obj;
    v->n_widgets++;
}

/* --------------------------------------------------------------- pumping */

/* 一帧的入口：抽干待消费环 -> 写进对应 lv_subject（LVGL 自动通知绑定）
 * -> headless 时补 tick -> 跑 lv_timer_handler。
 * 没被绑定的 subject 直接跳过，不做任何事。 */
void aiui_view_pump(aiui_view *v)
{
    if (!v) return;
    aiui_state s;
    while (aiui_take_state(&s)) {
        lv_subject_t *subj = find_subject(v, s.id);
        if (!subj) continue;   /* 没被任何控件绑定：不需要更新 */
        switch (s.type) {
        case AIUI_VAL_INT:
            lv_subject_set_int(subj, s.v.i);
            break;
        case AIUI_VAL_BOOL:
            lv_subject_set_int(subj, s.v.b ? 1 : 0);
            break;
        case AIUI_VAL_STR: {
            const aiui_schema_t *sc = aiui_schema();
            if (s.id < sc->n_subjects && sc->subjects[s.id].str_ram) {
                lv_subject_copy_string(subj, s.v.s ? s.v.s : "");
            } else {
                lv_subject_set_pointer(subj, (void *)(s.v.s ? s.v.s : ""));
            }
            break;
        }
        }
    }
    if (v->owns_display) lv_tick_inc(5);
    lv_timer_handler();
}

/* 切屏：有 screen subject 就改它（观察者负责建屏）；没有就直接建。 */
void aiui_view_set_screen(aiui_view *v, int index)
{
    if (!v || index < 0 || index >= v->n_screens) return;
    lv_subject_t *subj = find_subject(v, v->screen_subject);
    if (subj) {
        /* 观察者会真正执行建屏/切屏 */
        lv_subject_set_int(subj, index);
    } else {
        /* 契约里没有 screen subject：直接建，不经过观察者 */
        lv_obj_t *old = v->root;
        v->root = NULL;
        if (build_screen(v, index)) {
            v->cur_screen = index;
            if (old) lv_obj_delete(old);
        }
    }
}

/* ---------------------------------------------------------- introspection */

/* 读标签文本；不是标签或找不到返回 ""。 */
const char *aiui_view_text(aiui_view *v, const char *widget)
{
    lv_obj_t *obj = v ? find_obj(v, widget) : NULL;
    if (!obj || !lv_obj_check_type(obj, &lv_label_class)) return "";
    const char *t = lv_label_get_text(obj);
    return t ? t : "";
}

/* 读滑条/弧/进度条数值。 */
int32_t aiui_view_value(aiui_view *v, const char *widget)
{
    lv_obj_t *obj = v ? find_obj(v, widget) : NULL;
    if (!obj) return 0;
    if (lv_obj_check_type(obj, &lv_slider_class)) return lv_slider_get_value(obj);
    if (lv_obj_check_type(obj, &lv_arc_class)) return lv_arc_get_value(obj);
    if (lv_obj_check_type(obj, &lv_bar_class)) return lv_bar_get_value(obj);
    return 0;
}

/* 模拟拖动。编程式 setter 不发 VALUE_CHANGED，所以值变了就手动补一个事件。 */
void aiui_view_set_value(aiui_view *v, const char *widget, int32_t value)
{
    lv_obj_t *obj = v ? find_obj(v, widget) : NULL;
    if (!obj) return;
    int32_t before = aiui_view_value(v, widget);
    if (lv_obj_check_type(obj, &lv_slider_class)) lv_slider_set_value(obj, value, LV_ANIM_OFF);
    else if (lv_obj_check_type(obj, &lv_arc_class)) lv_arc_set_value(obj, value);
    else if (lv_obj_check_type(obj, &lv_bar_class)) lv_bar_set_value(obj, value, LV_ANIM_OFF);
    else return;
    /* Programmatic setters do not raise VALUE_CHANGED; a real touch/encoder
     * does. Raise it so the test harness sees the same facts as a user. */
    if (aiui_view_value(v, widget) != before) {
        lv_obj_send_event(obj, LV_EVENT_VALUE_CHANGED, NULL);
    }
}

/* 声明一个"页面自己格式化"的绑定（延迟到该屏建好后再挂）。 */
void aiui_view_bind_int_format(aiui_view *v, const char *screen, const char *widget,
                               aiui_id subject, aiui_format_cb cb, void *user)
{
    if (!v || !screen || !widget || v->n_fmts >= AIUI_MAX_FMT_BINDINGS) return;
    fmt_req *e = &v->fmts[v->n_fmts++];
    e->screen = screen;
    e->widget = widget;
    e->subject = subject;
    e->cb = cb;
    e->user = user;
}

/* 屏幕建好后，把该屏的自定义格式化绑定真正挂上去。 */
/* 屏幕建好后，把该屏的自定义格式化绑定真正挂到控件上。 */
static void apply_fmt_bindings(aiui_view *v, const char *screen_name)
{
    for (int i = 0; i < v->n_fmts; i++) {
        fmt_req *e = &v->fmts[i];
        if (aiui_str_cmp(e->screen, screen_name) != 0) continue;
        lv_obj_t *obj = find_obj(v, e->widget);
        if (!obj) {
            aiui_port_log("aiui: fmt target not found\n");
            continue;
        }
        lv_subject_t *subj = get_subject(v, e->subject);
        if (!subj) continue;
        lv_subject_add_observer_obj(subj, on_int_format, obj, e);
    }
}

/* 模拟点击。 */
void aiui_view_tap(aiui_view *v, const char *widget)
{
    lv_obj_t *obj = v ? find_obj(v, widget) : NULL;
    if (obj) lv_obj_send_event(obj, LV_EVENT_CLICKED, NULL);
}

/* 按名字取控件。 */
lv_obj_t *aiui_view_obj(aiui_view *v, const char *widget)
{
    return v ? find_obj(v, widget) : NULL;
}

/* 当前活动屏幕（截图用）。 */
lv_obj_t *aiui_view_active_screen(aiui_view *v)
{
    return v ? lv_screen_active() : NULL;
}

/* 返回 display。 */
lv_display_t *aiui_view_display(aiui_view *v)
{
    return v ? v->disp : NULL;
}
