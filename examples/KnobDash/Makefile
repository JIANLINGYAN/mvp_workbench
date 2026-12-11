CC        ?= gcc
BUILD     := build
MW        := ../../middleware
LVGL_ROOT ?= ../../engine/vendor/lvgl
LVGL_CONF ?= ../../engine

SDK   := $(BUILD)/sdk
INST  := $(abspath $(SDK)/install)
GEN   := $(BUILD)/gen
LVGL_LIB := $(BUILD)/lvgl/liblvgl.a

CFLAGS := -std=c11 -O1 -g -Wall -Wextra -Werror -Wno-error=cpp \
          -I$(INST)/include -I$(GEN) -Ihost
LVGL_CFLAGS := -DLV_CONF_INCLUDE_SIMPLE -I$(LVGL_ROOT) -I$(LVGL_CONF)

SRCS := src/main.c src/app_rules.c src/ui_knobdash.c host/png_write.c $(GEN)/aiui/contract_gen.c
# Static link order matters: dependents first, the core last.
LIBS := $(INST)/lib/libaiui_host.a $(INST)/lib/libaiui_lvgl.a $(INST)/lib/libaiui.a $(LVGL_LIB)

.PHONY: all sdk gen test demo clean

all: $(BUILD)/knobdash_sim

# 1) copy the middleware into the example's build tree and install it there.
#    The example never compiles middleware sources in place.
sdk:
	@rm -rf $(SDK)
	@mkdir -p $(SDK)/src
	@cp -r $(MW)/include $(MW)/src $(MW)/tools $(MW)/Makefile $(SDK)/src/
	@$(MAKE) -s -C $(SDK)/src install \
	    PREFIX=$(INST) PORT=host LVGL=1 \
	    LVGL_ROOT=$(abspath $(LVGL_ROOT)) \
	    LVGL_CONF=$(abspath $(LVGL_CONF))

# 2) contract.json -> contract_gen.{h,c} using the installed generator
gen: sdk
	@mkdir -p $(GEN)
	@python3 $(INST)/share/aiui/tools/gen_contract.py contract/contract.json $(GEN)/aiui

# 3) third-party LVGL, built once into the example's own build tree
$(LVGL_LIB):
	@mkdir -p $(BUILD)/lvgl
	@echo "building LVGL into $@ (one time)..."
	@find $(LVGL_ROOT)/src -name '*.c' | xargs -P 8 -I{} sh -c \
	    'o=$(BUILD)/lvgl/o_$$(echo "{}" | tr "/" "_").o; [ -f "$$o" ] || $(CC) -O0 -w -c "{}" -I $(LVGL_ROOT) -I $(LVGL_CONF) -DLV_CONF_INCLUDE_SIMPLE -o "$$o"'
	@ar rcs $@ $(BUILD)/lvgl/*.o

# 4) the example: compiles only src/ + the installed SDK
$(BUILD)/knobdash_sim: sdk gen $(LVGL_LIB)
	$(CC) $(CFLAGS) $(LVGL_CFLAGS) -o $@ $(SRCS) $(LIBS) -lm

test: $(BUILD)/knobdash_sim
	@echo "--- M x fake V (logic only) ---"
	@./$(BUILD)/knobdash_sim test-m
	@echo "--- recorded M x real LVGL (page only) ---"
	@./$(BUILD)/knobdash_sim test-v

demo: $(BUILD)/knobdash_sim
	@mkdir -p $(BUILD)/shots
	@./$(BUILD)/knobdash_sim demo

clean:
	rm -rf $(BUILD)
