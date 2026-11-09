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
#ifndef LV_I18N_H
#define LV_I18N_H

#ifdef __cplusplus
extern "C" {
#endif

#include <stdint.h>
#include <string.h>

////////////////////////////////////////////////////////////////////////////////

typedef enum {
    LV_I18N_PLURAL_TYPE_ZERO,
    LV_I18N_PLURAL_TYPE_ONE,
    LV_I18N_PLURAL_TYPE_TWO,
    LV_I18N_PLURAL_TYPE_FEW,
    LV_I18N_PLURAL_TYPE_MANY,
    LV_I18N_PLURAL_TYPE_OTHER,
    _LV_I18N_PLURAL_TYPE_NUM,
} lv_i18n_plural_type_t;

typedef struct {
    const char * locale_name;
    const char * * singulars;
    const char * * plurals[_LV_I18N_PLURAL_TYPE_NUM];
    uint8_t (*locale_plural_fn)(int32_t num);
} lv_i18n_lang_t;

#define LV_I18N_ID_NOT_FOUND 0xFFFF

// Null-terminated list of languages. First one used as default.
typedef const lv_i18n_lang_t * lv_i18n_language_pack_t;

extern const lv_i18n_language_pack_t lv_i18n_language_pack[];

#undef LV_I18N_OPTIMIZE

/**
 * Get the translation from a message ID
 * @param msg_id message ID
 * @param msg_index the index of the msg_id
 * @return the translation of `msg_id` on the set local
 */
const char * lv_i18n_get_singular_by_idx(const char * msg_id, int msg_index);

/**
 * Get the translation from a message ID and apply the language's plural rule to get correct form
 * @param msg_id message ID
 * @param msg_index the index of the msg_id
 * @param num an integer to select the correct plural form
 * @return the translation of `msg_id` on the set local
 */
const char * lv_i18n_get_plural_by_idx(const char * msg_id, int msg_index, int32_t num);

#ifdef LV_I18N_OPTIMIZE

#define _(text) lv_i18n_get_singular_by_idx(text, LV_I18N_IDX_s(text))
#define _p(text, num) lv_i18n_get_plural_by_idx(text, LV_I18N_IDX_p(text), num)

#else

int lv_i18n_get_singular_id(const char * phrase);
int lv_i18n_get_plural_id(const char * phrase);

#define _(text) lv_i18n_get_singular_by_idx(text, lv_i18n_get_singular_id(text))
#define _p(text, num) lv_i18n_get_plural_by_idx(text, lv_i18n_get_plural_id(text), num)

#endif


/**
 * Set the languages for internationalization
 * @param langs pointer to the array of languages. (Last element has to be `NULL`)
 */
int lv_i18n_init(const lv_i18n_language_pack_t * langs);

/**
 * Sugar for simplified `lv_i18n_init` call
 */
int lv_i18n_init_default(void);

/**
 * Change the localization (language)
 * @param l_name name of the translation locale to use. E.g. "en-GB"
 */
int lv_i18n_set_locale(const char * l_name);

/**
 * Get the name of the currently used locale.
 * @return name of the currently used locale. E.g. "en-GB"
 */
const char * lv_i18n_get_current_locale(void);


void __lv_i18n_reset(void);
/* 仅查询当前语言；手写 tr() 不注册控件或自动刷新。 */
const char * tr(const char * key);

#ifdef __cplusplus
} /* extern "C" */
#endif

#endif /*LV_LANG_H*/
