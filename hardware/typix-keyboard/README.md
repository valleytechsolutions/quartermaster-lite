# Optional TypixDeck symbol-key bank — source candidate

This is an **unflashed, physically unverified** keyboard-source overlay for the
manufacturer's standard TypixDeck keyboard at commit
`e7832754567bc008b9e117d728794d9f9f75278a`.
It is not installed by the application package. Keep the manufacturer's original
firmware and recovery procedure available before any future firmware acceptance test.

The normal hardware bank remains the power-on default. **Fn+Q** toggles between that
bank and an application bank. In the app bank, the six symbol keys emit **F1–F6**,
which Quartermaster Typix maps to the six settings. The application bank suppresses
the matching physical events to the ESP32, so pressing Square does not also switch
the display away from Linux. F1–F6 avoid the desktop's special XF86 mappings for F13.

Holding Fn or Sym retains the stock top-row functions. Fn+Square can switch the
display, Fn+Triangle/Cross retain volume, Fn+Circle/Clover retain brightness,
Fn+Space retains keyboard backlight and Fn/Sym+Diamond retains the original DFU
shortcut. App keys pressed before a layer/bank change release the same host key.
The bank state resets to hardware mode at power-on; it is not stored in EEPROM.

To prepare a source build:

1. Check out the manufacturer's exact keyboard commit into a separate directory.
2. Copy `shortcut_router.h` beside `keebdeck_6r11c.c`.
3. Apply `board-hook.patch` with `git apply --check` first, then `git apply`.
4. Use the manufacturer's QMK build procedure for `keebdeck_6r11c:default`.

The native test can run on a Linux host:

```sh
cc -std=c11 -Wall -Wextra -Werror router_test.c -o router-test
./router-test
```

This verifies event routing. The separate keyboard CI job compiles both the unchanged
manufacturer board and this overlay against QMK 0.29.0 at
`75a037d2f0f9c54bad8e2f68ae82134559c92f22`, reports firmware size and uploads an
explicitly unflashed candidate. Check that job's result for the exact source revision.
A successful build does not verify USB enumeration, electrical behavior, the ESP32's
reaction or recovery. A physical test of all six buttons, modifier order, display
switching, volume, brightness, backlight and DFU remains required. No flash command
is included in the application workflow.

The original board implementation is copyright eggfly / TypixDeck and licensed
GPL-2.0-or-later. The overlay retains that license. See the
[manufacturer source](https://github.com/TypixNode/TypixDeck-keyboard-firmware/tree/e7832754567bc008b9e117d728794d9f9f75278a).
