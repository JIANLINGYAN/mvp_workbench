#include "app_types.h"
#include "mvp_str.h"

/* Lives in the domain layer so the presenter and the script runner can link
 * without dragging in LVGL or the imported UI tree. */
const char * nav_policy_name(nav_unload_policy_t p)
{
    return p == NAV_UNLOAD_HIDE ? "HIDE" : "DEL";
}

nav_unload_policy_t nav_policy_from_name(const char * name)
{
    if (!name) return NAV_UNLOAD_DEL;
    return mvp_streq_icase(name, "HIDE") ? NAV_UNLOAD_HIDE : NAV_UNLOAD_DEL;
}
