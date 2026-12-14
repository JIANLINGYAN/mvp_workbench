/* 通用 SDL 仿真宿主。
 *
 * 它不知道页面、业务、控件名字：这些都通过 sim_app.h 的接口由 example 提供。
 * 它负责：
 *   - SDL 窗口 + LVGL 显示/输入（port_sdl）
 *   - 方向键/确认/返回 -> 命令
 *   - S 截图，Esc/Q 退出
 *   - 管道协议（上位机面板用）：CMD / EVENT / TAP / SET / STATE? / SNAP / QUIT
 *
 * 管道只在启动参数带 --pipe 时启用（面板会带）。
 */
#include <SDL2/SDL.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "lvgl.h"
#include "png_write.h"
#include "port_sdl.h"
#include "sim_app.h"

#ifdef _WIN32
#include <windows.h>
#else
#include <unistd.h>
#include <sys/select.h>
#include <time.h>
#endif

static const sim_app_t *APP;
static int  g_running = 1;
static int  g_pipe = 0;
static char g_line[512];
static size_t g_line_n;

/* Frame timing ring for PERF? (microseconds). */
#define PERF_RING 256
static uint32_t g_frame_us[PERF_RING];
static unsigned g_frame_count;
static unsigned g_frame_pos;
static uint64_t g_frame_total_us;

static uint64_t now_us(void)
{
#ifdef _WIN32
    LARGE_INTEGER f, c; QueryPerformanceFrequency(&f); QueryPerformanceCounter(&c);
    return (uint64_t)((double)c.QuadPart * 1000000.0 / (double)f.QuadPart);
#else
    struct timespec ts;
    clock_gettime(CLOCK_MONOTONIC, &ts);
    return (uint64_t)ts.tv_sec * 1000000u + (uint64_t)ts.tv_nsec / 1000u;
#endif
}

static void perf_record(uint64_t us);

static void app_tick_timed(void)
{
    if (!APP || !APP->tick) return;
    uint64_t t0 = now_us();
    APP->tick();
    perf_record(now_us() - t0);
}

static void perf_record(uint64_t us)
{
    if (us > 0xFFFFFFFFu) us = 0xFFFFFFFFu;
    g_frame_us[g_frame_pos] = (uint32_t)us;
    g_frame_pos = (g_frame_pos + 1u) % PERF_RING;
    if (g_frame_count < PERF_RING) g_frame_count++;
    g_frame_total_us += us;
}

static uint32_t perf_percentile(unsigned pct)
{
    if (g_frame_count == 0) return 0;
    uint32_t tmp[PERF_RING];
    for (unsigned i = 0; i < g_frame_count; i++) tmp[i] = g_frame_us[i];
    for (unsigned i = 1; i < g_frame_count; i++) {
        uint32_t v = tmp[i]; int j = (int)i - 1;
        while (j >= 0 && tmp[j] > v) { tmp[j + 1] = tmp[j]; j--; }
        tmp[j + 1] = v;
    }
    unsigned idx = (pct * (g_frame_count - 1)) / 100u;
    return tmp[idx];
}

static void snapshot(const char *path)
{
    lv_obj_t *scr = lv_screen_active();
    lv_draw_buf_t *buf = lv_snapshot_take(scr, LV_COLOR_FORMAT_ARGB8888);
    if (!buf) {
        fprintf(stderr, "snapshot failed\n");
        return;
    }
    char err[128] = { 0 };
    if (!mvp_png_write_rgba(path, (int)buf->header.w, (int)buf->header.h,
                            buf->data, (int)buf->header.stride, true,
                            err, sizeof(err))) {
        fprintf(stderr, "png write failed: %s\n", err);
    } else {
        printf("SNAP %s\n", path);
        fflush(stdout);
    }
    lv_draw_buf_destroy(buf);
}

/* ---- 管道读取（跨平台、非阻塞） -------------------------------------- */

static int pipe_read(char *dst, size_t cap)
{
#ifdef _WIN32
    HANDLE h = GetStdHandle(STD_INPUT_HANDLE);
    DWORD avail = 0, got = 0;
    DWORD type = GetFileType(h);
    if (type == FILE_TYPE_PIPE) {
        if (!PeekNamedPipe(h, NULL, 0, NULL, &avail, NULL) || avail == 0) return 0;
        if (!ReadFile(h, dst, (DWORD)cap, &got, NULL)) return -1;
        return (int)got;
    }
    if (type == FILE_TYPE_DISK) {
        /* 文件重定向：顺序读，EOF 时返回 -1，调用方继续跑 UI */
        if (!ReadFile(h, dst, (DWORD)cap, &got, NULL)) return -1;
        return got ? (int)got : -1;
    }
    return 0;   /* 控制台交互：不抢 stdin */
#else
    fd_set fds;
    struct timeval tv = { 0, 0 };
    FD_ZERO(&fds);
    FD_SET(0, &fds);
    if (select(1, &fds, NULL, NULL, &tv) <= 0) return 0;
    ssize_t n = read(0, dst, cap);
    return (int)n;
#endif
}

/* Optional hot-reload hook provided by the data-driven live sandbox
 * (engine/live/sim_app_data.c).  Weak so the generated-C sims, which never
 * define it, keep linking and just answer "ERR reload unsupported". */
#if defined(_WIN32)
static int live_reload_available(void) { return 0; }
static int live_reload(char *buf, size_t cap) { (void)buf; (void)cap; return -1; }
#else
extern int aiui_live_sim_reload(char *buf, size_t cap) __attribute__((weak));
static int live_reload_available(void) { return aiui_live_sim_reload != NULL; }
static int live_reload(char *buf, size_t cap) { return aiui_live_sim_reload(buf, cap); }
#endif

static void reply(const char *line)
{
    if (!g_pipe) return;
    printf("%s\n", line);
    fflush(stdout);
}

static int arg_i32(const char *s, int32_t *out)
{
    char *end = NULL;
    long v = strtol(s, &end, 10);
    if (end == s) return -1;
    *out = (int32_t)v;
    return 0;
}

static void handle_line(char *line)
{
    char *cmd = line;
    char *a1 = NULL, *a2 = NULL;
    char *sp = strpbrk(line, " \t");
    if (sp) {
        *sp = '\0';
        a1 = sp + 1;
        while (*a1 == ' ' || *a1 == '\t') a1++;
        char *sp2 = strpbrk(a1, " \t");
        if (sp2) {
            *sp2 = '\0';
            a2 = sp2 + 1;
            while (*a2 == ' ' || *a2 == '\t') a2++;
        }
    }

    if (strcmp(cmd, "QUIT") == 0) {
        g_running = 0;
        reply("OK QUIT");
    } else if (strcmp(cmd, "CMD") == 0 && a1) {
        int32_t arg = 0;
        if (a2) arg_i32(a2, &arg);
        int rc = APP->post_cmd ? APP->post_cmd(a1, arg) : -1;
        app_tick_timed();
        reply(rc == 0 ? "OK CMD" : "ERR unknown cmd");
    } else if (strcmp(cmd, "EVENT") == 0 && a1) {
        int32_t arg = 0;
        if (a2) arg_i32(a2, &arg);
        int rc = APP->post_event ? APP->post_event(a1, arg) : -1;
        app_tick_timed();
        reply(rc == 0 ? "OK EVENT" : "ERR unknown event");
    } else if (strcmp(cmd, "TAP") == 0 && a1) {
        int rc = APP->tap ? APP->tap(a1) : -1;
        app_tick_timed();
        reply(rc == 0 ? "OK TAP" : "ERR unknown widget");
    } else if (strcmp(cmd, "SET") == 0 && a1 && a2) {
        int32_t v = 0;
        if (arg_i32(a2, &v) != 0) {
            reply("ERR bad value");
        } else {
            int rc = APP->set_widget ? APP->set_widget(a1, v) : -1;
            app_tick_timed();
            reply(rc == 0 ? "OK SET" : "ERR unknown widget");
        }
    } else if (strcmp(cmd, "TREE?") == 0) {
        app_tick_timed();
        char buf[16384] = { 0 };
        if (APP->tree) APP->tree(buf, sizeof(buf));
        char out[16420];
        snprintf(out, sizeof(out), "TREE %s", buf[0] ? buf : "{}");
        reply(out);
    } else if (strcmp(cmd, "PERF?") == 0) {
        app_tick_timed();
        char buf[2048] = { 0 };
        if (APP->perf) APP->perf(buf, sizeof(buf));
        size_t blen = strlen(buf);
        if (blen && buf[blen - 1] == '}') buf[blen - 1] = '\0';
        char out[2304];
        snprintf(out, sizeof(out),
                 "PERF %s,\"frames\":%u,\"fps\":%.1f,\"frame_p50_us\":%u,\"frame_p95_us\":%u,\"frame_max_us\":%u}",
                 buf[0] ? buf : "{\"x\":0", g_frame_count,
                 g_frame_total_us ? (double)g_frame_count * 1000000.0 / (double)g_frame_total_us : 0.0,
                 perf_percentile(50), perf_percentile(95), perf_percentile(100));
        reply(out);
    } else if (strcmp(cmd, "SCREEN?") == 0) {
        app_tick_timed();
        int idx = APP->screen ? APP->screen() : -1;
        char out[96];
        snprintf(out, sizeof(out), "SCREEN %d", idx);
        reply(out);
    } else if (strcmp(cmd, "SCREEN") == 0 && a1) {
        int idx = -1;
        if (a2 == NULL) {
            char *end = NULL;
            long v = strtol(a1, &end, 10);
            if (end != a1) idx = (int)v;
            else if (APP->screen_index) idx = APP->screen_index(a1);
        }
        if (idx < 0 || !APP->set_screen || APP->set_screen(idx) != 0) reply("ERR unknown screen");
        else {
            app_tick_timed();
            reply("OK SCREEN");
        }
    } else if (strcmp(cmd, "STATE") == 0 && a1) {
        char *eq = strchr(a1, '=');
        if (!eq) {
            reply("ERR bad state (want name=value)");
        } else {
            *eq = '\0';
            const char *value = eq + 1;
            int rc = APP->set_state ? APP->set_state(a1, value) : -1;
            if (rc != 0) reply("ERR unknown subject");
            else {
                app_tick_timed();
                reply("OK STATE");
            }
        }
    } else if (strcmp(cmd, "RELOAD") == 0) {
        /* Data-driven live sandbox: re-read ui.bin and rebuild the active
         * screen.  Defined only by engine/live/sim_app_data.c (weak hook), so
         * generated-C sims keep linking unchanged. */
        if (!live_reload_available()) {
            reply("ERR reload unsupported");
        } else {
            char buf[1024] = { 0 };
            live_reload(buf, sizeof(buf));
            char out[1100];
            snprintf(out, sizeof(out), "OK RELOAD %s", buf[0] ? buf : "{}");
            reply(out);
        }
    } else if (strcmp(cmd, "TICK") == 0 && a1) {
        int32_t ms = 0;
        if (arg_i32(a1, &ms) == 0) {
            if (ms > 0) lv_tick_inc((uint32_t)ms);
            app_tick_timed();
            reply("OK TICK");
        } else {
            reply("ERR bad ms");
        }
    } else if (strcmp(cmd, "WIDGETS?") == 0) {
        char buf[512] = { 0 };
        if (APP->widgets) APP->widgets(buf, sizeof(buf));
        char out[560];
        snprintf(out, sizeof(out), "WIDGETS %s", buf);
        reply(out);
    } else if (strcmp(cmd, "STATE?") == 0) {
        app_tick_timed();
        char buf[512] = { 0 };
        if (APP->state) APP->state(buf, sizeof(buf));
        char out[560];
        snprintf(out, sizeof(out), "STATE %s", buf);
        reply(out);
    } else if (strcmp(cmd, "SNAP") == 0 && a1) {
        app_tick_timed();
        snapshot(a1);
    } else {
        reply("ERR bad command");
    }
}

static void poll_pipe(void)
{
    if (!g_pipe) return;
    char buf[128];
    int n = pipe_read(buf, sizeof(buf));
    if (n <= 0) return;
    for (int i = 0; i < n; i++) {
        char c = buf[i];
        if (c == '\n' || c == '\r') {
            if (g_line_n) {
                g_line[g_line_n] = '\0';
                handle_line(g_line);
                g_line_n = 0;
            }
        } else if (c == '\b') {
            if (g_line_n) g_line_n--;
        } else if (g_line_n + 1 < sizeof(g_line)) {
            g_line[g_line_n++] = c;
        }
    }
}

/* ---- 主循环 ----------------------------------------------------------- */

/* Observe SDL_QUIT without consuming events: LVGL's SDL driver owns the event
 * queue and turns mouse/keyboard events into indev input.  Calling
 * SDL_PollEvent here would steal every click before LVGL sees it. */
static int quit_watch(void *userdata, SDL_Event *event)
{
    (void)userdata;
    if (event->type == SDL_QUIT) g_running = 0;
    return 1;
}

static void post_key(const char *name)
{
    if (APP->post_cmd && name) APP->post_cmd(name, 0);
}

int main(int argc, char **argv)
{
    APP = sim_app();
    if (!APP) {
        fprintf(stderr, "sim_app() returned NULL\n");
        return 1;
    }
    int headless = 0;
    for (int i = 1; i < argc; i++) {
        if (strcmp(argv[i], "--pipe") == 0) g_pipe = 1;
        else if (strcmp(argv[i], "--headless") == 0) headless = 1;
    }
    if (headless) {
#ifdef _WIN32
        _putenv_s("SDL_VIDEODRIVER", "dummy");
#else
        setenv("SDL_VIDEODRIVER", "dummy", 0);
#endif
    }

    lv_init();
    lv_display_t *disp = port_sdl_init(APP->width, APP->height, APP->title);
    if (!disp) return 1;
    port_sdl_set_resizeable(disp, true);

    SDL_AddEventWatch(quit_watch, NULL);
    APP->init(disp);
    printf("[sim] %s %dx%d ready%s\n", APP->title, APP->width, APP->height,
           g_pipe ? " (pipe)" : "");
    fflush(stdout);

    unsigned char prev[SDL_NUM_SCANCODES];
    memset(prev, 0, sizeof(prev));

    while (g_running) {
        const Uint8 *keys = SDL_GetKeyboardState(NULL);
#define EDGE(sc) (keys[sc] && !prev[sc])
        if (EDGE(SDL_SCANCODE_ESCAPE) || EDGE(SDL_SCANCODE_Q)) g_running = 0;
        if (EDGE(SDL_SCANCODE_LEFT) || EDGE(SDL_SCANCODE_UP)) post_key(APP->cmd_up);
        if (EDGE(SDL_SCANCODE_RIGHT) || EDGE(SDL_SCANCODE_DOWN)) post_key(APP->cmd_down);
        if (EDGE(SDL_SCANCODE_RETURN) || EDGE(SDL_SCANCODE_SPACE)) post_key(APP->cmd_push);
        if (EDGE(SDL_SCANCODE_BACKSPACE)) post_key(APP->cmd_back);
        if (EDGE(SDL_SCANCODE_S)) snapshot("build/sim_shot.png");
        memcpy(prev, keys, sizeof(prev));
#undef EDGE

        poll_pipe();
        app_tick_timed();
        SDL_Delay(5);
    }

    SDL_DelEventWatch(quit_watch, NULL);
    printf("[sim] bye\n");
    return 0;
}
