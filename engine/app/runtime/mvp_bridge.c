#include "mvp_view_api.h"
#include "view_apply.h"
#include "mvp_view.h"

/* View-layer bridge: the only place that turns a pure-C model refresh into
 * LVGL widget updates. io_view.h is optional (generated from the IO contract).
 */
#if defined(__has_include)
#  if __has_include("io_view.h")
#    include "io_view.h"
#    define HAVE_IO_VIEW 1
#  endif
#endif

void mvp_view_refresh(const app_model_t * m)
{
    view_apply(m);
#ifdef HAVE_IO_VIEW
    io_view_apply(mvp_view_ui(), m);
#endif
}
