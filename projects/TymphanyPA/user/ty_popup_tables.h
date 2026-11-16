/* USER CODE - generated once from the reference page registry.
 * Popup overlay table: which row opens which popup, and what it says.
 * Regenerate with tools/gen-tymphany-tables.py if the registry changes. */
#ifndef TY_POPUP_TABLES_H
#define TY_POPUP_TABLES_H

#include "app_model.h"

typedef struct { app_screen_id_t screen; int focus; int popup; } ty_popup_row_t;
typedef struct { const char * title; } ty_popup_t;

/* index 0 is "no popup" so a plain int works as the model field. */
static const ty_popup_t TY_POPUPS[] = {
    { "" },
    { "DETECTING INPUT" }, /* popupRoadieDetect */
    { "Dynamic Microphone" }, /* popupRoadiePop */
    { "Please, Audio pair\nin 30 seconds" }, /* popupBTAudio */
    { "Please, pair\nin 30 seconds..." }, /* popupBTControl */
    { "Looking for device..." }, /* popupLookForDevice */
    { "TWS STEREO IS PAIRING" }, /* popupTWSPair */
    { "Device found" }, /* popupWirelessFound */
    { "Pairing..." }, /* popupWirelessPairing */
    { "PIN 123456\nDo you want to connect?" }, /* popupBTPin */
    { "Factory reset?" }, /* popupFactoryReset */
    { "Enter sleep mode?" }, /* popupSleepModeWarning */
    { "Set sleep time?" }, /* popupSleepTimeWarning */
    { "Reset" }, /* popupChannelEQReset */
    { "Load Preset?" }, /* popupChannelEQPreset */
    { "Reset" }, /* popupOutputEQReset */
    { "Load Preset?" }, /* popupOutputEQPreset */
    { "Reset" }, /* popupLimiterReset */
    { "Load Preset?" }, /* popupLimiterPreset */
    { "Reset" }, /* popupGateReset */
    { "Load Preset?" }, /* popupGatePreset */
    { "Reset" }, /* popupCompReset */
    { "Load Preset?" }, /* popupCompPreset */
    { "Reset" }, /* popupFxReverbReset */
    { "Load Preset?" }, /* popupFxReverbPreset */
    { "Reset" }, /* popupFxChorusReset */
    { "Load Preset?" }, /* popupFxChorusPreset */
    { "Reset" }, /* popupFxDelayReset */
    { "Load Preset?" }, /* popupFxDelayPreset */
};
#define TY_POPUP_COUNT ((int)(sizeof(TY_POPUPS) / sizeof(TY_POPUPS[0])))

static const ty_popup_row_t TY_POPUP_ROWS[] = {
    { APP_SCREEN_CHANNELEQ, 4, 13 },
    { APP_SCREEN_CHANNELEQLOAD, 0, 14 },
    { APP_SCREEN_CHANNELEQLOAD, 1, 14 },
    { APP_SCREEN_CHANNELEQLOAD, 2, 14 },
    { APP_SCREEN_CHANNELEQLOAD, 3, 14 },
    { APP_SCREEN_CHANNELEQLOAD, 4, 14 },
    { APP_SCREEN_CHANNELEQLOAD, 5, 14 },
    { APP_SCREEN_CHANNELEQLOAD, 6, 14 },
    { APP_SCREEN_CHANNELEQLOAD, 7, 14 },
    { APP_SCREEN_CHANNELEQLOAD, 8, 14 },
    { APP_SCREEN_CHANNELEQLOAD, 9, 14 },
    { APP_SCREEN_CHANNELEQSAVE, 0, 14 },
    { APP_SCREEN_CHANNELEQSAVE, 1, 14 },
    { APP_SCREEN_CHANNELEQSAVE, 2, 14 },
    { APP_SCREEN_CHANNELEQSAVE, 3, 14 },
    { APP_SCREEN_CHANNELGATE, 6, 19 },
    { APP_SCREEN_GATELOAD, 0, 20 },
    { APP_SCREEN_GATELOAD, 1, 20 },
    { APP_SCREEN_GATELOAD, 2, 20 },
    { APP_SCREEN_GATELOAD, 3, 20 },
    { APP_SCREEN_GATELOAD, 4, 20 },
    { APP_SCREEN_GATELOAD, 5, 20 },
    { APP_SCREEN_GATELOAD, 6, 20 },
    { APP_SCREEN_GATELOAD, 7, 20 },
    { APP_SCREEN_GATELOAD, 8, 20 },
    { APP_SCREEN_GATELOAD, 9, 20 },
    { APP_SCREEN_GATESAVE, 0, 20 },
    { APP_SCREEN_GATESAVE, 1, 20 },
    { APP_SCREEN_GATESAVE, 2, 20 },
    { APP_SCREEN_GATESAVE, 3, 20 },
    { APP_SCREEN_CHANNELCOMPRESSOR, 8, 21 },
    { APP_SCREEN_COMPLOAD, 0, 22 },
    { APP_SCREEN_COMPLOAD, 1, 22 },
    { APP_SCREEN_COMPLOAD, 2, 22 },
    { APP_SCREEN_COMPLOAD, 3, 22 },
    { APP_SCREEN_COMPLOAD, 4, 22 },
    { APP_SCREEN_COMPLOAD, 5, 22 },
    { APP_SCREEN_COMPLOAD, 6, 22 },
    { APP_SCREEN_COMPLOAD, 7, 22 },
    { APP_SCREEN_COMPLOAD, 8, 22 },
    { APP_SCREEN_COMPLOAD, 9, 22 },
    { APP_SCREEN_COMPSAVE, 0, 22 },
    { APP_SCREEN_COMPSAVE, 1, 22 },
    { APP_SCREEN_COMPSAVE, 2, 22 },
    { APP_SCREEN_COMPSAVE, 3, 22 },
    { APP_SCREEN_OUTPUTEQ, 2, 15 },
    { APP_SCREEN_OUTPUTEQLOAD, 0, 16 },
    { APP_SCREEN_OUTPUTEQLOAD, 1, 16 },
    { APP_SCREEN_OUTPUTEQLOAD, 2, 16 },
    { APP_SCREEN_OUTPUTEQLOAD, 3, 16 },
    { APP_SCREEN_OUTPUTEQLOAD, 4, 16 },
    { APP_SCREEN_OUTPUTEQLOAD, 5, 16 },
    { APP_SCREEN_OUTPUTEQLOAD, 6, 16 },
    { APP_SCREEN_OUTPUTEQLOAD, 7, 16 },
    { APP_SCREEN_OUTPUTEQLOAD, 8, 16 },
    { APP_SCREEN_OUTPUTEQLOAD, 9, 16 },
    { APP_SCREEN_OUTPUTEQSAVE, 0, 16 },
    { APP_SCREEN_OUTPUTEQSAVE, 1, 16 },
    { APP_SCREEN_OUTPUTEQSAVE, 2, 16 },
    { APP_SCREEN_OUTPUTEQSAVE, 3, 16 },
    { APP_SCREEN_LIMITER, 7, 17 },
    { APP_SCREEN_LIMITERLOAD, 0, 18 },
    { APP_SCREEN_LIMITERLOAD, 1, 18 },
    { APP_SCREEN_LIMITERLOAD, 2, 18 },
    { APP_SCREEN_LIMITERLOAD, 3, 18 },
    { APP_SCREEN_LIMITERLOAD, 4, 18 },
    { APP_SCREEN_LIMITERLOAD, 5, 18 },
    { APP_SCREEN_LIMITERLOAD, 6, 18 },
    { APP_SCREEN_LIMITERLOAD, 7, 18 },
    { APP_SCREEN_LIMITERLOAD, 8, 18 },
    { APP_SCREEN_LIMITERLOAD, 9, 18 },
    { APP_SCREEN_LIMITERSAVE, 0, 18 },
    { APP_SCREEN_LIMITERSAVE, 1, 18 },
    { APP_SCREEN_LIMITERSAVE, 2, 18 },
    { APP_SCREEN_LIMITERSAVE, 3, 18 },
    { APP_SCREEN_FXREVERB, 6, 23 },
    { APP_SCREEN_FXCHORUS, 5, 25 },
    { APP_SCREEN_FXDELAY, 7, 27 },
    { APP_SCREEN_FXREVERBLOAD, 0, 24 },
    { APP_SCREEN_FXREVERBLOAD, 1, 24 },
    { APP_SCREEN_FXREVERBLOAD, 2, 24 },
    { APP_SCREEN_FXREVERBLOAD, 3, 24 },
    { APP_SCREEN_FXREVERBLOAD, 4, 24 },
    { APP_SCREEN_FXREVERBLOAD, 5, 24 },
    { APP_SCREEN_FXREVERBLOAD, 6, 24 },
    { APP_SCREEN_FXREVERBLOAD, 7, 24 },
    { APP_SCREEN_FXREVERBLOAD, 8, 24 },
    { APP_SCREEN_FXREVERBLOAD, 9, 24 },
    { APP_SCREEN_FXREVERBSAVE, 0, 24 },
    { APP_SCREEN_FXREVERBSAVE, 1, 24 },
    { APP_SCREEN_FXREVERBSAVE, 2, 24 },
    { APP_SCREEN_FXREVERBSAVE, 3, 24 },
    { APP_SCREEN_FXCHORUSLOAD, 0, 26 },
    { APP_SCREEN_FXCHORUSLOAD, 1, 26 },
    { APP_SCREEN_FXCHORUSLOAD, 2, 26 },
    { APP_SCREEN_FXCHORUSLOAD, 3, 26 },
    { APP_SCREEN_FXCHORUSLOAD, 4, 26 },
    { APP_SCREEN_FXCHORUSLOAD, 5, 26 },
    { APP_SCREEN_FXCHORUSLOAD, 6, 26 },
    { APP_SCREEN_FXCHORUSLOAD, 7, 26 },
    { APP_SCREEN_FXCHORUSLOAD, 8, 26 },
    { APP_SCREEN_FXCHORUSLOAD, 9, 26 },
    { APP_SCREEN_FXCHORUSSAVE, 0, 26 },
    { APP_SCREEN_FXCHORUSSAVE, 1, 26 },
    { APP_SCREEN_FXCHORUSSAVE, 2, 26 },
    { APP_SCREEN_FXCHORUSSAVE, 3, 26 },
    { APP_SCREEN_FXDELAYLOAD, 0, 28 },
    { APP_SCREEN_FXDELAYLOAD, 1, 28 },
    { APP_SCREEN_FXDELAYLOAD, 2, 28 },
    { APP_SCREEN_FXDELAYLOAD, 3, 28 },
    { APP_SCREEN_FXDELAYLOAD, 4, 28 },
    { APP_SCREEN_FXDELAYLOAD, 5, 28 },
    { APP_SCREEN_FXDELAYLOAD, 6, 28 },
    { APP_SCREEN_FXDELAYLOAD, 7, 28 },
    { APP_SCREEN_FXDELAYLOAD, 8, 28 },
    { APP_SCREEN_FXDELAYLOAD, 9, 28 },
    { APP_SCREEN_FXDELAYSAVE, 0, 28 },
    { APP_SCREEN_FXDELAYSAVE, 1, 28 },
    { APP_SCREEN_FXDELAYSAVE, 2, 28 },
    { APP_SCREEN_FXDELAYSAVE, 3, 28 },
    { APP_SCREEN_SETTINGS, 0, 3 },
    { APP_SCREEN_SETTINGS, 1, 4 },
    { APP_SCREEN_SETTINGS, 3, 1 },
    { APP_SCREEN_SETTINGS, 13, 10 },
    { APP_SCREEN_SETTINGSTWS, 1, 6 },
    { APP_SCREEN_SETTINGSTWS, 2, 6 },
    { APP_SCREEN_SETTINGSTWS, 3, 6 },
    { APP_SCREEN_SETTINGSENERGY, 1, 11 },
    { APP_SCREEN_SETTINGSWIRELESS, 0, 5 },
    { APP_SCREEN_SETTINGSWIRELESS, 1, 5 },
    { APP_SCREEN_SETTINGSWIRELESS, 2, 5 },
};
#define TY_POPUP_ROW_COUNT ((int)(sizeof(TY_POPUP_ROWS) / sizeof(TY_POPUP_ROWS[0])))

#endif
