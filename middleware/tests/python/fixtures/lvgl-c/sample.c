/* Minimal SquareLine/GUI-Guider-style export used by the importer test. */
lv_obj_t * ui_Screen1;
lv_obj_t * ui_Panel1;
lv_obj_t * ui_Title;
lv_obj_t * ui_Button1;
lv_obj_t * ui_Screen2;
lv_obj_t * ui_Back;

void ui_Screen1_screen_init(void)
{
    ui_Screen1 = lv_obj_create(NULL);
    ui_Panel1 = lv_obj_create(ui_Screen1);
    lv_obj_set_pos(ui_Panel1, 20, 30);
    lv_obj_set_size(ui_Panel1, 200, 100);
    ui_Title = lv_label_create(ui_Screen1);
    lv_obj_set_pos(ui_Title, 40, 60);
    lv_obj_set_size(ui_Title, 120, 30);
    lv_label_set_text(ui_Title, "Hello");
    ui_Button1 = lv_btn_create(ui_Screen1);
    lv_obj_set_pos(ui_Button1, 40, 120);
    lv_obj_set_size(ui_Button1, 100, 44);
    lv_obj_set_style_bg_color(ui_Button1, lv_color_hex(0xE96B3A), 0);
    lv_obj_set_style_radius(ui_Button1, 12);
}

void ui_Screen2_screen_init(void)
{
    ui_Screen2 = lv_obj_create(NULL);
    ui_Back = lv_label_create(ui_Screen2);
    lv_obj_set_pos(ui_Back, 10, 10);
    lv_obj_set_size(ui_Back, 60, 24);
    lv_label_set_text(ui_Back, "Back");
}
