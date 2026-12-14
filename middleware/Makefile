# Prefer the portable toolchain when it has been bootstrapped (tools/ is
# gitignored; a plain host gcc/ar still works when tools/ is absent).
ifeq ($(origin CC),default)
CC        := $(if $(wildcard ../tools/bin/gcc),../tools/bin/gcc,gcc)
endif
ifeq ($(origin AR),default)
AR        := $(if $(wildcard ../tools/sysroot/usr/bin/ar),env LD_LIBRARY_PATH=$(CURDIR)/../tools/sysroot/usr/lib/x86_64-linux-gnu:$(CURDIR)/../tools/sysroot/lib/x86_64-linux-gnu ../tools/sysroot/usr/bin/ar,ar)
endif
BUILD     := build
PREFIX    ?= $(CURDIR)/build/install

# Only needed for the optional LVGL adapter.
LVGL_ROOT ?= ../tools/opt/lvgl-9.5.0
LVGL_CONF ?= tooling/engine

# host | bare | none  (which port library to build)
PORT ?= host
# 1 = also build and install the optional LVGL adapter
LVGL ?= 0

CFLAGS := -std=c99 -O2 -g -Wall -Wextra -Werror -pedantic -Iinclude
CORE   := src/bus.c src/schema.c src/scenario.c src/protocol.c

# Data-driven UI loader test.  Uses the portable toolchain when present (it
# brings the SDL2 headers LVGL 9.5.0's config enables); falls back to $(CC).
UI_CC      ?= $(if $(wildcard ../tools/bin/gcc),../tools/bin/gcc,$(CC))
UI_CFLAGS  := -std=c99 -O1 -g -Wall -Wextra -Werror -pedantic -Iinclude \
              -I$(LVGL_ROOT) -I$(LVGL_CONF) -DLV_CONF_INCLUDE_SIMPLE
UI_FIXTURE := $(CURDIR)/tests/fixtures
UI_EXTRA_FIXTURE := $(CURDIR)/tests/python/fixtures/ui_bin/ui.bin
LVGL_SRCS  := $(shell find $(LVGL_ROOT)/src -name '*.c' 2>/dev/null | tr '\n' ' ')
HAVE_LVGL  := $(wildcard $(LVGL_ROOT)/lvgl.h)

.PHONY: all host bare lvgl install test test-ui freestanding clean

all: $(BUILD)/libaiui.a

$(BUILD)/libaiui.a: $(CORE) src/aiui_util.h
	@mkdir -p $(BUILD)/core
	@for f in $(CORE); do \
	    o=$(BUILD)/core/$$(echo $$f | tr '/' '_').o; \
	    $(CC) $(CFLAGS) -c $$f -o $$o || exit 1; \
	done
	$(AR) rcs $@ $(BUILD)/core/*.o

host: $(BUILD)/libaiui_host.a
$(BUILD)/libaiui_host.a: src/port_host.c src/scenario_stdio.c
	@mkdir -p $(BUILD)/host
	$(CC) $(CFLAGS) -c src/port_host.c -o $(BUILD)/host/port_host.o
	$(CC) $(CFLAGS) -c src/scenario_stdio.c -o $(BUILD)/host/scenario_stdio.o
	$(AR) rcs $@ $(BUILD)/host/port_host.o $(BUILD)/host/scenario_stdio.o

bare: $(BUILD)/libaiui_bare.a
$(BUILD)/libaiui_bare.a: src/port_bare.c
	@mkdir -p $(BUILD)/bare
	$(CC) $(CFLAGS) -c src/port_bare.c -o $(BUILD)/bare/port_bare.o
	$(AR) rcs $@ $(BUILD)/bare/port_bare.o

lvgl: $(BUILD)/libaiui_lvgl.a
$(BUILD)/libaiui_lvgl.a: src/lvgl_view.c src/ui_data.c include/aiui/ui_data.h
	@mkdir -p $(BUILD)/lvgl
	$(CC) $(CFLAGS) -Wno-error -DLV_CONF_INCLUDE_SIMPLE \
	    -I$(LVGL_ROOT) -I$(LVGL_CONF) \
	    -c src/lvgl_view.c -o $(BUILD)/lvgl/lvgl_view.o
	$(CC) $(CFLAGS) -Wno-error -DLV_CONF_INCLUDE_SIMPLE \
	    -I$(LVGL_ROOT) -I$(LVGL_CONF) \
	    -c src/ui_data.c -o $(BUILD)/lvgl/ui_data.o
	$(AR) rcs $@ $(BUILD)/lvgl/lvgl_view.o $(BUILD)/lvgl/ui_data.o

# LVGL 9.5.0 itself, for the UI loader tests (third-party code: warnings off).
$(BUILD)/liblvgl.a: $(LVGL_SRCS)
	@mkdir -p $(BUILD)/lvgl-core
	@if [ -z "$(strip $(LVGL_SRCS))" ]; then \
	    echo "skip liblvgl: no LVGL sources under $(LVGL_ROOT)"; \
	    $(AR) rcs $@; \
	else \
	    for f in $(LVGL_SRCS); do \
	        o=$(BUILD)/lvgl-core/$$(echo $$f | sed 's#^[.][.]/##; s#/#_#g; s#[.]c$$#.o#'); \
	        if [ ! -f $$o ] || [ $$f -nt $$o ]; then \
	            $(UI_CC) -std=c99 -O1 -g -w -DLV_CONF_INCLUDE_SIMPLE \
	                -I$(LVGL_ROOT) -I$(LVGL_CONF) -c $$f -o $$o || exit 1; \
	        fi; \
	    done; \
	    $(AR) rcs $@ $(BUILD)/lvgl-core/*.o; \
	fi

test: $(BUILD)/libaiui.a $(BUILD)/libaiui_host.a $(BUILD)/liblvgl.a
	$(CC) $(CFLAGS) -o $(BUILD)/test_protocol tests/test_protocol.c \
	    $(BUILD)/libaiui.a $(BUILD)/libaiui_host.a
	$(CC) $(CFLAGS) -o $(BUILD)/test_bus tests/test_bus.c \
	    $(BUILD)/libaiui.a $(BUILD)/libaiui_host.a
	./$(BUILD)/test_protocol
	./$(BUILD)/test_bus
	@if [ -f "$(HAVE_LVGL)" ]; then \
	    $(UI_CC) $(UI_CFLAGS) \
	        -DAIUI_UI_FIXTURE_DIR='"'"$(UI_FIXTURE)"'"' \
	        -DAIUI_UI_EXTRA_FIXTURE='"'"$(UI_EXTRA_FIXTURE)"'"' \
	        -o $(BUILD)/test_ui_data tests/test_ui_data.c src/ui_data.c src/lvgl_view.c \
	        $(BUILD)/libaiui.a $(BUILD)/libaiui_host.a $(BUILD)/liblvgl.a -lm -lpthread || exit 1; \
	    ./$(BUILD)/test_ui_data; \
	else \
	    echo "skip test_ui_data: LVGL not found at $(LVGL_ROOT) (run tooling/scripts/bootstrap.sh)"; \
	fi

# The LVGL/UI loader test alone (acceptance path for workstream C).
test-ui: $(BUILD)/libaiui.a $(BUILD)/libaiui_host.a $(BUILD)/liblvgl.a
	$(UI_CC) $(UI_CFLAGS) \
	    -DAIUI_UI_FIXTURE_DIR='"'"$(UI_FIXTURE)"'"' \
	    -DAIUI_UI_EXTRA_FIXTURE='"'"$(UI_EXTRA_FIXTURE)"'"' \
	    -o $(BUILD)/test_ui_data tests/test_ui_data.c src/ui_data.c src/lvgl_view.c \
	    $(BUILD)/libaiui.a $(BUILD)/libaiui_host.a $(BUILD)/liblvgl.a -lm -lpthread
	./$(BUILD)/test_ui_data

install: all
	@mkdir -p $(PREFIX)/include $(PREFIX)/lib $(PREFIX)/share/aiui/tools
	@cp -r include/aiui $(PREFIX)/include/
	@cp include/aiui.h $(PREFIX)/include/
	@cp $(BUILD)/libaiui.a $(PREFIX)/lib/
	@if [ "$(PORT)" = "host" ]; then $(MAKE) -s host install-host; fi
	@if [ "$(PORT)" = "bare" ]; then $(MAKE) -s bare install-bare; fi
	@if [ "$(LVGL)" = "1" ]; then $(MAKE) -s lvgl install-lvgl; fi
	@cp generator/gen_contract.py $(PREFIX)/share/aiui/tools/
	@echo "aiui installed to $(PREFIX)"

install-host: host
	@cp $(BUILD)/libaiui_host.a $(PREFIX)/lib/

install-bare: bare
	@cp $(BUILD)/libaiui_bare.a $(PREFIX)/lib/

install-lvgl: lvgl
	@cp $(BUILD)/libaiui_lvgl.a $(PREFIX)/lib/

# Proof that the core has no libc/OS dependency: compile freestanding and
# check that every undefined symbol belongs to aiui itself.
freestanding:
	@mkdir -p $(BUILD)/free
	@for f in $(CORE); do \
	    $(CC) $(CFLAGS) -ffreestanding -fno-builtin -DAIUI_WITH_STDIO=0 \
	        -c $$f -o $(BUILD)/free/$$(basename $$f .c).o || exit 1; \
	done
	@bad=$$(nm -u $(BUILD)/free/*.o | awk '{print $$2}' | grep -v '^aiui_' | grep . || true); \
	if [ -n "$$bad" ]; then echo "unexpected external symbols:"; echo "$$bad"; exit 1; fi; \
	echo "freestanding OK: only aiui_* symbols are undefined"

clean:
	rm -rf $(BUILD)
