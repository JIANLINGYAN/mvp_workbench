/* @generated from the approved prototype - do not edit */
#include "ui_screens.h"
#include "aiui/contract_gen.h"
#include "ui_assets_gen.h"
#include "ui_fonts_gen.h"

static const char *const MAP_MODE_TEXT[] = {"Heat", "Cool", "Auto"};

static void build_home(aiui_view *v)
{
    lv_obj_t *root = aiui_view_root(v);
lv_obj_set_size(root, 480, 480);
lv_obj_remove_flag(root, LV_OBJ_FLAG_SCROLLABLE);
lv_obj_set_style_bg_color(root, lv_color_hex(0xF5F1E8), 0);
aiui_view_add(v, "home_root", root);
lv_obj_t *n_brand_icon = lv_image_create(root);
lv_image_set_src(n_brand_icon, &aiui_img_icon_sun);
lv_image_set_inner_align(n_brand_icon, LV_IMAGE_ALIGN_CONTAIN);
lv_obj_set_pos(n_brand_icon, 32, 20);
lv_obj_set_size(n_brand_icon, 40, 40);
aiui_view_add(v, "brand_icon", n_brand_icon);
lv_obj_t *b_brand = lv_obj_create(root);
lv_obj_remove_flag(b_brand, LV_OBJ_FLAG_SCROLLABLE);
lv_obj_set_style_bg_opa(b_brand, 0, 0);
lv_obj_set_style_border_width(b_brand, 0, 0);
lv_obj_set_style_pad_all(b_brand, 0, 0);
lv_obj_set_pos(b_brand, 86, 26);
lv_obj_set_size(b_brand, 160, 28);
lv_obj_set_flex_flow(b_brand, LV_FLEX_FLOW_ROW);
lv_obj_set_flex_align(b_brand, LV_FLEX_ALIGN_START, LV_FLEX_ALIGN_CENTER, LV_FLEX_ALIGN_CENTER);
lv_obj_t *n_brand = lv_label_create(b_brand);
lv_obj_set_size(n_brand, LV_SIZE_CONTENT, LV_SIZE_CONTENT);
lv_obj_set_style_text_color(n_brand, lv_color_hex(0x8D8579), 0);
lv_obj_set_style_text_font(n_brand, &aiui_font_caption, 0);
lv_obj_set_style_text_letter_space(n_brand, 2, 0);
lv_obj_set_style_translate_y(n_brand, 2, 0);
lv_label_set_text(n_brand, "AURA MINI");
aiui_view_add(v, "brand", n_brand);
lv_obj_t *b_status_text = lv_obj_create(root);
lv_obj_remove_flag(b_status_text, LV_OBJ_FLAG_SCROLLABLE);
lv_obj_set_style_bg_opa(b_status_text, 0, 0);
lv_obj_set_style_border_width(b_status_text, 0, 0);
lv_obj_set_style_pad_all(b_status_text, 0, 0);
lv_obj_set_pos(b_status_text, 266, 26);
lv_obj_set_size(b_status_text, 182, 28);
lv_obj_set_flex_flow(b_status_text, LV_FLEX_FLOW_ROW);
lv_obj_set_flex_align(b_status_text, LV_FLEX_ALIGN_END, LV_FLEX_ALIGN_CENTER, LV_FLEX_ALIGN_CENTER);
lv_obj_t *n_status_text = lv_label_create(b_status_text);
lv_obj_set_size(n_status_text, LV_SIZE_CONTENT, LV_SIZE_CONTENT);
lv_obj_set_style_text_color(n_status_text, lv_color_hex(0x8D8579), 0);
lv_obj_set_style_text_font(n_status_text, &aiui_font_caption, 0);
lv_obj_set_style_text_align(n_status_text, LV_TEXT_ALIGN_RIGHT, 0);
lv_obj_set_style_translate_y(n_status_text, 2, 0);
lv_label_set_text(n_status_text, "");
aiui_view_add(v, "status_text", n_status_text);
lv_obj_t *b_temp_value = lv_obj_create(root);
lv_obj_remove_flag(b_temp_value, LV_OBJ_FLAG_SCROLLABLE);
lv_obj_set_style_bg_opa(b_temp_value, 0, 0);
lv_obj_set_style_border_width(b_temp_value, 0, 0);
lv_obj_set_style_pad_all(b_temp_value, 0, 0);
lv_obj_set_pos(b_temp_value, 60, 80);
lv_obj_set_size(b_temp_value, 360, 150);
lv_obj_set_flex_flow(b_temp_value, LV_FLEX_FLOW_ROW);
lv_obj_set_flex_align(b_temp_value, LV_FLEX_ALIGN_CENTER, LV_FLEX_ALIGN_CENTER, LV_FLEX_ALIGN_CENTER);
lv_obj_t *n_temp_value = lv_label_create(b_temp_value);
lv_obj_set_size(n_temp_value, LV_SIZE_CONTENT, LV_SIZE_CONTENT);
lv_obj_set_style_text_color(n_temp_value, lv_color_hex(0x25211C), 0);
lv_obj_set_style_text_font(n_temp_value, &aiui_font_display, 0);
lv_obj_set_style_text_align(n_temp_value, LV_TEXT_ALIGN_CENTER, 0);
lv_obj_set_style_translate_y(n_temp_value, 11, 0);
lv_label_set_text(n_temp_value, "");
aiui_view_add(v, "temp_value", n_temp_value);
lv_obj_t *b_mode_text = lv_obj_create(root);
lv_obj_remove_flag(b_mode_text, LV_OBJ_FLAG_SCROLLABLE);
lv_obj_set_style_bg_opa(b_mode_text, 0, 0);
lv_obj_set_style_border_width(b_mode_text, 0, 0);
lv_obj_set_style_pad_all(b_mode_text, 0, 0);
lv_obj_set_pos(b_mode_text, 120, 226);
lv_obj_set_size(b_mode_text, 240, 32);
lv_obj_set_flex_flow(b_mode_text, LV_FLEX_FLOW_ROW);
lv_obj_set_flex_align(b_mode_text, LV_FLEX_ALIGN_CENTER, LV_FLEX_ALIGN_CENTER, LV_FLEX_ALIGN_CENTER);
lv_obj_t *n_mode_text = lv_label_create(b_mode_text);
lv_obj_set_size(n_mode_text, LV_SIZE_CONTENT, LV_SIZE_CONTENT);
lv_obj_set_style_text_color(n_mode_text, lv_color_hex(0x8D8579), 0);
lv_obj_set_style_text_font(n_mode_text, &aiui_font_body, 0);
lv_obj_set_style_text_align(n_mode_text, LV_TEXT_ALIGN_CENTER, 0);
lv_obj_set_style_translate_y(n_mode_text, 2, 0);
lv_label_set_text(n_mode_text, "");
aiui_view_add(v, "mode_text", n_mode_text);
lv_obj_t *n_btn_minus = lv_button_create(root);
lv_obj_remove_flag(n_btn_minus, LV_OBJ_FLAG_SCROLLABLE);
lv_obj_set_pos(n_btn_minus, 112, 280);
lv_obj_set_size(n_btn_minus, 96, 96);
lv_obj_set_style_bg_color(n_btn_minus, lv_color_hex(0xFFFFFF), 0);
lv_obj_set_style_text_color(n_btn_minus, lv_color_hex(0x25211C), 0);
lv_obj_set_style_radius(n_btn_minus, 20, 0);
lv_obj_set_style_text_font(n_btn_minus, &aiui_font_button, 0);
lv_obj_set_style_shadow_width(n_btn_minus, 16, 0);
lv_obj_set_style_shadow_color(n_btn_minus, lv_color_hex(0xE4DCCF), 0);
lv_obj_set_style_shadow_opa(n_btn_minus, 200, 0);
lv_obj_t *n_btn_minus_label = lv_label_create(n_btn_minus);
lv_label_set_text(n_btn_minus_label, "−");
lv_obj_center(n_btn_minus_label);
aiui_view_add(v, "btn_minus", n_btn_minus);
lv_obj_t *n_btn_plus = lv_button_create(root);
lv_obj_remove_flag(n_btn_plus, LV_OBJ_FLAG_SCROLLABLE);
lv_obj_set_pos(n_btn_plus, 272, 280);
lv_obj_set_size(n_btn_plus, 96, 96);
lv_obj_set_style_bg_color(n_btn_plus, lv_color_hex(0xE96B3A), 0);
lv_obj_set_style_text_color(n_btn_plus, lv_color_hex(0xFFFFFF), 0);
lv_obj_set_style_radius(n_btn_plus, 20, 0);
lv_obj_set_style_text_font(n_btn_plus, &aiui_font_button, 0);
lv_obj_set_style_shadow_width(n_btn_plus, 16, 0);
lv_obj_set_style_shadow_color(n_btn_plus, lv_color_hex(0xE4DCCF), 0);
lv_obj_set_style_shadow_opa(n_btn_plus, 200, 0);
lv_obj_t *n_btn_plus_label = lv_label_create(n_btn_plus);
lv_label_set_text(n_btn_plus_label, "+");
lv_obj_center(n_btn_plus_label);
aiui_view_add(v, "btn_plus", n_btn_plus);
lv_obj_t *n_btn_settings = lv_button_create(root);
lv_obj_remove_flag(n_btn_settings, LV_OBJ_FLAG_SCROLLABLE);
lv_obj_set_pos(n_btn_settings, 168, 396);
lv_obj_set_size(n_btn_settings, 144, 40);
lv_obj_set_style_bg_color(n_btn_settings, lv_color_hex(0xFFFFFF), 0);
lv_obj_set_style_text_color(n_btn_settings, lv_color_hex(0x8D8579), 0);
lv_obj_set_style_radius(n_btn_settings, 999, 0);
lv_obj_set_style_text_font(n_btn_settings, &aiui_font_caption, 0);
lv_obj_t *n_btn_settings_label = lv_label_create(n_btn_settings);
lv_label_set_text(n_btn_settings_label, "Settings");
lv_obj_center(n_btn_settings_label);
aiui_view_add(v, "btn_settings", n_btn_settings);
lv_obj_t *t_temp_slider = lv_obj_create(root);
lv_obj_remove_flag(t_temp_slider, LV_OBJ_FLAG_SCROLLABLE);
lv_obj_set_pos(t_temp_slider, 80, 460);
lv_obj_set_size(t_temp_slider, 320, 8);
lv_obj_set_style_bg_color(t_temp_slider, lv_color_hex(0x25211C), 0);
lv_obj_set_style_bg_opa(t_temp_slider, 46, 0);
lv_obj_set_style_radius(t_temp_slider, LV_RADIUS_CIRCLE, 0);
lv_obj_set_style_border_width(t_temp_slider, 0, 0);
lv_obj_set_style_pad_all(t_temp_slider, 0, 0);
lv_obj_t *n_temp_slider = lv_slider_create(root);
lv_slider_set_range(n_temp_slider, 10, 30);
lv_slider_set_value(n_temp_slider, 21, LV_ANIM_OFF);
lv_obj_set_pos(n_temp_slider, 80, 452);
lv_obj_set_size(n_temp_slider, 320, 24);
lv_obj_set_style_pad_top(n_temp_slider, 8, LV_PART_MAIN);
lv_obj_set_style_pad_bottom(n_temp_slider, 8, LV_PART_MAIN);
lv_obj_set_style_pad_all(n_temp_slider, 8, LV_PART_KNOB);
lv_obj_set_style_bg_opa(n_temp_slider, 0, LV_PART_MAIN);
lv_obj_set_style_border_width(n_temp_slider, 0, LV_PART_MAIN);
lv_obj_set_style_bg_color(n_temp_slider, lv_color_hex(0xE96B3A), LV_PART_INDICATOR);
lv_obj_set_style_radius(n_temp_slider, LV_RADIUS_CIRCLE, LV_PART_INDICATOR);
lv_obj_set_style_bg_color(n_temp_slider, lv_color_white(), LV_PART_KNOB);
lv_obj_set_style_radius(n_temp_slider, LV_RADIUS_CIRCLE, LV_PART_KNOB);
lv_obj_set_style_shadow_width(n_temp_slider, 4, LV_PART_KNOB);
lv_obj_set_style_shadow_color(n_temp_slider, lv_color_black(), LV_PART_KNOB);
lv_obj_set_style_shadow_opa(n_temp_slider, 60, LV_PART_KNOB);
aiui_view_add(v, "temp_slider", n_temp_slider);
}

static void build_settings(aiui_view *v)
{
    lv_obj_t *root = aiui_view_root(v);
lv_obj_set_size(root, 480, 480);
lv_obj_remove_flag(root, LV_OBJ_FLAG_SCROLLABLE);
lv_obj_set_style_bg_color(root, lv_color_hex(0xF5F1E8), 0);
aiui_view_add(v, "settings_root", root);
lv_obj_t *b_settings_title = lv_obj_create(root);
lv_obj_remove_flag(b_settings_title, LV_OBJ_FLAG_SCROLLABLE);
lv_obj_set_style_bg_opa(b_settings_title, 0, 0);
lv_obj_set_style_border_width(b_settings_title, 0, 0);
lv_obj_set_style_pad_all(b_settings_title, 0, 0);
lv_obj_set_pos(b_settings_title, 32, 28);
lv_obj_set_size(b_settings_title, 220, 40);
lv_obj_set_flex_flow(b_settings_title, LV_FLEX_FLOW_ROW);
lv_obj_set_flex_align(b_settings_title, LV_FLEX_ALIGN_START, LV_FLEX_ALIGN_CENTER, LV_FLEX_ALIGN_CENTER);
lv_obj_t *n_settings_title = lv_label_create(b_settings_title);
lv_obj_set_size(n_settings_title, LV_SIZE_CONTENT, LV_SIZE_CONTENT);
lv_obj_set_style_text_color(n_settings_title, lv_color_hex(0x25211C), 0);
lv_obj_set_style_text_font(n_settings_title, &aiui_font_heading, 0);
lv_obj_set_style_translate_y(n_settings_title, 3, 0);
lv_label_set_text(n_settings_title, "Settings");
aiui_view_add(v, "settings_title", n_settings_title);
lv_obj_t *n_btn_back = lv_button_create(root);
lv_obj_remove_flag(n_btn_back, LV_OBJ_FLAG_SCROLLABLE);
lv_obj_set_pos(n_btn_back, 376, 24);
lv_obj_set_size(n_btn_back, 72, 40);
lv_obj_set_style_bg_color(n_btn_back, lv_color_hex(0xFFFFFF), 0);
lv_obj_set_style_text_color(n_btn_back, lv_color_hex(0x8D8579), 0);
lv_obj_set_style_radius(n_btn_back, 999, 0);
lv_obj_set_style_text_font(n_btn_back, &aiui_font_caption, 0);
lv_obj_t *n_btn_back_label = lv_label_create(n_btn_back);
lv_label_set_text(n_btn_back_label, "Back");
lv_obj_center(n_btn_back_label);
aiui_view_add(v, "btn_back", n_btn_back);
lv_obj_t *b_brightness_label = lv_obj_create(root);
lv_obj_remove_flag(b_brightness_label, LV_OBJ_FLAG_SCROLLABLE);
lv_obj_set_style_bg_opa(b_brightness_label, 0, 0);
lv_obj_set_style_border_width(b_brightness_label, 0, 0);
lv_obj_set_style_pad_all(b_brightness_label, 0, 0);
lv_obj_set_pos(b_brightness_label, 40, 120);
lv_obj_set_size(b_brightness_label, 200, 32);
lv_obj_set_flex_flow(b_brightness_label, LV_FLEX_FLOW_ROW);
lv_obj_set_flex_align(b_brightness_label, LV_FLEX_ALIGN_START, LV_FLEX_ALIGN_CENTER, LV_FLEX_ALIGN_CENTER);
lv_obj_t *n_brightness_label = lv_label_create(b_brightness_label);
lv_obj_set_size(n_brightness_label, LV_SIZE_CONTENT, LV_SIZE_CONTENT);
lv_obj_set_style_text_color(n_brightness_label, lv_color_hex(0x25211C), 0);
lv_obj_set_style_text_font(n_brightness_label, &aiui_font_body, 0);
lv_obj_set_style_translate_y(n_brightness_label, 2, 0);
lv_label_set_text(n_brightness_label, "Brightness");
aiui_view_add(v, "brightness_label", n_brightness_label);
lv_obj_t *b_brightness_value = lv_obj_create(root);
lv_obj_remove_flag(b_brightness_value, LV_OBJ_FLAG_SCROLLABLE);
lv_obj_set_style_bg_opa(b_brightness_value, 0, 0);
lv_obj_set_style_border_width(b_brightness_value, 0, 0);
lv_obj_set_style_pad_all(b_brightness_value, 0, 0);
lv_obj_set_pos(b_brightness_value, 280, 120);
lv_obj_set_size(b_brightness_value, 160, 32);
lv_obj_set_flex_flow(b_brightness_value, LV_FLEX_FLOW_ROW);
lv_obj_set_flex_align(b_brightness_value, LV_FLEX_ALIGN_END, LV_FLEX_ALIGN_CENTER, LV_FLEX_ALIGN_CENTER);
lv_obj_t *n_brightness_value = lv_label_create(b_brightness_value);
lv_obj_set_size(n_brightness_value, LV_SIZE_CONTENT, LV_SIZE_CONTENT);
lv_obj_set_style_text_color(n_brightness_value, lv_color_hex(0x25211C), 0);
lv_obj_set_style_text_font(n_brightness_value, &aiui_font_body, 0);
lv_obj_set_style_text_align(n_brightness_value, LV_TEXT_ALIGN_RIGHT, 0);
lv_obj_set_style_translate_y(n_brightness_value, 2, 0);
lv_label_set_text(n_brightness_value, "");
aiui_view_add(v, "brightness_value", n_brightness_value);
lv_obj_t *t_brightness_slider = lv_obj_create(root);
lv_obj_remove_flag(t_brightness_slider, LV_OBJ_FLAG_SCROLLABLE);
lv_obj_set_pos(t_brightness_slider, 40, 180);
lv_obj_set_size(t_brightness_slider, 400, 8);
lv_obj_set_style_bg_color(t_brightness_slider, lv_color_hex(0x25211C), 0);
lv_obj_set_style_bg_opa(t_brightness_slider, 46, 0);
lv_obj_set_style_radius(t_brightness_slider, LV_RADIUS_CIRCLE, 0);
lv_obj_set_style_border_width(t_brightness_slider, 0, 0);
lv_obj_set_style_pad_all(t_brightness_slider, 0, 0);
lv_obj_t *n_brightness_slider = lv_slider_create(root);
lv_slider_set_range(n_brightness_slider, 0, 100);
lv_slider_set_value(n_brightness_slider, 70, LV_ANIM_OFF);
lv_obj_set_pos(n_brightness_slider, 40, 168);
lv_obj_set_size(n_brightness_slider, 400, 32);
lv_obj_set_style_pad_top(n_brightness_slider, 12, LV_PART_MAIN);
lv_obj_set_style_pad_bottom(n_brightness_slider, 12, LV_PART_MAIN);
lv_obj_set_style_pad_all(n_brightness_slider, 4, LV_PART_KNOB);
lv_obj_set_style_bg_opa(n_brightness_slider, 0, LV_PART_MAIN);
lv_obj_set_style_border_width(n_brightness_slider, 0, LV_PART_MAIN);
lv_obj_set_style_bg_color(n_brightness_slider, lv_color_hex(0xE96B3A), LV_PART_INDICATOR);
lv_obj_set_style_radius(n_brightness_slider, LV_RADIUS_CIRCLE, LV_PART_INDICATOR);
lv_obj_set_style_bg_color(n_brightness_slider, lv_color_white(), LV_PART_KNOB);
lv_obj_set_style_radius(n_brightness_slider, LV_RADIUS_CIRCLE, LV_PART_KNOB);
lv_obj_set_style_shadow_width(n_brightness_slider, 4, LV_PART_KNOB);
lv_obj_set_style_shadow_color(n_brightness_slider, lv_color_black(), LV_PART_KNOB);
lv_obj_set_style_shadow_opa(n_brightness_slider, 60, LV_PART_KNOB);
aiui_view_add(v, "brightness_slider", n_brightness_slider);
lv_obj_t *b_child_lock_label = lv_obj_create(root);
lv_obj_remove_flag(b_child_lock_label, LV_OBJ_FLAG_SCROLLABLE);
lv_obj_set_style_bg_opa(b_child_lock_label, 0, 0);
lv_obj_set_style_border_width(b_child_lock_label, 0, 0);
lv_obj_set_style_pad_all(b_child_lock_label, 0, 0);
lv_obj_set_pos(b_child_lock_label, 40, 260);
lv_obj_set_size(b_child_lock_label, 220, 32);
lv_obj_set_flex_flow(b_child_lock_label, LV_FLEX_FLOW_ROW);
lv_obj_set_flex_align(b_child_lock_label, LV_FLEX_ALIGN_START, LV_FLEX_ALIGN_CENTER, LV_FLEX_ALIGN_CENTER);
lv_obj_t *n_child_lock_label = lv_label_create(b_child_lock_label);
lv_obj_set_size(n_child_lock_label, LV_SIZE_CONTENT, LV_SIZE_CONTENT);
lv_obj_set_style_text_color(n_child_lock_label, lv_color_hex(0x25211C), 0);
lv_obj_set_style_text_font(n_child_lock_label, &aiui_font_body, 0);
lv_obj_set_style_translate_y(n_child_lock_label, 2, 0);
lv_label_set_text(n_child_lock_label, "Child lock");
aiui_view_add(v, "child_lock_label", n_child_lock_label);
lv_obj_t *n_child_lock_switch = lv_switch_create(root);
lv_obj_set_pos(n_child_lock_switch, 384, 256);
lv_obj_set_size(n_child_lock_switch, 56, 32);
lv_obj_set_style_bg_color(n_child_lock_switch, lv_color_hex(0x25211C), LV_PART_MAIN);
lv_obj_set_style_bg_opa(n_child_lock_switch, 56, LV_PART_MAIN);
lv_obj_set_style_bg_color(n_child_lock_switch, lv_color_hex(0xE96B3A), LV_PART_INDICATOR);
lv_obj_set_style_bg_color(n_child_lock_switch, lv_color_white(), LV_PART_KNOB);
aiui_view_add(v, "child_lock_switch", n_child_lock_switch);
lv_obj_t *b_settings_hint = lv_obj_create(root);
lv_obj_remove_flag(b_settings_hint, LV_OBJ_FLAG_SCROLLABLE);
lv_obj_set_style_bg_opa(b_settings_hint, 0, 0);
lv_obj_set_style_border_width(b_settings_hint, 0, 0);
lv_obj_set_style_pad_all(b_settings_hint, 0, 0);
lv_obj_set_pos(b_settings_hint, 40, 330);
lv_obj_set_size(b_settings_hint, 400, 60);
lv_obj_set_flex_flow(b_settings_hint, LV_FLEX_FLOW_ROW);
lv_obj_set_flex_align(b_settings_hint, LV_FLEX_ALIGN_START, LV_FLEX_ALIGN_CENTER, LV_FLEX_ALIGN_CENTER);
lv_obj_t *n_settings_hint = lv_label_create(b_settings_hint);
lv_obj_set_size(n_settings_hint, LV_SIZE_CONTENT, LV_SIZE_CONTENT);
lv_obj_set_style_text_color(n_settings_hint, lv_color_hex(0x8D8579), 0);
lv_obj_set_style_text_font(n_settings_hint, &aiui_font_caption, 0);
lv_obj_set_style_translate_y(n_settings_hint, 2, 0);
lv_label_set_text(n_settings_hint, "Changes apply immediately.\nTouch the switch to lock the screen.");
aiui_view_add(v, "settings_hint", n_settings_hint);
lv_obj_t *n_btn_home = lv_button_create(root);
lv_obj_remove_flag(n_btn_home, LV_OBJ_FLAG_SCROLLABLE);
lv_obj_set_pos(n_btn_home, 40, 420);
lv_obj_set_size(n_btn_home, 120, 40);
lv_obj_set_style_bg_color(n_btn_home, lv_color_hex(0xFFFFFF), 0);
lv_obj_set_style_text_color(n_btn_home, lv_color_hex(0x8D8579), 0);
lv_obj_set_style_radius(n_btn_home, 999, 0);
lv_obj_set_style_text_font(n_btn_home, &aiui_font_caption, 0);
lv_obj_t *n_btn_home_label = lv_label_create(n_btn_home);
lv_label_set_text(n_btn_home_label, "Home");
lv_obj_center(n_btn_home_label);
aiui_view_add(v, "btn_home", n_btn_home);
}

static const aiui_screen_def SCREENS[] = {{"home", build_home}, {"settings", build_settings}};

static const aiui_bind BINDS[] = {
    {"home", "temp_slider", AIUI_BIND_SLIDER, AIUI_SUBJ_TARGET_C, NULL, NULL, 0},
    {"home", "temp_slider", AIUI_BIND_VALUE_EVENT, AIUI_EV_TEMP_SET, NULL, NULL, 0},
    {"home", "btn_settings", AIUI_BIND_CLICK_CMD, AIUI_CMD_GO_SETTINGS, NULL, NULL, 0},
    {"home", "btn_plus", AIUI_BIND_CLICK_CMD, AIUI_CMD_TEMP_UP, NULL, NULL, 0},
    {"home", "btn_minus", AIUI_BIND_CLICK_CMD, AIUI_CMD_TEMP_DOWN, NULL, NULL, 0},
    {"home", "mode_text", AIUI_BIND_TEXT_MAP, AIUI_SUBJ_MODE, NULL, MAP_MODE_TEXT, 3},
    {"home", "temp_value", AIUI_BIND_TEXT_INT, AIUI_SUBJ_TARGET_C, "%d°C", NULL, 0},
    {"home", "status_text", AIUI_BIND_TEXT, AIUI_SUBJ_STATUS, NULL, NULL, 0},
    {"settings", "btn_home", AIUI_BIND_CLICK_CMD, AIUI_CMD_GO_HOME, NULL, NULL, 0},
    {"settings", "child_lock_switch", AIUI_BIND_CHECKED, AIUI_SUBJ_CHILD_LOCK, NULL, NULL, 0},
    {"settings", "child_lock_switch", AIUI_BIND_VALUE_EVENT, AIUI_EV_CHILD_LOCK_CHANGED, NULL, NULL, 0},
    {"settings", "brightness_slider", AIUI_BIND_SLIDER, AIUI_SUBJ_BRIGHTNESS, NULL, NULL, 0},
    {"settings", "brightness_slider", AIUI_BIND_VALUE_EVENT, AIUI_EV_BRIGHTNESS_SET, NULL, NULL, 0},
    {"settings", "brightness_value", AIUI_BIND_TEXT_INT, AIUI_SUBJ_BRIGHTNESS, "%d%%", NULL, 0},
    {"settings", "btn_back", AIUI_BIND_CLICK_CMD, AIUI_CMD_GO_HOME, NULL, NULL, 0},
};

const aiui_screen_def *aiui_project_screens(int *count) { if (count) *count = 2; return SCREENS; }
const aiui_bind *aiui_project_binds(int *count) { if (count) *count = 15; return BINDS; }
