/*
 * 可选的 stdio 辅助层：读文件 + 往 stdout 打报告。
 *
 * 只有定义了 AIUI_WITH_STDIO=1（host 构建的默认值）时才会编译。
 * 裸机目标永远不链接这个文件——核心 runner 本身不需要文件系统。
 */

/* Optional stdio layer: file loading + a stdout report sink.
 * Compiled only when AIUI_WITH_STDIO=1 (the default on hosted builds).
 * A bare-metal target never links this file. */
#include "aiui/port.h"
#include "aiui/scenario.h"

#include <stdio.h>

/* 把整个文件读进内存（末尾补 NUL）。
 * 先 fseek/ftell 拿长度，再一次性 fread；用 aiui_port_alloc 分配，
 * 这样"谁来分配"仍然由端口层决定。 */
static char *read_all(const char *path, size_t *len)
{
    FILE *f = fopen(path, "rb");
    long n;
    char *buf;
    size_t got;

    if (!f) return 0;
    if (fseek(f, 0, SEEK_END) != 0) {
        fclose(f);
        return 0;
    }
    n = ftell(f);
    if (n < 0) {
        fclose(f);
        return 0;
    }
    if (fseek(f, 0, SEEK_SET) != 0) {
        fclose(f);
        return 0;
    }
    buf = (char *)aiui_port_alloc((size_t)n + 1u);
    if (!buf) {
        fclose(f);
        return 0;
    }
    got = fread(buf, 1, (size_t)n, f);
    buf[got] = '\0';
    fclose(f);
    *len = got;
    return buf;
}

/* 读文件 -> 调用 buffer 版 M runner -> 释放缓冲。 */
int aiui_run_m_file(const char *path, const aiui_app_hooks *hooks, const aiui_report *rep)
{
    size_t len = 0;
    char *buf = read_all(path, &len);
    int rc;
    if (!buf) {
        aiui_port_log("aiui: cannot open scenario\n");
        return 1;
    }
    rc = aiui_run_m_buffer(buf, len, hooks, rep);
    aiui_port_free(buf);
    return rc;
}

/* 读文件 -> 调用 buffer 版 V runner -> 释放缓冲。 */
int aiui_run_v_file(const char *path, const aiui_backend *be, const aiui_report *rep)
{
    size_t len = 0;
    char *buf = read_all(path, &len);
    int rc;
    if (!buf) {
        aiui_port_log("aiui: cannot open scenario\n");
        return 1;
    }
    rc = aiui_run_v_buffer(buf, len, be, rep);
    aiui_port_free(buf);
    return rc;
}

/* 把报告写到 stdout 并立即 flush。
 * flush 是为了让 MCP/父进程能马上读到，而不是等缓冲区满。 */
void aiui_report_stdout(void *ctx, const char *text)
{
    (void)ctx;
    fputs(text, stdout);
    fflush(stdout);
}
