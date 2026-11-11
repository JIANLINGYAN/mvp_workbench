cmake_minimum_required(VERSION 3.16)
project(@PROJECT@_ui_bundle C)

set(CMAKE_C_STANDARD 11)
set(CMAKE_C_STANDARD_REQUIRED ON)
set(BUNDLE_ROOT ${CMAKE_CURRENT_SOURCE_DIR})

# Bundle metadata (informational)
# LVGL version : @LVGL_VERSION@
# Display      : @WIDTH@ x @HEIGHT@
# Color depth  : @COLOR_DEPTH@

if(NOT SDL2_DIR AND DEFINED ENV{SDL2_DIR})
  set(SDL2_DIR "$ENV{SDL2_DIR}")
endif()
if(SDL2_DIR)
  file(TO_CMAKE_PATH "${SDL2_DIR}" SDL2_DIR)
endif()

set(_SDL2_INC "${SDL2_DIR}/include")
set(_SDL2_INC_ARCH "${SDL2_DIR}/include/x86_64-linux-gnu")
if(NOT EXISTS "${_SDL2_INC}/SDL2/SDL.h")
  set(_SDL2_INC "/usr/include")
  set(_SDL2_INC_ARCH "")
endif()
if(NOT SDL2_LIBRARY)
  if(EXISTS "${SDL2_DIR}/lib/libSDL2.dll.a")
    set(SDL2_LIBRARY "${SDL2_DIR}/lib/libSDL2.dll.a")
  elseif(EXISTS "${SDL2_DIR}/lib/libSDL2.so")
    set(SDL2_LIBRARY "${SDL2_DIR}/lib/libSDL2.so")
  elseif(EXISTS "${SDL2_DIR}/lib/libSDL2.a")
    set(SDL2_LIBRARY "${SDL2_DIR}/lib/libSDL2.a")
  else()
    set(SDL2_LIBRARY "SDL2")
  endif()
endif()
file(TO_CMAKE_PATH "${SDL2_LIBRARY}" SDL2_LIBRARY)

set(LV_CONF_PATH "${BUNDLE_ROOT}/lv_conf.h" CACHE STRING "" FORCE)
add_subdirectory(${BUNDLE_ROOT}/lvgl lvgl_build)
target_include_directories(lvgl PUBLIC ${BUNDLE_ROOT} ${_SDL2_INC} ${_SDL2_INC_ARCH})
target_compile_definitions(lvgl PUBLIC LV_CONF_INCLUDE_SIMPLE SDL_MAIN_HANDLED)
target_link_libraries(lvgl PUBLIC ${SDL2_LIBRARY})

add_subdirectory(${BUNDLE_ROOT}/ui ui_build)
# Generated C is split into layer directories. The flat glob keeps bundles
# exported from a pre-S2 project buildable.
file(GLOB _MVP_SOURCES CONFIGURE_DEPENDS
  "${BUNDLE_ROOT}/mvp/domain/*.c"
  "${BUNDLE_ROOT}/mvp/model/*.c"
  "${BUNDLE_ROOT}/mvp/presenter/*.c"
  "${BUNDLE_ROOT}/mvp/view/*.c"
  "${BUNDLE_ROOT}/mvp/*.c"
)
set(_MVP_INCLUDES
  ${BUNDLE_ROOT}/mvp
  ${BUNDLE_ROOT}/mvp/domain
  ${BUNDLE_ROOT}/mvp/model
  ${BUNDLE_ROOT}/mvp/presenter
  ${BUNDLE_ROOT}/mvp/view
)
file(GLOB _RUNTIME_SOURCES CONFIGURE_DEPENDS "${BUNDLE_ROOT}/runtime/*.c")
target_include_directories(ui PUBLIC
  ${BUNDLE_ROOT}
  ${BUNDLE_ROOT}/lvgl
  ${BUNDLE_ROOT}/runtime
  ${_MVP_INCLUDES}
  ${BUNDLE_ROOT}/ui
  ${_SDL2_INC} ${_SDL2_INC_ARCH}
)
target_sources(ui PRIVATE ${_RUNTIME_SOURCES} ${_MVP_SOURCES})
target_link_libraries(ui PUBLIC lvgl)

add_executable(sim_sdl
  ${BUNDLE_ROOT}/host/main_sdl.c
  ${BUNDLE_ROOT}/port/sdl/port_sdl.c)
target_include_directories(sim_sdl PRIVATE
  ${BUNDLE_ROOT} ${BUNDLE_ROOT}/port/sdl ${BUNDLE_ROOT}/host
  ${BUNDLE_ROOT}/runtime ${_MVP_INCLUDES} ${BUNDLE_ROOT}/ui
  ${BUNDLE_ROOT}/lvgl ${_SDL2_INC} ${_SDL2_INC_ARCH})
target_link_libraries(sim_sdl PRIVATE ui lvgl ${SDL2_LIBRARY})
target_compile_definitions(sim_sdl PRIVATE SDL_MAIN_HANDLED)

add_executable(sim_script
  ${BUNDLE_ROOT}/host/main_script.c
  ${BUNDLE_ROOT}/port/sdl/port_sdl.c)
target_include_directories(sim_script PRIVATE
  ${BUNDLE_ROOT} ${BUNDLE_ROOT}/port/sdl ${BUNDLE_ROOT}/host
  ${BUNDLE_ROOT}/runtime ${_MVP_INCLUDES} ${BUNDLE_ROOT}/ui
  ${BUNDLE_ROOT}/lvgl ${_SDL2_INC} ${_SDL2_INC_ARCH})
target_link_libraries(sim_script PRIVATE ui lvgl ${SDL2_LIBRARY})
target_compile_definitions(sim_script PRIVATE SDL_MAIN_HANDLED)

if(WIN32 OR MINGW)
  foreach(t sim_sdl sim_script)
    set_target_properties(${t} PROPERTIES WIN32_EXECUTABLE FALSE)
    target_link_options(${t} PRIVATE -mconsole -Wl,-subsystem,console)
    target_link_libraries(${t} PRIVATE mingw32 ${SDL2_LIBRARY} winmm imm32 version setupapi)
  endforeach()
else()
  target_link_libraries(sim_sdl PRIVATE m pthread)
  target_link_libraries(sim_script PRIVATE m pthread)
endif()

if(EXISTS "${BUNDLE_ROOT}/mvp/transitions.csv")
  configure_file(${BUNDLE_ROOT}/mvp/transitions.csv
                 ${CMAKE_BINARY_DIR}/tests/transitions.csv COPYONLY)
elseif(EXISTS "${BUNDLE_ROOT}/tests/transitions.csv")
  configure_file(${BUNDLE_ROOT}/tests/transitions.csv
                 ${CMAKE_BINARY_DIR}/tests/transitions.csv COPYONLY)
endif()
