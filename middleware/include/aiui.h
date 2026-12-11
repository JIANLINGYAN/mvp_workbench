#ifndef AIUI_H
#define AIUI_H

/* aiui — a small, portable MVP middleware for embedded UIs.
 *
 *   contract (generated)  ->  aiui/schema.h
 *   bus                   ->  aiui/bus.h
 *   wire format           ->  aiui/protocol.h
 *   test harness          ->  aiui/scenario.h
 *   OS / libc port        ->  aiui/port.h
 *   optional LVGL adapter ->  aiui/lvgl_view.h
 *
 * The core has no OS, libc or LVGL dependency; only the port file and the
 * optional LVGL adapter talk to the outside world.
 */

#include "aiui/backend.h"
#include "aiui/bus.h"
#include "aiui/config.h"
#include "aiui/port.h"
#include "aiui/protocol.h"
#include "aiui/scenario.h"
#include "aiui/schema.h"
#include "aiui/types.h"
#include "aiui/version.h"

#endif /* AIUI_H */
