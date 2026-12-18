# Q20 keyboard, trackpad and touchscreen

Lite uses the keyboard's USB key events and the desktop's pointer/touch events. The keyboard switch must route it to the internal CM5. The app does not flash or replace your QMK/Vial keymap.

| Task | Control |
| --- | --- |
| Point and click | Caps Lock off; move and press the trackpad |
| Scroll with the Q20 | Caps Lock on; move the trackpad |
| Fine pointer movement | Hold Ctrl |
| Faster pointer movement | Hold Alt |
| Navigate a list/menu | Actual arrow keys from the keyboard's arrow layer |
| Focus visible controls | Tab / Shift+Tab; Enter activates the outlined control |
| Back | Top-left Back, Esc, right-click, or a rightward touch swipe |
| Additional actions | Header **…**, Menu key, or a stationary touch long press |
| Help | Settings → Keyboard & touch, or F1 |
| Touch selection | Tap the actual button, row or tab |
| Touch scrolling | Swipe vertically in a list, or drag its scrollbar |

Caps Lock and modifier-based pointer speeds are documented in the [manufacturer's keyboard guide](https://github.com/ZitaoTech/HackberryPiCM5/blob/main/Keyboard/README.md). Custom Vial mappings may differ. Tab is optional; all controls remain accessible by pointer and touch.

Text fields keep ordinary characters as text, including the Cardputer's F/X/Z/C letter positions. Use Left/Right, Home/End, Shift+direction and Ctrl+A to edit/select. Backspace deletes left; Delete deletes right. A click places the cursor. Typed input respects the field's length limit and password masking. Use the Symbols button for punctuation and tap Save/Join or Cancel directly. Clipboard copy/paste and input-method composition are not implemented by this custom field.

A wheel scrolls lists only; it does not alter a setting or choose a dialog button. Pointer movement never becomes arrow navigation. A pointer held down does not open a touch long-press menu. Losing focus, resizing, an overloaded input queue or changing screens cancels unfinished gestures, so a release cannot confirm a newly opened dialog.

The application menu opens a resizable square window fitted to the desktop. Fullscreen is a separate action. Wider windows have margins; clicks and touch are transformed to the rendered content and margins do not activate controls. Home animation pauses when unfocused and during collection.
