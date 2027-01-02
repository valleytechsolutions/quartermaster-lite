"""Draws History on both handheld screens, in the box it is given: 688 pixels wide on one and 786 on the other."""

import math

from PIL import Image, ImageDraw

from quartermaster.ui.gfx import (AMBER, CYAN, FAINT, GOLD, GREEN, LINE, MUTED, SURFACE, TEXT, font, human_distance, mix,
                                  rssi_color)
from quartermaster.ui.report_text import SECURITY_NAMES

from qmhistory import store
from qmhistory.screens import KINDS, TABS, Device, History, PlacePicker, day, hour, log_words, open_log, span
from qmlite import live
from qmreport.pages import (BODY, CAPTION, GAP, LABEL, RAIL, SMALL, VALUE, button, chips, count, many, nothing, scale_words,
                            show_chart, tile)

KIND_WORDS = {"all": "All", "bluetooth": "Bluetooth", "wifi": "Wi-Fi"}
WIFI = store.WIFI


def paint(ui, c, app, screen, box):
    screen.look(app)
    if isinstance(screen, History):
        history(ui, c, app, screen, box)
    elif isinstance(screen, Device):
        device(ui, c, app, screen, box)
    elif isinstance(screen, PlacePicker):
        picker(ui, c, app, screen, box)


def state(app, screen):
    """(title, detail, color) in place of a list that can't be shown yet, or None."""
    index = app.history
    if screen.problem or index.problem:
        return "History could not be read", screen.problem or index.problem, AMBER
    if index.reader is not None and not index.progress[1]:
        return "Looking through your logs…", "New logs are added. This is quick after the first time.", GOLD
    if index.reader is not None:
        return "Reading your logs…", "Log %d of %d. Each one is read only once." % (index.progress[0] + 1, index.progress[1]), GOLD
    if index.busy():
        return ("The scan comes first", "Logs are added to History when no %s is running."
                % ("wardrive" if app.wardriving else "Recon"), AMBER)
    return None


def reading_words(app):
    """A short word beside results while logs are still being added."""
    index = app.history
    if index.reader is not None and index.progress[1]:
        return "Adding log %d of %d…" % (index.progress[0] + 1, index.progress[1])
    if index.unread:
        return many(len(index.unread), "log") + " could not be read"
    return ""


def minutes(value):
    return "± %d min" % value if value < 60 else "± %d h" % (value // 60)


def history(ui, c, app, screen, box):
    x0, y0, x1, y1 = box
    wide = (x1 - x0) / 2
    for i, name in enumerate(TABS):
        tab = (round(x0 + i * wide) + 2 * i, y0, round(x0 + (i + 1) * wide) - 2 * (1 - i), y0 + 44)
        on = name == screen.tab
        live.card(c, tab, GOLD if on else None, on, radius=12, weight=1)
        c.put(((tab[0] + tab[2]) / 2, y0 + 22), name, LABEL, GOLD if on else MUTED, "mm")
        ui.callback(tab, lambda name=name: screen.choose(tab=name))
    (find if screen.tab == TABS[0] else moment)(ui, c, app, screen, (x0, y0 + 54, x1, y1))


def kinds(ui, c, screen, x, y):
    return chips(ui, c, x, y, [(kind, KIND_WORDS[kind]) for kind in KINDS], screen.kind, lambda kind: screen.choose(kind=kind))


def mark(c, row, x, middle):
    """The band of a network or BT."""
    wifi = row["kind"] == WIFI
    color = live.band_color(row["band"]) if wifi else live.BT
    live.tag(c, (x, middle - 13, x + 46, middle + 13), (row["band"] or "?") if wifi else "BT", color, CAPTION)


def strength(c, right, middle, rssi):
    ink = rssi_color(rssi)
    live.bars(c, right - 30, round(middle) + 10, rssi, ink, tall=20)
    c.put((right - 40, middle), str(rssi), VALUE, ink, "rm")


def listing(ui, c, screen, rows, box, pitch, draw):
    """Cards to tap, one for each row, with the chosen one lit."""
    x0, y0, x1, y1 = box
    screen.VISIBLE = visible = max(1, (y1 - y0 + 6) // pitch)
    screen.clamp(len(rows), visible)
    for offset, row in enumerate(rows[screen.top:screen.top + visible]):
        index, y = screen.top + offset, y0 + offset * pitch
        selected = index == screen.index
        card = (x0, y, x1 - RAIL, y + pitch - 6)
        live.card(c, card, GOLD if selected else None, selected, radius=12, weight=1)
        draw(row, card, index)
    ui.scrollbar(c, screen, len(rows), visible, y0, y0 + visible * pitch - 6)


def identity(c, row, x, y, room):
    """The name over the address, or the address alone in the middle."""
    if row["name"]:
        c.text((x, y + 20), row["name"], LABEL, TEXT, width=room, anchor="lm")
        c.text((x, y + 42), row["mac"], SMALL, MUTED, width=room, anchor="lm")
    else:
        c.text((x, y + 20), row["mac"], LABEL, TEXT, width=room, anchor="lm")
        c.text((x, y + 42), "No name", SMALL, FAINT, width=room, anchor="lm")


def find(ui, c, app, screen, box):
    x0, y0, x1, y1 = box
    field = (x0, y0, x1 - (120 if screen.text else 0), y0 + 52)
    live.card(c, field, GOLD, bool(screen.text), radius=14, weight=1)
    c.draw.ellipse((x0 + 20, y0 + 16, x0 + 34, y0 + 30), outline=c.hue(GOLD), width=3)
    c.line((x0 + 32, y0 + 29, x0 + 38, y0 + 36), fill=GOLD, width=3)
    c.text((x0 + 54, y0 + 26), screen.text or "Search a name or an address in every log", font("ui", 20), TEXT if screen.text else MUTED,
           width=field[2] - x0 - 70, anchor="lm")
    ui.callback(field, lambda: screen.search(app))
    if screen.text:
        button(ui, c, (x1 - 110, y0, x1, y0 + 52), "Clear", lambda: screen.choose(text=""))
    y = y0 + 62
    kinds(ui, c, screen, x0, y)
    words = "↕  " + screen.sort
    wide = round(c.text_width("↕  Most logs", LABEL)) + 34
    button(ui, c, (x1 - wide, y, x1, y + 42), words, lambda: screen.next("sort", ("Newest", "Most logs", "Strongest", "Name")))
    y += 52
    found, note = screen.found, state(app, screen)
    area = (x0, y, x1, y1)
    if found is None or not found["rows"]:
        if note and (found is None or not screen.totals or not screen.totals["devices"] or screen.problem):
            return nothing(c, area, *note)
        if found is None:
            return nothing(c, area, "Searching…", "Looking in every saved log.", GOLD)
        if not screen.totals or not screen.totals["devices"]:
            return nothing(c, area, "No logs to search yet", "Every wardrive you save can be searched here.")
        return nothing(c, area, "Nothing found", "No %s in your logs has “%s” in its name or address." % (
            {"all": "device", "bluetooth": "Bluetooth device", "wifi": "network"}[screen.kind], screen.text)
            if screen.text else "Your logs hold none of these.")
    total, logs = found["total"], screen.totals["logs"] if screen.totals else 0
    words = many(total, "device") + " in " + many(logs, "log")
    if total > len(found["rows"]):
        words += "  ·  the first %s are listed" % count(len(found["rows"]))
    c.put((x0 + 4, y + 10), words, SMALL, MUTED, "lm")
    c.put((x1 - 4, y + 10), reading_words(app), SMALL, GOLD, "rm")

    def draw(row, card, index):
        a, b, right, _ = card
        mark(c, row, a + 12, b + 30)
        strength(c, right - 12, b + 20, row["rssi"])
        when = day(row["last"]) + "  " + hour(row["last"]) if row["last"] else "Time not recorded"
        c.put((right - 12, b + 42), when, SMALL, MUTED, "rm")
        c.put((right - 190, b + 30), many(row["logs"], "log"), BODY, GOLD if row["logs"] > 1 else MUTED, "rm")
        identity(c, row, a + 72, b, right - 276 - a - 72)
        ui.row_target(card, index)
    listing(ui, c, screen, found["rows"], (x0, y + 26, x1, y1), 66, draw)


def moment(ui, c, app, screen, box):
    x0, y0, x1, y1 = box
    times, side = screen.times(), 128
    for i, label in enumerate(("WHEN", "WHERE")):
        c.put((x0 + 4, y0 + 24 + i * 56), label, CAPTION, MUTED, "lm")
    a, arrow = x0 + 74, 52
    if screen.log is not None:
        words = span(*screen.log)
    else:
        words = day(screen.at) + "  " + hour(screen.at) if screen.at is not None else "Any time"
    steps = times is not None
    right = x1 - side - GAP
    middle = right - (2 * (arrow + 6) if steps else 0)
    button(ui, c, (a, y0, middle, y0 + 48), words, lambda: screen.pick_time(app), True)
    if steps:
        button(ui, c, (middle + 6, y0, middle + 6 + arrow, y0 + 48), "◀", lambda: screen.step(-1))
        button(ui, c, (right - arrow, y0, right, y0 + 48), "▶", lambda: screen.step(1))
    button(ui, c, (x1 - side, y0, x1, y0 + 48), "Whole log" if screen.log else minutes(screen.window),
           (lambda: screen.set_time((screen.log[0] + screen.log[1]) // 2)) if screen.log else
           lambda: screen.next("window", (1, 5, 15, 60, 720)))
    y = y0 + 56
    place = "%.5f, %.5f" % screen.place if screen.place else "Anywhere"
    button(ui, c, (a, y, right, y + 48), place, lambda: screen.pick_place(app), screen.place is not None)
    if screen.place:
        button(ui, c, (x1 - side, y, x1, y + 48), "Within " + human_distance(screen.radius),
               lambda: screen.next("radius", (25, 50, 100, 250, 500, 1000, 5000)))
    else:
        def on_map():
            fix = app.gps.snapshot()
            app.push(PlacePicker(screen, (fix["latitude"], fix["longitude"]) if fix.get("valid") and
                                 fix.get("latitude") is not None else None))
        button(ui, c, (x1 - side, y, x1, y + 48), "Map", on_map)
    y += 58
    end = kinds(ui, c, screen, x0, y) if screen.view == "Devices" else x0
    if screen.place:
        for name, words in (("Times", "Times I was here"),) if screen.view == "Devices" else (("Devices", "‹  Devices"),):
            wide = round(c.text_width(words, LABEL)) + 30
            left = x1 - wide if screen.view == "Devices" else end
            button(ui, c, (left, y, left + wide, y + 42), words, lambda name=name: screen.choose(view=name))
    y += 50
    found, note, area = screen.found, state(app, screen), (x0, y, x1, y1)
    rows = screen.rows()
    if not rows:
        if note and (found is None or screen.problem or not screen.totals or not screen.totals["devices"]):
            return nothing(c, area, *note)
        if screen.totals and not screen.totals["devices"]:
            return nothing(c, area, "No logs to search yet", "Every wardrive you save can be searched here.")
        if found is None:
            return nothing(c, area, "Searching…", "Looking in every saved log.", GOLD)
        nothing(c, area, "Nothing heard then and there" if times and screen.place else "Nothing heard then" if times else
                "Nothing heard there", "Try more minutes or a wider area." if screen.place else "No log covers this time.", icon="pin")
        nearest = found.get("nearest") if isinstance(found, dict) else None
        if nearest is not None:
            button(ui, c, ((x0 + x1) // 2 - 190, y1 - 76, (x0 + x1) // 2 + 190, y1 - 24),
                   "Go to the closest: " + day(nearest) + "  " + hour(nearest), screen.go_nearest, True)
        return
    if screen.view == "Times" and isinstance(found, list):
        c.put((x0 + 4, y + 10), "You were within %s %s" % (human_distance(screen.radius), many(len(rows), "time")), SMALL, MUTED, "lm")

        def draw(row, card, index):
            a, b, right, _ = card
            c.put((a + 18, b + 30), span(row["first"], row["last"]), LABEL, TEXT, "lm")
            c.put((right - 16, b + 20), many(row["devices"], "device"), LABEL, GOLD, "rm")
            c.put((right - 16, b + 42), log_words(row), SMALL, MUTED, "rm")
            ui.row_target(card, index)
        return listing(ui, c, screen, rows, (x0, y + 26, x1, y1), 66, draw)
    words = many(found["total"], "device") + " from " + many(found["logs"], "log")
    if screen.log is None and times:
        words += "  ·  " + span(*times, full=False)
    if found["total"] > len(rows):
        words += "  ·  the strongest %s are listed" % count(len(rows))
    c.put((x0 + 4, y + 10), words, SMALL, MUTED, "lm")
    c.put((x1 - 4, y + 10), reading_words(app), SMALL, GOLD, "rm")

    def draw(row, card, index):
        a, b, right, _ = card
        mark(c, row, a + 12, b + 30)
        strength(c, right - 12, b + 20, row["rssi"])
        source = log_words(row["log"]) + (" +%d" % (len(row["in"]) - 1) if len(row["in"]) > 1 else "")
        c.put((right - 12, b + 42), source, SMALL, GOLD, "rm")
        c.put((right - 112, b + 20), span(row["first"], row["last"], full=times is None), BODY, TEXT, "rm")
        identity(c, row, a + 72, b, right - (390 if times is None else 250) - a - 72)
        ui.row_target(card, index)
    listing(ui, c, screen, rows, (x0, y + 26, x1, y1), 66, draw)


def device(ui, c, app, screen, box):
    x0, y0, x1, y1 = box
    found = screen.found
    if found is None:
        note = state(app, screen)
        if note and not (app.history.reader is None and screen._for is None):
            return nothing(c, box, *note)
        if app.history.reader is None and not screen.problem and screen._for and app.history.idle():
            return nothing(c, box, "Not in your logs", "%s is in none of the logs saved on this device." % screen.mac)
        return nothing(c, box, "Searching…", "Looking in every saved log.", GOLD)
    row, visits = found["device"], found["visits"]
    color = live.band_color(row["band"]) if row["kind"] == WIFI else live.BT
    live.card(c, (x0, y0, x1, y0 + 76), color, True, radius=16)
    mark(c, row, x0 + 16, y0 + 38)
    c.text((x0 + 78, y0 + 26), row["name"] or "No name", font("bold", 24), TEXT if row["name"] else MUTED, width=x1 - x0 - 190, anchor="lm")
    words = [row["mac"], {"BLE": "Bluetooth LE", "BT": "Bluetooth"}.get(row["kind"], "Wi-Fi")]
    if row["kind"] == WIFI:
        words += [SECURITY_NAMES.get(row["security"], row["security"]), "channel %d" % row["channel"] if row["channel"] else ""]
    if found["names"]:
        words.append("also " + ", ".join(found["names"]))
    c.text((x0 + 78, y0 + 54), "  ·  ".join(word for word in words if word), SMALL, MUTED, width=x1 - x0 - 190, anchor="lm")
    strength(c, x1 - 16, y0 + 38, row["rssi"])
    y = y0 + 86
    wide = (x1 - x0 - 3 * GAP) // 4
    facts = [("FIRST HEARD", time_words(row["first"])), ("LAST HEARD", time_words(row["last"])), ("VISITS", count(len(visits))),
             ("LOGS", count(row["logs"]))]
    for i, (label, value) in enumerate(facts):
        a = x0 + i * (wide + GAP)
        tile(c, (a, y, a + wide, y + 64), label, value, GOLD if i == 3 else TEXT, (22, 19, 17, 15))
    y += 64 + GAP
    visit = screen.visit()
    # The visits need four rows before the map grows.
    tall = max(150, min(230, y1 - y - 26 - 4 * 56 - 64 - GAP))
    spots = [(*place, CYAN, 5) for other in visits if other is not visit for place in other["places"][:400]]
    spots += [(*place, GOLD, 5) for place in visit["places"][:400]] + ([(visit["lat"], visit["lon"], GOLD, 9)] if visit["lat"] is not None else [])
    screen.tab = screen.index
    area = (x0, y, x1, y + tall)
    if len(screen.pictures) > 8:
        screen.pictures.clear()
    if not show_chart(c, screen, area, [], spots, [(GOLD, "This visit"), (CYAN, "Other visits")]):
        live.card(c, area)
        c.put(((x0 + x1) / 2, y + tall / 2), "Heard without a GPS position", BODY, MUTED, "mm")
    y += tall + GAP
    c.put((x0 + 4, y + 8), "WHERE AND WHEN IT WAS HEARD", CAPTION, MUTED, "lm")
    c.put((x1 - 4, y + 8), reading_words(app), SMALL, GOLD, "rm")

    def draw(row, card, index):
        a, b, right, _ = card
        c.put((a + 16, b + 16), span(row["first"], row["last"]), LABEL, TEXT, "lm")
        place = "%.5f, %.5f" % (row["lat"], row["lon"]) if row["lat"] is not None else "No position"
        c.put((a + 16, b + 36), place + "  ·  heard " + many(row["times"], "time"), SMALL, MUTED, "lm")
        strength(c, right - 12, b + 16, row["rssi"])
        c.put((right - 12, b + 36), log_words(row), SMALL, GOLD, "rm")
        # The first tap chooses the visit and shows it on the map. The buttons below act on it.
        ui.row_target(card, index, None)
    listing(ui, c, screen, visits, (x0, y + 24, x1, y1 - 60), 56, draw)
    half = (x1 - x0 - GAP) // 2
    button(ui, c, (x0, y1 - 50, x0 + half, y1), "Who else was here?", lambda: screen.others(app), True)
    button(ui, c, (x1 - half, y1 - 50, x1, y1), "Open this log", lambda: open_log(app, screen.visit()))


def time_words(epoch):
    import time
    return time.strftime("%b %d  %H:%M", time.localtime(epoch)) if epoch else "–"


def picker(ui, c, app, screen, box):
    """Every route, around the middle that Use this place takes."""
    x0, y0, x1, y1 = box
    if screen.center is None:
        note = state(app, screen)
        if screen.found is None and not note:
            note = "Reading your routes…", "", GOLD
        return nothing(c, box, *(note or ("No routes yet", "Your logs hold no positions, and there is no GPS fix.")), icon="pin")
    area = (x0, y0, x1, y1 - 60)
    live.card(c, area)
    size = (x1 - x0 - 8, area[3] - y0 - 8)
    here = app.gps.snapshot()
    here = (here["latitude"], here["longitude"]) if here.get("valid") and here.get("latitude") is not None else None
    key = screen.center, screen.scale, size, c.hue(SURFACE), here, screen.page.radius
    if key not in screen.pictures:
        screen.pictures.clear()
        screen.pictures[key] = routes(c, size, screen.found or [], screen.center, screen.scale, here, screen.page.radius)
    c.paste(screen.pictures[key], (x0 + 4, y0 + 4))
    middle = (x0 + x1) // 2, (y0 + area[3]) // 2
    ui.spot(area, lambda x, y: screen.shift(x - middle[0], y - middle[1]))
    long, words = scale_words(screen.scale, 130)
    c.line((x1 - 22 - long, area[3] - 20, x1 - 22, area[3] - 20), fill=TEXT, width=2)
    c.put((x1 - 22 - long / 2, area[3] - 33), words, SMALL, TEXT, "mm")
    c.put((x0 + 18, y0 + 24), "%.5f, %.5f" % screen.center, VALUE, TEXT, "lm")
    c.put((x0 + 18, y0 + 48), "Tap a spot to put it in the middle", SMALL, MUTED, "lm")
    if here:
        live.dot(c, x0 + 24, area[3] - 22, GREEN, 10)
        c.put((x0 + 38, area[3] - 22), "You are here", SMALL, MUTED, "lm")
    for i, (sign, by) in enumerate((("+", .5), ("–", 2))):
        button(ui, c, (x1 - 66, y0 + 14 + i * 62, x1 - 14, y0 + 66 + i * 62), sign, lambda by=by: screen.zoom(by))
    button(ui, c, (x0, y1 - 50, x1, y1), "Use this place", lambda: screen.use(app), True)


def routes(c, size, lines, center, scale, here, radius):
    w, h = size
    k, paper = 2, c.hue(SURFACE)
    image = Image.new("RGB", (w * k, h * k), paper)
    d = ImageDraw.Draw(image)
    grid = mix(c.hue(LINE), paper, .55)
    for x in range(w // 2 % 40, w, 40):
        d.line((x * k, 0, x * k, h * k), fill=grid)
    for y in range(h // 2 % 40, h, 40):
        d.line((0, y * k, w * k, y * k), fill=grid)
    shrink = max(.01, math.cos(math.radians(center[0])))

    def at(lat, lon):
        return ((w / 2 + ((lon - center[1] + 180) % 360 - 180) * shrink * store.METERS / scale) * k,
                (h / 2 - (lat - center[0]) * store.METERS / scale) * k)
    ink = mix(c.hue(CYAN), paper, .75)
    for line in lines:
        points = [at(*point[:2]) for point in line]
        # Most routes are far from what is on screen.
        if not points or max(p[0] for p in points) < 0 or min(p[0] for p in points) > w * k or \
                max(p[1] for p in points) < 0 or min(p[1] for p in points) > h * k:
            continue
        if len(points) > 1:
            d.line([value for point in points for value in point], fill=ink, width=3 * k, joint="curve")
        else:
            x, y = points[0]
            d.ellipse((x - 4, y - 4, x + 4, y + 4), fill=ink)
    if here:
        x, y = at(*here)
        d.ellipse((x - 14, y - 14, x + 14, y + 14), fill=c.hue(GREEN), outline=paper, width=4)
    x, y, r, gold = w * k / 2, h * k / 2, radius / scale * k, c.hue(GOLD)
    if r > 10:
        d.ellipse((x - r, y - r, x + r, y + r), outline=gold, width=3)
    for a, b in ((-1, 0), (1, 0), (0, -1), (0, 1)):
        d.line((x + a * 10, y + b * 10, x + a * 34, y + b * 34), fill=gold, width=5)
    d.ellipse((x - 5, y - 5, x + 5, y + 5), fill=gold)
    return image.resize(size, Image.Resampling.LANCZOS)
