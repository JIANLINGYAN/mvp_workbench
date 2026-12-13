# aiui_sim.cmake — build a generated project's SDL simulator and tests.
#
# Inputs (cache variables, set by sim/CMakeLists.txt):
#   AIUI_ROOT            component root (contains middleware/, middleware/tooling/engine/)
#   AIUI_PROJECT         generated project root
#   AIUI_LVGL_DIR        LVGL source root (9.5.0)
#   AIUI_LVGL_CONF_DIR   directory containing lv_conf.h
#   AIUI_SDL2_DIR        optional prefix with include/SDL2 and lib/libSDL2*
#
# Usage:
#   include("${AIUI_ROOT}/middleware/tooling/engine/aiui_sim.cmake")
#   aiui_sim_add(sim_sdl)
#   aiui_test_add(test_contract app/src/model.c ...)

set(AIUI_CORE_SOURCES
  "${AIUI_ROOT}/middleware/src/bus.c"
  "${AIUI_ROOT}/middleware/src/schema.c"
  "${AIUI_ROOT}/middleware/src/scenario.c"
  "${AIUI_ROOT}/middleware/src/protocol.c"
)

function(aiui_find_sdl2)
  if(TARGET aiui_sdl2)
    return()
  endif()

  # 1) explicit prefix (portable sysroot or vendor dir)
  set(_prefix "${AIUI_SDL2_DIR}")
  if(_prefix)
    file(TO_CMAKE_PATH "${_prefix}" _prefix)
    set(_include "")
    set(_lib "")
    foreach(candidate
        "${_prefix}/include/SDL2/SDL.h"
        "${_prefix}/usr/include/SDL2/SDL.h")
      if(EXISTS "${candidate}")
        get_filename_component(_include "${candidate}" DIRECTORY)
        get_filename_component(_include "${_include}" DIRECTORY)
        break()
      endif()
    endforeach()
    foreach(candidate
        "${_prefix}/lib/libSDL2.so"
        "${_prefix}/lib/libSDL2.a"
        "${_prefix}/lib/x86_64-linux-gnu/libSDL2.so"
        "${_prefix}/usr/lib/x86_64-linux-gnu/libSDL2.so"
        "${_prefix}/lib/libSDL2-2.0.so.0"
        "${_prefix}/usr/lib/x86_64-linux-gnu/libSDL2-2.0.so.0")
      if(EXISTS "${candidate}")
        set(_lib "${candidate}")
        break()
      endif()
    endforeach()
    if(_include AND _lib)
      add_library(aiui_sdl2 UNKNOWN IMPORTED GLOBAL)
      set_target_properties(aiui_sdl2 PROPERTIES
        IMPORTED_LOCATION "${_lib}"
        INTERFACE_INCLUDE_DIRECTORIES "${_include}")
      if(NOT WIN32)
        target_link_options(aiui_sdl2 INTERFACE "-Wl,--allow-shlib-undefined")
      endif()
      message(STATUS "aiui: SDL2 ${_lib}")
      return()
    endif()
  endif()

  # 2) system package
  find_package(SDL2 QUIET)
  if(TARGET SDL2::SDL2)
    add_library(aiui_sdl2 ALIAS SDL2::SDL2)
  elseif(TARGET SDL2::SDL2-static)
    add_library(aiui_sdl2 ALIAS SDL2::SDL2-static)
  else()
    message(FATAL_ERROR
      "SDL2 not found. Install libsdl2-dev or pass -DAIUI_SDL2_DIR=<prefix>.")
  endif()
endfunction()

function(aiui_require_lvgl)
  if(TARGET aiui_lvgl)
    return()
  endif()
  if(NOT AIUI_LVGL_DIR OR NOT EXISTS "${AIUI_LVGL_DIR}/lvgl.h")
    message(FATAL_ERROR "AIUI_LVGL_DIR is not an LVGL source tree: '${AIUI_LVGL_DIR}'")
  endif()
  if(NOT AIUI_LVGL_CONF_DIR OR NOT EXISTS "${AIUI_LVGL_CONF_DIR}/lv_conf.h")
    message(FATAL_ERROR "AIUI_LVGL_CONF_DIR must contain lv_conf.h: '${AIUI_LVGL_CONF_DIR}'")
  endif()

  aiui_find_sdl2()
  file(GLOB_RECURSE _lvgl_sources "${AIUI_LVGL_DIR}/src/*.c")
  add_library(aiui_lvgl STATIC ${_lvgl_sources})
  target_include_directories(aiui_lvgl PUBLIC "${AIUI_LVGL_DIR}" "${AIUI_LVGL_CONF_DIR}")
  target_compile_definitions(aiui_lvgl PUBLIC LV_CONF_INCLUDE_SIMPLE SDL_MAIN_HANDLED)
  target_link_libraries(aiui_lvgl PUBLIC aiui_sdl2)
  if(NOT WIN32)
    target_link_libraries(aiui_lvgl PUBLIC m pthread)
  endif()
endfunction()

function(aiui_require_core)
  if(TARGET aiui_core)
    return()
  endif()
  add_library(aiui_core STATIC ${AIUI_CORE_SOURCES} "${AIUI_ROOT}/middleware/src/port_host.c")
  set_source_files_properties("${AIUI_ROOT}/middleware/src/port_host.c"
    PROPERTIES COMPILE_DEFINITIONS "AIUI_WEAK=")
  find_package(Threads REQUIRED)
  target_link_libraries(aiui_core PUBLIC Threads::Threads)
  target_include_directories(aiui_core PUBLIC "${AIUI_ROOT}/middleware/include")
  target_compile_definitions(aiui_core PUBLIC AIUI_STATE_CACHE=1 AIUI_WITH_STDIO=0)
  target_compile_features(aiui_core PUBLIC c_std_99)

  aiui_require_lvgl()
  add_library(aiui_lvgl_view STATIC "${AIUI_ROOT}/middleware/src/lvgl_view.c")
  target_include_directories(aiui_lvgl_view PUBLIC "${AIUI_ROOT}/middleware/include")
  target_link_libraries(aiui_lvgl_view PUBLIC aiui_core aiui_lvgl)
  target_compile_definitions(aiui_lvgl_view PUBLIC LV_CONF_INCLUDE_SIMPLE)
endfunction()

function(aiui_project_sources out)
  file(GLOB _ui "${AIUI_PROJECT}/ui/src/*.c" "${AIUI_PROJECT}/ui/src/screens/*.c")
  file(GLOB _app "${AIUI_PROJECT}/app/src/*.c")
  set(${out} ${_ui} ${_app} "${AIUI_PROJECT}/contract/gen/aiui/contract_gen.c" PARENT_SCOPE)
endfunction()

function(aiui_sim_add target)
  aiui_require_core()
  aiui_project_sources(_project_sources)
  add_executable(${target}
    "${AIUI_ROOT}/middleware/tooling/engine/host/sim_main.c"
    "${AIUI_ROOT}/middleware/tooling/engine/host/png_write.c"
    "${AIUI_ROOT}/middleware/tooling/engine/port/sdl/port_sdl.c"
    "${AIUI_PROJECT}/sim/sim_app.c"
    ${_project_sources}
  )
  target_include_directories(${target} PRIVATE
    "${AIUI_ROOT}/middleware/include"
    "${AIUI_ROOT}/middleware/tooling/engine/review"
    "${AIUI_ROOT}/middleware/tooling/engine/host"
    "${AIUI_ROOT}/middleware/tooling/engine/port/sdl"
    "${AIUI_PROJECT}/app/include"
    "${AIUI_PROJECT}/ui/include"
    "${AIUI_PROJECT}/contract/gen"
    "${AIUI_LVGL_DIR}"
    "${AIUI_LVGL_CONF_DIR}")
  target_link_libraries(${target} PRIVATE aiui_lvgl_view aiui_core aiui_lvgl aiui_sdl2)
  if(NOT WIN32)
    target_link_libraries(${target} PRIVATE m pthread dl)
  endif()
  target_compile_options(${target} PRIVATE -Wall -Wextra -Werror)
endfunction()

function(aiui_review_add target)
  aiui_require_core()
  aiui_project_sources(_project_sources)
  add_executable(${target}
    "${AIUI_ROOT}/middleware/tooling/engine/review/review_main.c"
    "${AIUI_ROOT}/middleware/tooling/engine/review/review_panel.c"
    "${AIUI_ROOT}/middleware/tooling/engine/host/png_write.c"
    "${AIUI_ROOT}/middleware/tooling/engine/port/sdl/port_sdl.c"
    "${AIUI_PROJECT}/sim/sim_app.c"
    ${_project_sources}
  )
  target_include_directories(${target} PRIVATE
    "${AIUI_ROOT}/middleware/include"
    "${AIUI_ROOT}/middleware/tooling/engine/review"
    "${AIUI_ROOT}/middleware/tooling/engine/host"
    "${AIUI_ROOT}/middleware/tooling/engine/port/sdl"
    "${AIUI_PROJECT}/app/include"
    "${AIUI_PROJECT}/ui/include"
    "${AIUI_PROJECT}/contract/gen"
    "${AIUI_LVGL_DIR}"
    "${AIUI_LVGL_CONF_DIR}")
  target_link_libraries(${target} PRIVATE aiui_lvgl_view aiui_core aiui_lvgl aiui_sdl2)
  if(NOT WIN32)
    target_link_libraries(${target} PRIVATE m pthread dl)
  endif()
  target_compile_options(${target} PRIVATE -Wall -Wextra -Werror)
endfunction()

function(aiui_test_add target)
  aiui_require_core()
  aiui_project_sources(_project_sources)
  add_executable(${target} ${ARGN} ${_project_sources} "${AIUI_PROJECT}/tests/test_display.c")
  target_include_directories(${target} PRIVATE
    "${AIUI_ROOT}/middleware/include"
    "${AIUI_ROOT}/middleware/tooling/engine/review"
    "${AIUI_ROOT}/middleware/tooling/engine/host"
    "${AIUI_ROOT}/middleware/tooling/engine/port/sdl"
    "${AIUI_PROJECT}/app/include"
    "${AIUI_PROJECT}/ui/include"
    "${AIUI_PROJECT}/contract/gen"
    "${AIUI_LVGL_DIR}"
    "${AIUI_LVGL_CONF_DIR}")
  target_link_libraries(${target} PRIVATE aiui_lvgl_view aiui_core aiui_lvgl aiui_sdl2)
  if(NOT WIN32)
    target_link_libraries(${target} PRIVATE m pthread dl)
  endif()
  target_compile_options(${target} PRIVATE -Wall -Wextra -Werror)
endfunction()
