#ifndef AIUI_BUS_H
#define AIUI_BUS_H

#include "aiui/types.h"

/* The one seam between M (pure C) and V (LVGL / fake).
 *
 *   M -> V : subjects. latest-wins and coalesced: dropping an intermediate
 *            value is safe, V only needs the current one.
 *   V -> M : commands and events. ordered and lossless (a real transport
 *            adds seq/ack; the API stays the same).
 *
 * Single-threaded here. On a device the UI task drains states in its tick and
 * producers post into a lock-free ring; see README.md. */

void aiui_bus_init(void);

void aiui_pub_i(aiui_id id, int32_t v);
void aiui_pub_b(aiui_id id, bool v);
void aiui_pub_s(aiui_id id, const char *v);

/* V side: pop one dirty subject, coalesced to its latest value. */
bool aiui_take_state(aiui_state *out);
/* Any side: read the latest value without consuming (assertions). */
bool aiui_latest(aiui_id id, aiui_state *out);

bool aiui_post_cmd(aiui_id id, int32_t arg);
bool aiui_pop_cmd(aiui_cmd *out);
bool aiui_post_event(aiui_id id, int32_t arg);
bool aiui_pop_event(aiui_event *out);

/* Stats: coalesced>0 proves the echo/feedback guard is working. */
unsigned aiui_stat_writes(void);
unsigned aiui_stat_coalesced(void);
unsigned aiui_stat_cmd_overflow(void);

#endif /* AIUI_BUS_H */
