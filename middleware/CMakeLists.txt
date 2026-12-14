cmake_minimum_required(VERSION 3.16)
project(aiui VERSION 0.3.0 LANGUAGES C)

include(GNUInstallDirs)
include(CMakePackageConfigHelpers)

option(AIUI_WITH_HOST_PORT "Build the hosted port + stdio scenario loader" ON)
option(AIUI_WITH_BARE_PORT "Build the bare-metal static-pool port" OFF)
option(AIUI_WITH_LVGL      "Build the optional LVGL view adapter" OFF)
option(AIUI_BUILD_TESTS    "Build the host test suite" OFF)
set(AIUI_LVGL_ROOT "" CACHE PATH "LVGL source root")
set(AIUI_LVGL_CONF_DIR "" CACHE PATH "Directory that contains lv_conf.h")

# --- core: no OS, no libc, no LVGL ---------------------------------------
add_library(aiui STATIC
    src/bus.c
    src/schema.c
    src/scenario.c
    src/protocol.c
)
add_library(aiui::aiui ALIAS aiui)
target_include_directories(aiui PUBLIC
    $<BUILD_INTERFACE:${CMAKE_CURRENT_SOURCE_DIR}/include>
    $<INSTALL_INTERFACE:${CMAKE_INSTALL_INCLUDEDIR}>
)
target_compile_features(aiui PUBLIC c_std_99)
if(MSVC)
    target_compile_options(aiui PRIVATE /W4)
else()
    target_compile_options(aiui PRIVATE -Wall -Wextra -Werror -pedantic)
endif()

# --- hosted port ----------------------------------------------------------
if(AIUI_WITH_HOST_PORT)
    add_library(aiui_host STATIC src/port_host.c src/scenario_stdio.c)
    add_library(aiui::host ALIAS aiui_host)
    target_link_libraries(aiui_host PUBLIC aiui)
    target_compile_definitions(aiui_host PUBLIC AIUI_WITH_STDIO=1)
    if(NOT WIN32)
        find_package(Threads REQUIRED)
        target_link_libraries(aiui_host PUBLIC Threads::Threads)
    endif()
endif()

# --- bare-metal port ------------------------------------------------------
if(AIUI_WITH_BARE_PORT)
    add_library(aiui_bare STATIC src/port_bare.c)
    add_library(aiui::bare ALIAS aiui_bare)
    target_link_libraries(aiui_bare PUBLIC aiui)
    target_compile_definitions(aiui_bare PUBLIC AIUI_WITH_STDIO=0)
endif()

# --- optional LVGL adapter ------------------------------------------------
if(AIUI_WITH_LVGL)
    if(NOT AIUI_LVGL_ROOT)
        message(FATAL_ERROR "AIUI_WITH_LVGL=ON requires -DAIUI_LVGL_ROOT=<lvgl>")
    endif()
    add_library(aiui_lvgl STATIC src/lvgl_view.c src/ui_data.c)
    add_library(aiui::lvgl ALIAS aiui_lvgl)
    target_link_libraries(aiui_lvgl PUBLIC aiui)
    # PRIVATE: consumers get LVGL through their own lvgl target; exporting a
    # source-tree include path would break the install export.
    target_include_directories(aiui_lvgl PRIVATE ${AIUI_LVGL_ROOT} ${AIUI_LVGL_CONF_DIR})
    target_compile_definitions(aiui_lvgl PUBLIC LV_CONF_INCLUDE_SIMPLE)
endif()

# --- install --------------------------------------------------------------
install(TARGETS aiui
    EXPORT aiuiTargets
    ARCHIVE DESTINATION ${CMAKE_INSTALL_LIBDIR}
)
if(AIUI_WITH_HOST_PORT)
    install(TARGETS aiui_host EXPORT aiuiTargets ARCHIVE DESTINATION ${CMAKE_INSTALL_LIBDIR})
endif()
if(AIUI_WITH_BARE_PORT)
    install(TARGETS aiui_bare EXPORT aiuiTargets ARCHIVE DESTINATION ${CMAKE_INSTALL_LIBDIR})
endif()
if(AIUI_WITH_LVGL)
    install(TARGETS aiui_lvgl EXPORT aiuiTargets ARCHIVE DESTINATION ${CMAKE_INSTALL_LIBDIR})
endif()

install(DIRECTORY include/ DESTINATION ${CMAKE_INSTALL_INCLUDEDIR})
install(PROGRAMS generator/gen_contract.py DESTINATION ${CMAKE_INSTALL_DATADIR}/aiui/tools)

configure_package_config_file(
    cmake/aiuiConfig.cmake.in
    "${CMAKE_CURRENT_BINARY_DIR}/aiuiConfig.cmake"
    INSTALL_DESTINATION ${CMAKE_INSTALL_LIBDIR}/cmake/aiui
)
write_basic_package_version_file(
    "${CMAKE_CURRENT_BINARY_DIR}/aiuiConfigVersion.cmake"
    VERSION ${PROJECT_VERSION}
    COMPATIBILITY SameMajorVersion
)
install(FILES
    "${CMAKE_CURRENT_BINARY_DIR}/aiuiConfig.cmake"
    "${CMAKE_CURRENT_BINARY_DIR}/aiuiConfigVersion.cmake"
    DESTINATION ${CMAKE_INSTALL_LIBDIR}/cmake/aiui
)
install(EXPORT aiuiTargets
    NAMESPACE aiui::
    DESTINATION ${CMAKE_INSTALL_LIBDIR}/cmake/aiui
)

if(AIUI_BUILD_TESTS)
    enable_testing()
    add_executable(aiui_test_protocol tests/test_protocol.c)
    target_link_libraries(aiui_test_protocol PRIVATE aiui)
    add_executable(aiui_test_bus tests/test_bus.c)
    target_link_libraries(aiui_test_bus PRIVATE aiui)
    add_test(NAME protocol COMMAND aiui_test_protocol)
    add_test(NAME bus COMMAND aiui_test_bus)

    # --- data-driven UI loader tests (need LVGL 9.5.0 + its lv_conf.h) ------
    if(AIUI_WITH_LVGL)
        if(NOT AIUI_WITH_HOST_PORT)
            message(FATAL_ERROR "AIUI_BUILD_TESTS with LVGL requires AIUI_WITH_HOST_PORT=ON")
        endif()
        file(GLOB_RECURSE AIUI_LVGL_SOURCES CONFIGURE_DEPENDS "${AIUI_LVGL_ROOT}/src/*.c")
        add_library(aiui_lvgl_core STATIC ${AIUI_LVGL_SOURCES})
        target_include_directories(aiui_lvgl_core PUBLIC ${AIUI_LVGL_ROOT} ${AIUI_LVGL_CONF_DIR})
        target_compile_definitions(aiui_lvgl_core PUBLIC LV_CONF_INCLUDE_SIMPLE)
        if(NOT MSVC)
            target_compile_options(aiui_lvgl_core PRIVATE -w)
        endif()

        add_executable(aiui_test_ui_data tests/test_ui_data.c)
        # aiui_host (the port) goes last so bus/lvgl_view port symbols resolve
        target_link_libraries(aiui_test_ui_data PRIVATE aiui_lvgl aiui_lvgl_core aiui aiui_host)
        target_include_directories(aiui_test_ui_data PRIVATE ${AIUI_LVGL_ROOT} ${AIUI_LVGL_CONF_DIR})
        target_compile_definitions(aiui_test_ui_data PRIVATE
            LV_CONF_INCLUDE_SIMPLE
            AIUI_UI_FIXTURE_DIR="${CMAKE_CURRENT_SOURCE_DIR}/tests/fixtures"
            AIUI_UI_EXTRA_FIXTURE="${CMAKE_CURRENT_SOURCE_DIR}/tests/python/fixtures/ui_bin/ui.bin")
        if(NOT MSVC)
            target_compile_options(aiui_test_ui_data PRIVATE -Wall -Wextra -Werror -pedantic)
            target_link_libraries(aiui_test_ui_data PRIVATE m pthread)
        endif()
        add_test(NAME ui_data COMMAND aiui_test_ui_data)
    endif()
endif()
