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
#endif

static const sim_app_t *APP;
static int  g_running = 1;
static int  g_pipe = 0;
static char g_line[512];
static size_t g_line_n;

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
        if (APP->tick) APP->tick();
        reply(rc == 0 ? "OK CMD" : "ERR unknown cmd");
    } else if (strcmp(cmd, "EVENT") == 0 && a1) {
        int32_t arg = 0;
        if (a2) arg_i32(a2, &arg);
        int rc = APP->post_event ? APP->post_event(a1, arg) : -1;
        if (APP->tick) APP->tick();
        reply(rc == 0 ? "OK EVENT" : "ERR unknown event");
    } else if (strcmp(cmd, "TAP") == 0 && a1) {
        int rc = APP->tap ? APP->tap(a1) : -1;
        if (APP->tick) APP->tick();
        reply(rc == 0 ? "OK TAP" : "ERR unknown widget");
    } else if (strcmp(cmd, "SET") == 0 && a1 && a2) {
        int32_t v = 0;
        if (arg_i32(a2, &v) != 0) {
            reply("ERR bad value");
        } else {
            int rc = APP->set_widget ? APP->set_widget(a1, v) : -1;
            if (APP->tick) APP->tick();
            reply(rc == 0 ? "OK SET" : "ERR unknown widget");
        }
    } else if (strcmp(cmd, "WIDGETS?") == 0) {
        char buf[512] = { 0 };
        if (APP->widgets) APP->widgets(buf, sizeof(buf));
        char out[560];
        snprintf(out, sizeof(out), "WIDGETS %s", buf);
        reply(out);
    } else if (strcmp(cmd, "STATE?") == 0) {
        if (APP->tick) APP->tick();
        char buf[512] = { 0 };
        if (APP->state) APP->state(buf, sizeof(buf));
        char out[560];
        snprintf(out, sizeof(out), "STATE %s", buf);
        reply(out);
    } else if (strcmp(cmd, "SNAP") == 0 && a1) {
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
    for (int i = 1; i < argc; i++) {
        if (strcmp(argv[i], "--pipe") == 0) g_pipe = 1;
    }

    lv_init();
    lv_display_t *disp = port_sdl_init(APP->width, APP->height, APP->title);
    if (!disp) return 1;

    APP->init(disp);
    printf("[sim] %s %dx%d ready%s\n", APP->title, APP->width, APP->height,
           g_pipe ? " (pipe)" : "");
    fflush(stdout);

    unsigned char prev[SDL_NUM_SCANCODES];
    memset(prev, 0, sizeof(prev));

    while (g_running) {
        SDL_Event ev;
        while (SDL_PollEvent(&ev)) {
            if (ev.type == SDL_QUIT) g_running = 0;
        }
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
        APP->tick();
        SDL_Delay(5);
    }

    printf("[sim] bye\n");
    return 0;
}
