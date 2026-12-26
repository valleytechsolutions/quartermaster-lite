/* SPDX-License-Identifier: GPL-2.0-or-later
 * Optional TypixDeck application-key bank. The stock bank is the boot default.
 * Included before process_record_kb forwards physical events to the ESP32.
 */
#pragma once

static bool typix_app_bank = false;
static bool typix_toggle_held = false;
static uint8_t typix_app_held = 0;

static bool typix_route_key(keyrecord_t *record) {
    const uint8_t row = record->event.key.row;
    const uint8_t col = record->event.key.col;
    const bool pressed = record->event.pressed;
    const bool modifier_layer = layer_state_is(1) || layer_state_is(2);

    /* Fn + Q toggles the bank. Consume its matching release even if Fn lifts first. */
    if (row == 2 && col == 1) {
        if (pressed && layer_state_is(1)) {
            if (!typix_toggle_held) typix_app_bank = !typix_app_bank;
            typix_toggle_held = true;
            return false;
        }
        if (!pressed && typix_toggle_held) {
            typix_toggle_held = false;
            return false;
        }
    }
    if (row != 0) return true;
    uint8_t index;
    switch (col) {
        case 1: index = 0; break;
        case 2: index = 1; break;
        case 3: index = 2; break;
        case 7: index = 3; break;
        case 8: index = 4; break;
        case 9: index = 5; break;
        default: return true;
    }
    const uint8_t bit = (uint8_t)(1u << index);
    if (!pressed && (typix_app_held & bit)) {
        unregister_code(KC_F1 + index);
        typix_app_held &= (uint8_t)~bit;
        return false;
    }
    if (pressed && typix_app_bank && !modifier_layer) {
        if (!(typix_app_held & bit)) register_code(KC_F1 + index);
        typix_app_held |= bit;
        return false;
    }
    return true;
}
