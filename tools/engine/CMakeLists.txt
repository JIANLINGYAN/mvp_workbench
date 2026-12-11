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
set(EXAMPLE     ${WB_ROOT}/examples/KnobDash)
set(LVGL_DIR    ${ENGINE_ROOT}/vendor/lvgl)

if(NOT EXISTS ${MW_ROOT}/CMakeLists.txt)
  message(FATAL_ERROR "middleware/ not found at ${MW_ROOT}")
endif()
if(NOT EXISTS ${EXAMPLE}/contract/contract.json)
  message(FATAL_ERROR "example not found at ${EXAMPLE}")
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
add_executable(sim_sdl
  host/sim_main.c
  host/png_write.c
  port/sdl/port_sdl.c
  ${EXAMPLE}/src/app_rules.c
  ${EXAMPLE}/src/ui_knobdash.c
  ${GEN_DIR}/contract_gen.c
)
target_include_directories(sim_sdl PRIVATE
  ${ENGINE_ROOT}
  ${ENGINE_ROOT}/port/sdl
  ${LVGL_DIR}
  ${CMAKE_BINARY_DIR}/gen
  ${MW_ROOT}/include
  ${EXAMPLE}/src
)
# Static link order: dependents first, LVGL last (it provides the symbols
# the adapter and the page use).
target_link_libraries(sim_sdl PRIVATE
  aiui::lvgl
  aiui::host
  aiui::aiui
  lvgl
)
if(NOT WIN32)
  target_link_libraries(sim_sdl PRIVATE m)
endif()

install(TARGETS sim_sdl RUNTIME DESTINATION .)
