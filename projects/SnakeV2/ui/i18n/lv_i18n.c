/*
 * lv_i18n - https://github.com/lvgl/lv_i18n
 * Copyright (c) 2018 authors
 *
 * Permission is hereby granted, free of charge, to any person obtaining a copy
 * of this software and associated documentation files (the "Software"), to deal
 * in the Software without restriction, including without limitation the rights
 * to use, copy, modify, merge, publish, distribute, sublicense, and/or sell copies
 * of the Software, and to permit persons to whom the Software is furnished to
 * do so, subject to the following conditions:
 *
 * The above copyright notice and this permission notice shall be included in
 * all copies or substantial portions of the Software.
 *
 * THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
 * IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
 * FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
 * AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
 * LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
 * OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN
 * THE SOFTWARE.
 */
#include "./lv_i18n.h"

// Internal state
static const lv_i18n_language_pack_t * current_lang_pack;
static const lv_i18n_lang_t * current_lang;

static const char * language_0_singulars[] = {
    NULL,
};
static const lv_i18n_lang_t language_0 = {
    .locale_name = "en_US",
    .singulars = language_0_singulars
};
const lv_i18n_language_pack_t lv_i18n_language_pack[] = {
    &language_0,
    NULL
};
static const char * singular_idx[] = {
    NULL,
};
static const char * plural_idx[] = { NULL };
#define AIDOGUI_I18N_EMPTY 1

/**
 * Get the translation from a message ID
 * @param msg_id message ID
 * @param msg_index the index of the msg_id
 * @return the translation of `msg_id` on the set local
 */
const char * lv_i18n_get_singular_by_idx(const char *msg_id, int msg_index)
{
    if(current_lang == NULL || msg_index == LV_I18N_ID_NOT_FOUND) return msg_id;

    const lv_i18n_lang_t * lang = current_lang;
    const char * txt;

    // Search in current locale
    if(lang->singulars != NULL) {
        txt = lang->singulars[msg_index];
        if (txt != NULL) return txt;
    }

    // Try to fallback
    if(lang == current_lang_pack[0]) return msg_id;
    lang = current_lang_pack[0];

    // Repeat search for default locale
    if(lang->singulars != NULL) {
        txt = lang->singulars[msg_index];
        if (txt != NULL) return txt;
    }

    return msg_id;
}

/**
 * Get the translation from a message ID and apply the language's plural rule to get correct form
 * @param msg_id message ID
 * @param msg_index the index of the msg_id
 * @param num an integer to select the correct plural form
 * @return the translation of `msg_id` on the set local
 */
const char * lv_i18n_get_plural_by_idx(const char * msg_id, int msg_index, int32_t num)
{
    if(current_lang == NULL || msg_index == LV_I18N_ID_NOT_FOUND) return msg_id;

    const lv_i18n_lang_t * lang = current_lang;
    const char * txt;
    lv_i18n_plural_type_t ptype;

    // Search in current locale
    if(lang->locale_plural_fn != NULL) {
        ptype = lang->locale_plural_fn(num);

        if(lang->plurals[ptype] != NULL) {
            txt = lang->plurals[ptype][msg_index];
            if (txt != NULL) return txt;
        }
    }

    // Try to fallback
    if(lang == current_lang_pack[0]) return msg_id;
    lang = current_lang_pack[0];

    // Repeat search for default locale
    if(lang->locale_plural_fn != NULL) {
        ptype = lang->locale_plural_fn(num);

        if(lang->plurals[ptype] != NULL) {
            txt = lang->plurals[ptype][msg_index];
            if (txt != NULL) return txt;
        }
    }

    return msg_id;
}

#ifdef LV_I18N_OPTIMIZE
// Modern compilers calculate phrase IDs at compile time

#else
// Fallback for ancient compilers, search phrase IDs in runtime (slow)

static int __lv_i18n_get_id(const char * phrase, const char * * list, int len)
{
    uint16_t i;
    for(i = 0; i < len; i++) {
        if(list[i] != NULL && strcmp(list[i], phrase) == 0) return i;
    }
    return LV_I18N_ID_NOT_FOUND;
}

int lv_i18n_get_singular_id(const char * phrase)
{
    return __lv_i18n_get_id(phrase, singular_idx, sizeof(singular_idx) / sizeof(singular_idx[0]));
}

int lv_i18n_get_plural_id(const char * phrase)
{
    return __lv_i18n_get_id(phrase, plural_idx, sizeof(plural_idx) / sizeof(plural_idx[0]));
}

#endif


////////////////////////////////////////////////////////////////////////////////



/**
 * Reset internal state. For testing.
 */
void __lv_i18n_reset(void)
{
    current_lang_pack = NULL;
    current_lang = NULL;
}

/**
 * Set the languages for internationalization
 * @param langs pointer to the array of languages. (Last element has to be `NULL`)
 */
int lv_i18n_init(const lv_i18n_language_pack_t * langs)
{
    if(langs == NULL) return -1;
    if(langs[0] == NULL) return -1;

    current_lang_pack = langs;
    current_lang = langs[0];     /*Automatically select the first language*/
    return 0;
}

/**
 * Sugar for simplified `lv_i18n_init` call
 */
int lv_i18n_init_default(void)
{
    return lv_i18n_init(lv_i18n_language_pack);
}

/**
 * Change the localization (language)
 * @param l_name name of the translation locale to use. E.g. "en-GB"
 */
int lv_i18n_set_locale(const char * l_name)
{
    if(current_lang_pack == NULL || l_name == NULL) return -1;

    uint16_t i;

    for(i = 0; current_lang_pack[i] != NULL; i++) {
        // Found -> finish
        if(strcmp(current_lang_pack[i]->locale_name, l_name) == 0) {
            current_lang = current_lang_pack[i];
            return 0;
        }
    }

    return -1;
}

/**
 * Get the name of the currently used locale.
 * @return name of the currently used locale. E.g. "en-GB"
 */
const char * lv_i18n_get_current_locale(void)
{
    if(!current_lang) return NULL;
    return current_lang->locale_name;
}

/* 字典已将缺失译文编码为原 Key，保留官方运行库及 _() 兼容入口。 */
const char * tr(const char * key)
{
    if (key == NULL) return "";
    const char * text = lv_i18n_get_singular_by_idx(key, lv_i18n_get_singular_id(key));
    return text != NULL && text[0] != 0 ? text : key;
}
