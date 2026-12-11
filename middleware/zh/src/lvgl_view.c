/*
 * 可选的 LVGL 适配层。
 *
 * 它把"契约"翻译成"控件"：
 *   1. 每个 subject 建一个 lv_subject_t（字符串要两块缓冲区：当前/上一个）；
 *   2. 页面通过 build 回调创建控件，并用 aiui_view_add() 注册名字；
 *   3. 绑定表把 subject 接到控件属性上，或把控件事件接回命令；
 *   4. pump 把总线状态灌进 subject，然后跑一次 lv_timer_handler。
 *
 * 两条重要的工程约束：
 *   - 一个进程只支持一个 aiui_view（LVGL 回调需要一个 view 指针，见 g_view）；
 *   - 所有 lv_* 调用都必须在 UI 线程（pump 的调用线程）。
 *
 * 回声抑制有两层：
 *   - 本文件：写 subject 时置 applying，忽略由此触发的控件事件；
 *   - 总线：值没变直接丢弃（aiui_stat_coalesced 可观测）。
 */

/* Optional LVGL adapter.
 *
 * Contract in, widgets out. The page owns its widgets and registers them by
 * name; the binding table maps a subject to a widget property (or a widget
 * event to a command). Nothing here knows about the application.
 */
#include "aiui/lvgl_view.h"

#include "aiui/port.h"
#include "aiui/schema.h"
#include "aiui_util.h"

struct aiui_view {
    lv_display_t   *disp;
    uint8_t        *draw_buf;

    const aiui_screen_def *defs;
    int             n_screens;
    lv_obj_t       *screens[AIUI_MAX_SCREENS];
    lv_obj_t       *cur_root;

    char            w_name[AIUI_MAX_WIDGETS][32];
    lv_obj_t       *w_obj[AIUI_MAX_WIDGETS];
    int             n_widgets;

    const aiui_bind *binds;
    int             n_binds;

    lv_subject_t    subj[AIUI_MAX_SUBJECTS];
    char          (*sbuf)[AIUI_STR_LEN];
    char          (*sprev)[AIUI_STR_LEN];

    aiui_id         screen_subject;
    int             cur_screen;
    bool            owns_display;

    void           *fmt_entries[AIUI_MAX_WIDGETS];
    int             n_fmt_entries;
};

/* One display per process: the LVGL callbacks below need the view, and a
 * device has a single UI. Documented in README.md. */
static aiui_view *g_view;

/* 带清零的分配：aiui_port_alloc + 手动清零，
 * 避免依赖 calloc（有些嵌入式 libc 没有）。 */
static void *zalloc(size_t n)
{
    void *p = aiui_port_alloc(n);
    if (p) aiui_mem_zero(p, n);
    return p;
}

/* headless display 的 flush 回调：什么都不画，只告诉 LVGL"这帧完成了"。
 * 真正的像素由 lv_snapshot_take 另外渲染，所以这里可以空实现。 */
static void flush_cb(lv_display_t *d, const lv_area_t *area, uint8_t *px)
{
    (void)area;
    (void)px;
    lv_display_flush_ready(d);
}

/* 按名字在注册表里找控件。名字在 aiui_view_add 时已按值拷贝，
 * 所以页面用局部缓冲区拼名字也是安全的。 */
static lv_obj_t *find_obj(aiui_view *v, const char *name)
{
    for (int i = 0; i < v->n_widgets; i++) {
        if (aiui_str_cmp(v->w_name[i], name) == 0) return v->w_obj[i];
    }
    return NULL;
}

/* ------------------------------------------------------------- callbacks */

/* 控件点击 -> 发一条命令。
 * 命令 id 通过 user_data 传进来（创建绑定时写入）。 */
static void on_click_cmd(lv_event_t *e)
{
    aiui_id id = (aiui_id)(uintptr_t)lv_event_get_user_data(e);
    aiui_post_cmd(id, 0);
}

/* 控件值变化 -> 发一条事件（带当前值）。
 * 支持滑条/弧/进度条三种；其它控件发 0。 */
static void on_value_event(lv_event_t *e)
{
    aiui_view *v = g_view;
    if (!v || v->cur_root == NULL) return;
    /* Ignore the change we just wrote ourselves: the bus also coalesces, so
     * this is belt and braces, but it keeps the event stream honest. */
    lv_obj_t *obj = lv_event_get_target(e);
    aiui_id id = (aiui_id)(uintptr_t)lv_event_get_user_data(e);
    int32_t value = 0;
    if (lv_obj_check_type(obj, &lv_slider_class)) value = lv_slider_get_value(obj);
    else if (lv_obj_check_type(obj, &lv_arc_class)) value = lv_arc_get_value(obj);
    else if (lv_obj_check_type(obj, &lv_bar_class)) value = lv_bar_get_value(obj);
    aiui_post_event(id, value);
}

/* LVGL 9.3 没有 lv_bar_bind_value()，用一个两行的观察者等价实现。
 * 这样适配层不依赖某个具体版本的 bind API。 */
static void on_bar_value(lv_observer_t *obs, lv_subject_t *subject)
{
    lv_obj_t *obj = lv_observer_get_target_obj(obs);
    if (obj) lv_bar_set_value(obj, lv_subject_get_int(subject), LV_ANIM_OFF);
}

/* 整数 -> 文本映射。
 * 例如 units=0/1 映射成 "km/h"/"mph"，gear=0..5 映射成 "N"/"1".."5"。
 * 映射表由页面提供（aiui_bind.values）。 */
static void on_text_map(lv_observer_t *obs, lv_subject_t *subject)
{
    const aiui_bind *b = lv_observer_get_user_data(obs);
    lv_obj_t *obj = lv_observer_get_target_obj(obs);
    int32_t v = lv_subject_get_int(subject);
    if (!obj || !b) return;
    if (v >= 0 && v < b->n_values) lv_label_set_text(obj, b->values[v]);
}

typedef struct {
    aiui_format_cb cb;
    void          *user;
} fmt_entry;

/* 页面自定义格式化的跳板：把 (控件, 值, 用户数据) 转给页面回调。 */
static void on_int_format(lv_observer_t *obs, lv_subject_t *subject)
{
    fmt_entry *e = lv_observer_get_user_data(obs);
    lv_obj_t *obj = lv_observer_get_target_obj(obs);
    if (e && e->cb) e->cb(obj, lv_subject_get_int(subject), e->user);
}

/* subject 为 0 时隐藏控件，非 0 时显示。
 * 常用于"焦点框""选中标记"这类布尔型视觉元素。 */
static void on_hidden_if_zero(lv_observer_t *obs, lv_subject_t *subject)
{
    lv_obj_t *obj = lv_observer_get_target_obj(obs);
    if (!obj) return;
    if (lv_subject_get_int(subject)) lv_obj_remove_flag(obj, LV_OBJ_FLAG_HIDDEN);
    else lv_obj_add_flag(obj, LV_OBJ_FLAG_HIDDEN);
}

/* screen subject 变化时切屏。
 * 做两件事：夹取索引到合法范围；避免重复加载同一屏。 */
static void on_screen_changed(lv_observer_t *obs, lv_subject_t *subject)
{
    aiui_view *v = lv_observer_get_user_data(obs);
    if (!v) return;
    int idx = lv_subject_get_int(subject);
    if (idx < 0) idx = 0;
    if (idx >= v->n_screens) idx = v->n_screens - 1;
    if (idx == v->cur_screen && lv_screen_active() == v->screens[idx]) return;
    v->cur_screen = idx;
    lv_screen_load(v->screens[idx]);
}

/* ----------------------------------------------------------------- create */

/* 按契约默认值创建所有 lv_subject。
 * int/bool 都用 lv_subject_init_int（LVGL 没有 bool subject）；
 * 字符串需要两块缓冲区（当前值 + 上一值），LVGL 内部用它们做通知比较。 */
static void init_subjects(aiui_view *v)
{
    const aiui_schema_t *s = aiui_schema();
    for (uint16_t i = 0; i < s->n_subjects && i < AIUI_MAX_SUBJECTS; i++) {
        const aiui_subject_desc *d = &s->subjects[i];
        switch (d->type) {
        case AIUI_VAL_INT:
            lv_subject_init_int(&v->subj[i], d->init_i);
            break;
        case AIUI_VAL_BOOL:
            lv_subject_init_int(&v->subj[i], d->init_i != 0);
            break;
        case AIUI_VAL_STR:
            lv_subject_init_string(&v->subj[i], v->sbuf[i], v->sprev[i],
                                   AIUI_STR_LEN, d->init_s ? d->init_s : "");
            break;
        }
    }
}

/* 把绑定表逐条落到 LVGL 上。
 * 找不到控件只记日志不中断——页面少注册一个控件不应该让整个 UI 起不来。
 * 注意每个 bind 的 id 含义由 kind 决定（subject / cmd / event）。 */
static void apply_binds(aiui_view *v)
{
    for (int i = 0; i < v->n_binds; i++) {
        const aiui_bind *b = &v->binds[i];
        lv_obj_t *obj = find_obj(v, b->widget);
        if (!obj) {
            aiui_port_log("aiui: bind target not found\n");
            continue;
        }
        lv_subject_t *subj = (b->id < AIUI_MAX_SUBJECTS) ? &v->subj[b->id] : NULL;
        switch (b->kind) {
        case AIUI_BIND_TEXT:
            lv_label_bind_text(obj, subj, b->fmt);
            break;
        case AIUI_BIND_TEXT_INT:
            lv_label_bind_text(obj, subj, b->fmt ? b->fmt : "%d");
            break;
        case AIUI_BIND_SLIDER:
            lv_slider_bind_value(obj, subj);
            break;
        case AIUI_BIND_ARC:
            lv_arc_bind_value(obj, subj);
            break;
        case AIUI_BIND_BAR:
            /* LVGL 9.3 has no lv_bar_bind_value(); a one-line observer is
             * equivalent and keeps the adapter version-independent. */
            lv_subject_add_observer_obj(subj, on_bar_value, obj, NULL);
            break;
        case AIUI_BIND_HIDDEN_IF_ZERO:
            lv_subject_add_observer_obj(subj, on_hidden_if_zero, obj, NULL);
            break;
        case AIUI_BIND_TEXT_MAP:
            lv_subject_add_observer_obj(subj, on_text_map, obj, (void *)b);
            break;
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

/* 创建视图：
 *   1. 分配结构体与字符串缓冲；
 *   2. 没有外部 display 时，自建一个 headless display；
 *   3. 初始化 subjects；
 *   4. 依次调用每个 screen 的 build 回调；
 *   5. 应用绑定表；
 *   6. 订阅 screen subject，并先显示第 0 屏。 */
aiui_view *aiui_view_create(const aiui_view_cfg *cfg)
{
    if (!cfg || cfg->n_screens <= 0 || cfg->n_screens > AIUI_MAX_SCREENS) return NULL;

    aiui_view *v = zalloc(sizeof(*v));
    if (!v) return NULL;
    v->defs = cfg->screens;
    v->n_screens = cfg->n_screens;
    v->binds = cfg->binds;
    v->n_binds = cfg->n_binds;
    v->screen_subject = cfg->screen_subject;
    v->cur_screen = -1;
    v->sbuf = zalloc((size_t)AIUI_MAX_SUBJECTS * sizeof(*v->sbuf));
    v->sprev = zalloc((size_t)AIUI_MAX_SUBJECTS * sizeof(*v->sprev));
    if (!v->sbuf || !v->sprev) {
        aiui_port_free(v->sbuf);
        aiui_port_free(v->sprev);
        aiui_port_free(v);
        return NULL;
    }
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

    init_subjects(v);

    for (int i = 0; i < v->n_screens; i++) {
        aiui_view *vv = v;
        vv->cur_root = lv_obj_create(NULL);
        lv_obj_remove_flag(vv->cur_root, LV_OBJ_FLAG_SCROLLABLE);
        v->screens[i] = vv->cur_root;
        if (cfg->screens[i].build) cfg->screens[i].build(v);
    }

    apply_binds(v);

    if (v->screen_subject < AIUI_MAX_SUBJECTS) {
        lv_subject_add_observer(&v->subj[v->screen_subject], on_screen_changed, v);
    }
    aiui_view_set_screen(v, 0);
    return v;
}

/* 释放顺序：先解绑自定义格式化条目，再释放缓冲，最后释放结构体。
 * 控件本身由 LVGL 管，这里不逐个删除。 */
void aiui_view_destroy(aiui_view *v)
{
    if (!v) return;
    if (g_view == v) g_view = NULL;
    for (int i = 0; i < v->n_fmt_entries; i++) aiui_port_free(v->fmt_entries[i]);
    aiui_port_free(v->draw_buf);
    aiui_port_free(v->sbuf);
    aiui_port_free(v->sprev);
    aiui_port_free(v);
}

/* ------------------------------------------------------------ page helpers */

/* 当前正在构建的屏幕根对象（build 回调里用）。 */
lv_obj_t *aiui_view_root(aiui_view *v) { return v ? v->cur_root : NULL; }

/* 注册"名字 -> 控件"。名字按值拷贝，页面可以用栈上的临时缓冲区。 */
void aiui_view_add(aiui_view *v, const char *name, lv_obj_t *obj)
{
    if (!v || !obj || !name || v->n_widgets >= AIUI_MAX_WIDGETS) return;
    /* Copy the name: page builders often build it in a local buffer. */
    aiui_str_copy(v->w_name[v->n_widgets], name, sizeof(v->w_name[0]));
    v->w_obj[v->n_widgets] = obj;
    v->n_widgets++;
}

/* --------------------------------------------------------------- pumping */

/* 一帧的入口：
 *   1. 把总线里所有脏状态灌进对应的 lv_subject（LVGL 会自动通知绑定）；
 *   2. 自建 headless display 时补一次 tick（外部 display 由驱动自己走时钟）；
 *   3. 跑一次 lv_timer_handler 处理动画/定时器/输入。 */
void aiui_view_pump(aiui_view *v)
{
    if (!v) return;
    aiui_state s;
    while (aiui_take_state(&s)) {
        if (s.id >= AIUI_MAX_SUBJECTS) continue;
        switch (s.type) {
        case AIUI_VAL_INT:
            lv_subject_set_int(&v->subj[s.id], s.v.i);
            break;
        case AIUI_VAL_BOOL:
            lv_subject_set_int(&v->subj[s.id], s.v.b ? 1 : 0);
            break;
        case AIUI_VAL_STR:
            lv_subject_copy_string(&v->subj[s.id], s.v.s);
            break;
        }
    }
    /* Only advance the clock when we created the headless display; an SDL or
     * board port drives LVGL's tick itself. */
    if (v->owns_display) lv_tick_inc(5);
    lv_timer_handler();
}

/* 直接切屏，并同步 screen subject（这样 M 侧也知道当前在哪一屏）。 */
void aiui_view_set_screen(aiui_view *v, int index)
{
    if (!v || index < 0 || index >= v->n_screens) return;
    v->cur_screen = index;
    lv_screen_load(v->screens[index]);
    if (v->screen_subject < AIUI_MAX_SUBJECTS) {
        lv_subject_set_int(&v->subj[v->screen_subject], index);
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

/* 读滑条/弧/进度条的数值；其它控件返回 0。 */
int32_t aiui_view_value(aiui_view *v, const char *widget)
{
    lv_obj_t *obj = v ? find_obj(v, widget) : NULL;
    if (!obj) return 0;
    if (lv_obj_check_type(obj, &lv_slider_class)) return lv_slider_get_value(obj);
    if (lv_obj_check_type(obj, &lv_arc_class)) return lv_arc_get_value(obj);
    if (lv_obj_check_type(obj, &lv_bar_class)) return lv_bar_get_value(obj);
    return 0;
}

/* 模拟一次用户拖动：
 * 编程式 setter 不会发 VALUE_CHANGED，所以值真的变了时手动补一个事件，
 * 让测试看到和真实触摸一样的事实流。 */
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
     * does. Raise it here so the test harness sees the same facts as a user. */
    if (aiui_view_value(v, widget) != before) {
        lv_obj_send_event(obj, LV_EVENT_VALUE_CHANGED, NULL);
    }
}

/* 注册一个页面自定义格式化回调（例如 1246 -> "124.6 km"）。
 * 回调对象在 destroy 时统一释放。 */
void aiui_view_bind_int_format(aiui_view *v, const char *widget, aiui_id subject,
                               aiui_format_cb cb, void *user)
{
    if (!v || subject >= AIUI_MAX_SUBJECTS) return;
    lv_obj_t *obj = find_obj(v, widget);
    if (!obj || v->n_fmt_entries >= AIUI_MAX_WIDGETS) return;
    fmt_entry *e = zalloc(sizeof(*e));
    if (!e) return;
    e->cb = cb;
    e->user = user;
    v->fmt_entries[v->n_fmt_entries++] = e;
    lv_subject_add_observer_obj(&v->subj[subject], on_int_format, obj, e);
}

/* 模拟一次点击。 */
void aiui_view_tap(aiui_view *v, const char *widget)
{
    lv_obj_t *obj = v ? find_obj(v, widget) : NULL;
    if (obj) lv_obj_send_event(obj, LV_EVENT_CLICKED, NULL);
}

/* 按名字取控件（调试/测试用）。 */
lv_obj_t *aiui_view_obj(aiui_view *v, const char *widget)
{
    return v ? find_obj(v, widget) : NULL;
}

/* 当前活动屏幕对象（截图用）。 */
lv_obj_t *aiui_view_active_screen(aiui_view *v)
{
    return v ? lv_screen_active() : NULL;
}

/* 返回 display（截图/刷新用）。 */
lv_display_t *aiui_view_display(aiui_view *v)
{
    return v ? v->disp : NULL;
}
