/* Native event-routing regression. No firmware or hardware is flashed. */
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>

typedef struct { struct { struct { uint8_t row, col; } key; bool pressed; } event; } keyrecord_t;
enum { KC_F1 = 58 };
static bool fn, sym;
static uint8_t down, up;
static bool layer_state_is(int n) { return n == 1 ? fn : sym; }
static void register_code(uint8_t key) { down = key; }
static void unregister_code(uint8_t key) { up = key; }
#include "shortcut_router.h"

static bool event(uint8_t row, uint8_t col, bool pressed) {
    keyrecord_t record = { .event = { .key = { row, col }, .pressed = pressed } };
    return typix_route_key(&record);
}

int main(void) {
    assert(event(0, 1, true)); /* Stock display ownership is untouched. */
    assert(event(0, 1, false));
    fn = true;
    assert(!event(2, 1, true));
    assert(typix_app_bank);
    fn = false;
    assert(!event(2, 1, false));
    const uint8_t columns[] = {1, 2, 3, 7, 8, 9};
    for (uint8_t i = 0; i < 6; ++i) {
        assert(!event(0, columns[i], true));
        assert(down == KC_F1 + i);
        fn = true; /* Lifting after a layer change must release the original host key. */
        assert(!event(0, columns[i], false));
        assert(up == KC_F1 + i);
        fn = false;
    }
    fn = true;
    assert(event(0, 9, true)); /* Fn + Diamond still reaches QK_BOOT. */
    assert(event(0, 9, false));
    assert(event(0, 1, true)); /* Fn + Square retains display switching. */
    assert(event(0, 1, false));
    fn = false;
    assert(!event(0, 2, true));
    fn = true;
    assert(!event(2, 1, true)); /* Switch off while a shortcut is held. */
    assert(!event(2, 1, false));
    fn = false;
    assert(!event(0, 2, false));
    assert(up == KC_F1 + 1);
    assert(event(1, 1, true)); /* Ordinary typing remains with QMK. */
    assert(event(1, 1, false));
    assert(!typix_app_held);
    return 0;
}
