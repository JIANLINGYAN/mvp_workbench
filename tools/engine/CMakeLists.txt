cmake_minimum_required(VERSION 3.16)
project(aiui_sim C)

set(CMAKE_C_STANDARD 11)
set(CMAKE_C_STANDARD_REQUIRED ON)

# ---------------------------------------------------------------------------
# Layout
#   engine/                 this project: LVGL + SDL host + CMake
#   engine/vendor/lvgl      vendored LVGL (9.3.0)
#   middleware/             aiui SDK
#   examples/KnobDash/      the page + the rules that the sim runs
# ---------------------------------------------------------------------------
set(ENGINE_ROOT ${CMAKE_CURRENT_SOURCE_DIR})
set(WB_ROOT     ${ENGINE_ROOT}/../..)
set(MW_ROOT     ${WB_ROOT}/middleware)
# 要仿真哪个 example：-DSIM_EXAMPLE=AA_device
set(SIM_EXAMPLE "KnobDash" CACHE STRING "example directory under examples/")
set(EXAMPLE     ${WB_ROOT}/examples/${SIM_EXAMPLE})
set(LVGL_DIR    ${ENGINE_ROOT}/vendor/lvgl)

if(NOT EXISTS ${MW_ROOT}/CMakeLists.txt)
  message(FATAL_ERROR "middleware/ not found at ${MW_ROOT}")
endif()
if(NOT EXISTS ${EXAMPLE}/contract/contract.json)
  message(FATAL_ERROR "example not found at ${EXAMPLE} (set -DSIM_EXAMPLE=<dir>)")
endif()

# ---------------------------------------------------------------------------
# SDL2: prefer an installed package, then -DSDL2_DIR, then toolchain/sdl2.
# ---------------------------------------------------------------------------
find_package(SDL2 QUIET)
if(TARGET SDL2::SDL2)
  set(AIUI_SDL2 SDL2::SDL2)
elseif(TARGET SDL2::SDL2-static)
  set(AIUI_SDL2 SDL2::SDL2-static)
else()
  if(NOT SDL2_DIR AND DEFINED ENV{SDL2_DIR})
    set(SDL2_DIR "$ENV{SDL2_DIR}")
  endif()
  if(NOT SDL2_DIR)
    set(SDL2_DIR "${WB_ROOT}/tools/toolchain/sdl2")
  endif()
  file(TO_CMAKE_PATH "${SDL2_DIR}" SDL2_DIR)

  set(_sdl_lib "")
  foreach(candidate
      "${SDL2_DIR}/lib/libSDL2.dll.a"
      "${SDL2_DIR}/lib/libSDL2.so"
      "${SDL2_DIR}/lib/libSDL2.a"
      "${SDL2_DIR}/lib/libSDL2-2.0.so.0")
    if(EXISTS "${candidate}")
      set(_sdl_lib "${candidate}")
      break()
    endif()
  endforeach()

  if(NOT EXISTS "${SDL2_DIR}/include/SDL2/SDL.h" OR _sdl_lib STREQUAL "")
    message(FATAL_ERROR
      "SDL2 not found.\n"
      "  install libsdl2-dev, or pass -DSDL2_DIR=<dir with include/SDL2 and lib/libSDL2*>")
  endif()

  add_library(aiui_sdl2 UNKNOWN IMPORTED)
  set_target_properties(aiui_sdl2 PROPERTIES
    IMPORTED_LOCATION "${_sdl_lib}"
    INTERFACE_INCLUDE_DIRECTORIES "${SDL2_DIR}/include")
  set(AIUI_SDL2 aiui_sdl2)
endif()
message(STATUS "SDL2: ${AIUI_SDL2}")

# ---------------------------------------------------------------------------
# LVGL as a plain static lib. We glob the sources instead of using LVGL's own
# CMake so the build is identical on Windows/MinGW and Linux.
# ---------------------------------------------------------------------------
file(GLOB_RECURSE LVGL_SOURCES ${LVGL_DIR}/src/*.c)
add_library(lvgl STATIC ${LVGL_SOURCES})
target_include_directories(lvgl PUBLIC ${LVGL_DIR} ${ENGINE_ROOT})
target_compile_definitions(lvgl PUBLIC LV_CONF_INCLUDE_SIMPLE SDL_MAIN_HANDLED)
target_link_libraries(lvgl PUBLIC ${AIUI_SDL2})
if(NOT WIN32)
  target_link_libraries(lvgl PUBLIC m pthread)
endif()

# ---------------------------------------------------------------------------
# aiui SDK (core + host port + LVGL adapter)
# ---------------------------------------------------------------------------
set(AIUI_WITH_HOST_PORT ON CACHE BOOL "" FORCE)
set(AIUI_WITH_LVGL      ON CACHE BOOL "" FORCE)
set(AIUI_LVGL_ROOT      ${LVGL_DIR} CACHE PATH "" FORCE)
set(AIUI_LVGL_CONF_DIR  ${ENGINE_ROOT} CACHE PATH "" FORCE)
add_subdirectory(${MW_ROOT} ${CMAKE_BINARY_DIR}/aiui)

# ---------------------------------------------------------------------------
# contract.json -> contract_gen.{h,c}
# ---------------------------------------------------------------------------
find_program(AIUI_PYTHON NAMES python3 python REQUIRED)
set(GEN_DIR ${CMAKE_BINARY_DIR}/gen/aiui)
add_custom_command(
  OUTPUT ${GEN_DIR}/contract_gen.c ${GEN_DIR}/contract_gen.h
  COMMAND ${CMAKE_COMMAND} -E make_directory ${GEN_DIR}
  COMMAND ${AIUI_PYTHON} ${MW_ROOT}/tools/gen_contract.py
          ${EXAMPLE}/contract/contract.json ${GEN_DIR}
  DEPENDS ${EXAMPLE}/contract/contract.json ${MW_ROOT}/tools/gen_contract.py
  COMMENT "gen_contract: ${EXAMPLE}/contract/contract.json")

# ---------------------------------------------------------------------------
# sim_sdl: LVGL + SDL window + the example page and rules
# ---------------------------------------------------------------------------
# example 的源码（排除它自己的 main.c：那是 headless 测试入口）
file(GLOB EXAMPLE_SRCS ${EXAMPLE}/src/*.c)
list(REMOVE_ITEM EXAMPLE_SRCS ${EXAMPLE}/src/main.c)

# GUI Guider 等生成器的产物（如果存在）
set(EXAMPLE_GEN_SRCS "")
if(EXISTS ${EXAMPLE}/generated)
  file(GLOB_RECURSE EXAMPLE_GEN_SRCS ${EXAMPLE}/generated/*.c)
endif()

# GUI Guider 2.0.1 用 9.4+ 命名，这里挂一个兼容头（只对需要的 example）
set(EXAMPLE_FORCE_INCLUDE "")
if(EXISTS ${EXAMPLE}/src/gg_compat.h)
  set(EXAMPLE_FORCE_INCLUDE -include ${EXAMPLE}/src/gg_compat.h)
endif()

add_executable(sim_sdl
  host/sim_main.c
  host/png_write.c
  port/sdl/port_sdl.c
  ${EXAMPLE_SRCS}
  ${EXAMPLE_GEN_SRCS}
  ${GEN_DIR}/contract_gen.c
  # 端口实现直接编进可执行文件：静态库顺序在 MinGW/GNU ld 上很容易踩坑
  ${MW_ROOT}/src/port_host.c
)
target_include_directories(sim_sdl PRIVATE
  ${ENGINE_ROOT}
  ${ENGINE_ROOT}/host
  ${ENGINE_ROOT}/port/sdl
  ${LVGL_DIR}
  ${CMAKE_BINARY_DIR}/gen
  ${MW_ROOT}/include
  ${EXAMPLE}/src
)
if(EXISTS ${EXAMPLE}/generated)
  target_include_directories(sim_sdl PRIVATE ${EXAMPLE}/generated)
endif()
if(EXAMPLE_FORCE_INCLUDE)
  target_compile_options(sim_sdl PRIVATE ${EXAMPLE_FORCE_INCLUDE})
endif()
# 端口实现用强符号直接编进可执行文件（MinGW 的 ld 对弱符号+静态库不友好）。
set_source_files_properties(${MW_ROOT}/src/port_host.c
                            PROPERTIES COMPILE_DEFINITIONS "AIUI_WEAK=")

# 生成的图片/字体是几 MB 的数组，别开优化。
if(EXAMPLE_GEN_SRCS)
  set_source_files_properties(${EXAMPLE_GEN_SRCS} PROPERTIES COMPILE_OPTIONS "-O0")
endif()
# Static link order: dependents first, LVGL last (it provides the symbols
# the adapter and the page use).
target_link_libraries(sim_sdl PRIVATE
  aiui::lvgl
  aiui::aiui
  lvgl
)
if(NOT WIN32)
  target_link_libraries(sim_sdl PRIVATE m)
endif()

install(TARGETS sim_sdl RUNTIME DESTINATION .)
