cmake_minimum_required(VERSION 3.16)
project(@PROJECT@_mvp C)

set(CMAKE_C_STANDARD 11)
set(CMAKE_C_STANDARD_REQUIRED ON)

set(MVP_ROOT ${CMAKE_CURRENT_SOURCE_DIR})

# Bundle metadata (informational)
# LVGL version : @LVGL_VERSION@ (provided by integrator via -DLVGL_DIR=...)
# Display      : @WIDTH@ x @HEIGHT@
# Color depth  : @COLOR_DEPTH@

if(NOT LVGL_DIR)
  message(FATAL_ERROR
    "Portable MVP needs an existing LVGL 9.x tree.\n"
    "  cmake -S . -B build -DLVGL_DIR=/path/to/lvgl")
endif()
file(TO_CMAKE_PATH "${LVGL_DIR}" LVGL_DIR)
if(NOT EXISTS "${LVGL_DIR}/lvgl.h" AND NOT EXISTS "${LVGL_DIR}/lvgl/lvgl.h")
  message(FATAL_ERROR "LVGL_DIR=${LVGL_DIR} does not look like an LVGL tree (no lvgl.h)")
endif()

set(LV_CONF_PATH "${MVP_ROOT}/lv_conf.h" CACHE STRING "" FORCE)
# A portable component needs the LVGL *library* only. LVGL's desktop CMake
# glues demos, examples and ThorVG in by default; those are hundreds of
# objects the firmware will never link (and ThorVG is a C++ dependency).
set(CONFIG_LV_BUILD_DEMOS OFF CACHE BOOL "" FORCE)
set(CONFIG_LV_BUILD_EXAMPLES OFF CACHE BOOL "" FORCE)
set(CONFIG_LV_USE_THORVG_INTERNAL OFF CACHE BOOL "" FORCE)
add_subdirectory(${LVGL_DIR} lvgl_build)
target_include_directories(lvgl PUBLIC ${MVP_ROOT})
target_compile_definitions(lvgl PUBLIC LV_CONF_INCLUDE_SIMPLE)

add_subdirectory(${MVP_ROOT}/ui ui_build)

set(_MVP_INCLUDES
  ${MVP_ROOT}
  ${MVP_ROOT}/mvp
  ${MVP_ROOT}/mvp/domain
  ${MVP_ROOT}/mvp/model
  ${MVP_ROOT}/mvp/presenter
  ${MVP_ROOT}/mvp/view
  ${MVP_ROOT}/runtime
  ${MVP_ROOT}/user
  ${MVP_ROOT}/ui
  ${LVGL_DIR}
)

file(GLOB _MVP_SOURCES CONFIGURE_DEPENDS
  "${MVP_ROOT}/mvp/*.c"
  "${MVP_ROOT}/mvp/domain/*.c"
  "${MVP_ROOT}/mvp/model/*.c"
  "${MVP_ROOT}/mvp/presenter/*.c"
  "${MVP_ROOT}/mvp/view/*.c"
)
file(GLOB _RUNTIME_SOURCES CONFIGURE_DEPENDS "${MVP_ROOT}/runtime/*.c")
file(GLOB _USER_SOURCES CONFIGURE_DEPENDS "${MVP_ROOT}/user/*.c")

target_include_directories(ui PUBLIC ${_MVP_INCLUDES})
target_sources(ui PRIVATE ${_MVP_SOURCES} ${_RUNTIME_SOURCES} ${_USER_SOURCES})
target_link_libraries(ui PUBLIC lvgl)
# Firmware artifact name: lib@PROJECT@_mvp.a
set_target_properties(ui PROPERTIES OUTPUT_NAME "@PROJECT@_mvp")
add_library(@PROJECT@_mvp ALIAS ui)

# Headless portable example (memory buffer display, no SDL).
add_executable(@PROJECT@_portable_example
  ${MVP_ROOT}/example/main_portable.c)
target_include_directories(@PROJECT@_portable_example PRIVATE ${_MVP_INCLUDES})
target_link_libraries(@PROJECT@_portable_example PRIVATE ui lvgl)
if(WIN32 OR MINGW)
  set_target_properties(@PROJECT@_portable_example PROPERTIES WIN32_EXECUTABLE FALSE)
  target_link_options(@PROJECT@_portable_example PRIVATE -mconsole -Wl,-subsystem,console)
else()
  target_link_libraries(@PROJECT@_portable_example PRIVATE m)
endif()

message(STATUS "@PROJECT@ portable MVP: LVGL_DIR=${LVGL_DIR}")
