"""Direct controls for the handheld. All collection and alert actions stay in the core."""

from quartermaster.alerts import drive_watch, recon, tones
from quartermaster.ui.gfx import GOLD, GREEN, MUTED, RED, TEXT
from quartermaster.ui.keys import Key
from quartermaster.ui.screens import supported_alerts
from quartermaster.ui.screens.dialogs import Confirm, Picker, TextInput
from quartermaster.ui.recon_screens import AlertTypes, Categories
from qmlite import editing, live
from qmupdate import page as update_page

NATIVE = (Confirm, TextInput, AlertTypes, Categories)


def button(ui, c, box, label, action, color=GOLD):
    x, y, right, bottom = box
    live.card(c, box, None if color == MUTED else color, color == GOLD, weight=1, radius=12)
    c.text(((x + right) / 2, (y + bottom) / 2), label, ui.small, color,
           width=right - x - 16, anchor="mm")
    ui.callback(box, action)


def send(screen, app, name):
    if app.screen is screen:
        screen.handle(Key(name), app)


def render(ui, c, app, screen):
    if isinstance(screen, Confirm):
        live.card(c, (24, 112, 696, 600), radius=18)
        c.text((48, 140), screen.title, ui.title, TEXT, width=624)
        lines = c.wrap(screen.detail, 624, ui.body)
        if screen.extra:
            lines += c.wrap(screen.extra[0] + ": " + screen.extra[2], 624, ui.small)
        for i, line in enumerate(lines[:9]):
            c.text((48, 190 + i * 29), line, ui.small, MUTED)
        count = len(screen.labels)
        width = (624 - (count - 1) * 12) // count
        for i, label in enumerate(screen.labels):
            def confirm(i=i):
                screen.choice = i
                send(screen, app, "ENTER")
            left = 48 + i * (width + 12)
            button(ui, c, (left, 510, left + width, 570), label, confirm,
                   RED if i == 2 or i == 1 and screen.danger else GOLD if i else MUTED)
            if screen.choice == i:
                c.rect((left - 3, 507, left + width + 3, 573), outline=GOLD, radius=12)
    elif isinstance(screen, TextInput):
        c.text((26, 100), screen.title, ui.title, TEXT, width=668)
        live.card(c, (24, 156, 696, 224), GOLD, radius=12)
        editing.field(ui, c, screen)
        for i, line in enumerate(c.wrap(screen.hint, 668, ui.small)[:3]):
            c.text((26, 244 + i * 25), line, ui.small, MUTED)
        if screen.picking:
            for i, symbol in enumerate(screen.SYMBOLS):
                x, y = 26 + i % 12 * 56, 342 + i // 12 * 58
                def insert(i=i):
                    screen.cell = i
                    send(screen, app, "ENTER")
                button(ui, c, (x, y, x + 48, y + 50), symbol, insert)
            button(ui, c, (26, 548, 205, 608), "Close symbols", lambda: send(screen, app, "TAB"))
        else:
            button(ui, c, (26, 342, 205, 402), "Symbols", lambda: send(screen, app, "TAB"), MUTED)
            button(ui, c, (220, 342, 399, 402), "Erase", lambda: send(screen, app, "BACKSPACE"), MUTED)
            button(ui, c, (26, 548, 205, 608), "Cancel", lambda: send(screen, app, "ESC"), MUTED)
            button(ui, c, (414, 548, 694, 608), screen.ok, lambda: send(screen, app, "ENTER"))
    else:
        alert_list(ui, c, app, screen)


def alert_list(ui, c, app, screen):
    driving = isinstance(screen, AlertTypes)
    names = supported_alerts(app, drive_watch.TYPES if driving else recon.CATEGORIES)
    setting = "drive_alert_types" if driving else "recon_categories"
    enabled = set(app.cfg.get(setting, ()))
    screen.VISIBLE = 4 if driving else 7
    screen.clamp(len(names), screen.VISIBLE)
    # Categories.handle indexes the complete supported list, including wardrive-only entries.
    core_names = names if driving else supported_alerts(app, drive_watch.KINDS)
    if not driving:
        names = core_names
        screen.clamp(len(names), screen.VISIBLE)
    button(ui, c, (476, 76, 678, 124), "Enable all",
           lambda: app.change(setting, list(supported_alerts(app, drive_watch.TYPES if driving else recon.CATEGORIES))))
    c.text((24, 90), "Wardrive notifications" if driving else "Recon notifications", ui.small, MUTED, width=440)
    step = 119 if driving else 68
    for offset, name in enumerate(names[screen.top:screen.top + screen.VISIBLE]):
        index = screen.top + offset
        y = 142 + offset * step
        live.card(c, (16, y, 678, y + step - 9), radius=12)
        c.text((30, y + 17), drive_watch.NAMES[name], ui.bold, TEXT, width=464)
        supported = driving or name in recon.CATEGORIES
        def action(key, index=index):
            screen.index = index
            send(screen, app, key)
        if supported:
            button(ui, c, (552, y + 9, 665, y + 55), "On" if name in enabled else "Off",
                   lambda action=action: action("ENTER"), GREEN if name in enabled else MUTED)
            # The label selects the same switch; it never changes a different row.
            ui.callback((24, y + 5, 540, y + 55), lambda action=action: action("ENTER"))
        else:
            c.text((650, y + 26), "Wardrive only", ui.tiny, MUTED, anchor="rm")
        if driving:
            tone = drive_watch.tone_for(app.cfg, name)
            def choose(name=name, tone=tone):
                def selected(value):
                    app.change("drive_alert_sounds", dict(app.cfg.get("drive_alert_sounds", {}), **{name: value}))
                    app.preview(value)
                app.push(Picker("Alert sound", [(v, tones.name(v), "") for v in tones.choices()], tone, selected))
            button(ui, c, (30, y + 60, 344, y + 106), tones.name(tone), choose)
            muted = name in app.cfg.get("drive_alert_mute", ())
            button(ui, c, (356, y + 60, 521, y + 106), "Unmute" if muted else "Mute",
                   lambda action=action: action("T"), MUTED)
            button(ui, c, (533, y + 60, 665, y + 106), "Preview",
                   lambda action=action: action("P"), MUTED)
    ui.scrollbar(c, screen, len(names), screen.VISIBLE, 142, 142 + step * screen.VISIBLE)


def actions(ui, app, screen):
    """A compact overflow menu replaces the keyboard-hint toolbar."""
    choices = []
    for cap, label in screen.hints(app):
        if isinstance(screen, AlertTypes) and cap == "D":
            continue  # The native Enable all control preserves configured sounds.
        if cap in ("Letter", "F/X", "↕", "F/X/Z/C") or not label:
            continue
        if cap in ("Z/C", "↔"):
            choices.extend((("LEFT", "Previous " + label.lower(), ""), ("RIGHT", "Next " + label.lower(), "")))
            continue
        name = {"OK": "ENTER", "Esc": "ESC", "Space": "SPACE", "Tab": "TAB", "Del": "BACKSPACE",
                "Enter": "ENTER"}.get(cap, cap.upper() if len(cap) == 1 else None)
        if name and name != "ESC":
            choices.append((name, label, ""))
    if screen.__class__.__name__ == "Home":
        choices = [("ESC", "Quit Quartermaster", "")]
    updates = "UPDATES"
    if getattr(app, "package", None) and not isinstance(screen, update_page.Updates):
        choices.append((updates, update_page.words(app)[0], ""))
    if choices:
        app.push(Picker("Actions", choices,
                        on_select=lambda name: app.open_updates() if name == updates else send(screen, app, name)))
