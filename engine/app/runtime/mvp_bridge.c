#include "mvp_view_api.h"
#include "view_apply.h"
#include "mvp_view.h"

/* View-layer bridge: the only place that turns a pure-C model refresh into
 * LVGL widget updates. io_view.h and view_display.h are optional (generated
 * from the IR / the IO contract), so older projects still link.
 */
#if defined(__has_include)
#  if __has_include("io_view.h")
#    include "io_view.h"
#    define HAVE_IO_VIEW 1
#  endif
#  if __has_include("view_display.h")
#    include "view_display.h"
#    define HAVE_VIEW_DISPLAY 1
#  endif
#endif

void mvp_view_refresh(const app_model_t * m)
{
    /* Generated model->widget bindings (from the IR's displayBinds) first,
     * then the user's own hook (view_apply.c). */
#ifdef HAVE_VIEW_DISPLAY
    mvp_view_display_apply(m);
#endif
    view_apply(m);
#ifdef HAVE_IO_VIEW
    io_view_apply(mvp_view_ui(), m);
#endif
}
