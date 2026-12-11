/* Optional stdio layer: file loading + a stdout report sink.
 * Compiled only when AIUI_WITH_STDIO=1 (the default on hosted builds).
 * A bare-metal target never links this file. */
#include "aiui/port.h"
#include "aiui/scenario.h"

#include <stdio.h>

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

void aiui_report_stdout(void *ctx, const char *text)
{
    (void)ctx;
    fputs(text, stdout);
    fflush(stdout);
}
