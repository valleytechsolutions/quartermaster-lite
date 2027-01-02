"""Draws Logs, the report on one log and the end of a drive, on both handheld screens.

Each page fills the box it is given, which is 688 pixels wide on the 720 screen and 786 on the TypixDeck. Drawing reads
the report and never changes it.
"""

import math

from PIL import Image, ImageDraw

from quartermaster.logbook import drives
from quartermaster.modes import report
from quartermaster.online import accounts, uploads
from quartermaster.ui import recon_screens
from quartermaster.ui.gfx import (AMBER, CYAN, FAINT, GOLD, GREEN, LINE, MUTED, RED, SURFACE, SURFACE_2, TEXT, clock,
                                  font, human_distance, mix, rssi_color)
from quartermaster.ui.keys import Key
from quartermaster.ui.report_text import SECURITY_NAMES, verdict_text
from quartermaster.ui.screens.base import size_text, when
from quartermaster.ui.screens.logs import LOG_TYPES, TYPE_NAMES, Logs, drive_marks
from quartermaster.ui.screens.report import CLASS_COLOR, GRADE_COLOR, LEVEL_COLOR, SIGNAL_NAMES, SIGNAL_TINT, share
from quartermaster.ui.screens.uploads import headline

from qmhistory.screens import at_pixel
from qmlite import live
from qmreport import held, reading
from qmreport.screens import VIEWS, LogReport, clock_of, span

GAP = 10
RAIL = 34                       # room at the right of a list for the scroll bar
SMALL, BODY = font("ui", 15), font("ui", 17)
CAPTION, LABEL, VALUE = font("monob", 14), font("bold", 17), font("monob", 16)
MARKS = {"done": ("Sent", GREEN), "waiting": ("Waiting", AMBER), "rejected": ("Refused", RED)}


def count(number):
    return "{:,}".format(number)


def many(number, one, more=None):
    return "%s %s" % (count(number), one if number == 1 else more or one + "s")


def press(app, screen, name):
    if app.screen is screen:
        screen.handle(Key(name, name if len(name) == 1 else ""), app)


def paint(ui, c, app, screen, box):
    if isinstance(screen, LogReport):
        log(ui, c, app, screen, box)
    elif isinstance(screen, Logs):
        logs(ui, c, app, screen, box)
    else:
        saved(ui, c, app, screen, box)


def button(ui, c, box, words, action, strong=False, color=GOLD):
    live.card(c, box, color if strong or color != GOLD else None, strong, radius=12, weight=1)
    c.text(((box[0] + box[2]) / 2, (box[1] + box[3]) / 2), words, LABEL, color if strong or color != GOLD else TEXT,
           width=box[2] - box[0] - 14, anchor="mm")
    ui.callback(box, action)


def chips(ui, c, x, y, options, chosen, choose, tall=42):
    """A row of choices, one of them lit. Returns where the row ends."""
    for value, words in options:
        wide = round(c.text_width(words, BODY)) + 28
        on = value == chosen
        live.card(c, (x, y, x + wide, y + tall), GOLD if on else None, on, radius=12, weight=1)
        c.put((x + wide / 2, y + tall / 2), words, BODY, GOLD if on else MUTED, "mm")
        ui.callback((x, y - 4, x + wide, y + tall + 4), lambda value=value: choose(value))
        x += wide + 8
    return x


def meter(c, x0, y, x1, part, color, tall=10):
    c.rect((x0, y, x1, y + tall), fill=SURFACE_2, radius=tall // 2)
    if part > 0:
        # A bar shorter than its round ends is a dot.
        wide = round((x1 - x0) * min(1, part))
        c.rect((x0, y, x0 + (wide if wide > 1.6 * tall else tall), y + tall), fill=color, radius=tall // 2)


def tile(c, box, label, value, color=TEXT, sizes=(36, 30, 25, 20)):
    x0, y0, x1, y1 = box
    live.card(c, box, color if color != TEXT else None)
    c.text((x0 + 16, y0 + 20), label, CAPTION, MUTED, width=x1 - x0 - 26, anchor="lm")
    face = next((font("display", size) for size in sizes if c.text_width(value, font("display", size)) <= x1 - x0 - 30),
                font("display", sizes[-1]))
    c.text((x0 + 15, (y0 + y1) / 2 + 13), value, face, color, width=x1 - x0 - 26, anchor="lm")


def rows_that_fit(screen, total, room, pitch):
    """Set the screen's scrolling for a list. Returns how many rows show."""
    screen.VISIBLE = visible = max(1, int(room // pitch))
    screen.scrollable = max(0, total - visible)
    screen.top = screen.index = max(0, min(screen.top, screen.scrollable))
    return visible


def nothing(c, box, title, detail, color=MUTED, icon="folder"):
    x0, y0, x1, y1 = box
    live.card(c, box)
    middle, center = (y0 + y1) // 2, (x0 + x1) / 2
    live.icon(c, icon, round(center) - 24, middle - 92, 48, color)
    c.text((center, middle - 12), title, font("bold", 24), TEXT, width=x1 - x0 - 40, anchor="mm")
    for i, line in enumerate(c.wrap(detail, x1 - x0 - 90, BODY)[:4]):
        c.put((center, middle + 26 + i * 25), line, BODY, MUTED, "mm")


# --- Logs -------------------------------------------------------------------------------------------------------

TABS = dict(TYPE_NAMES, mesh="LoRa")
EMPTY = {"aircraft": ("No aircraft logs yet", "Open Radio, then Aircraft. What it hears is saved here when you leave it, and "
                      "every hour. A wardrive saves its aircraft too."),
         "mesh": ("No LoRa logs yet", "Open Radio, then LoRa. The nodes it hears are saved here when you leave it, and every "
                  "hour. A wardrive saves its nodes too.")}


def upload_listed(app, files):
    """Send the finished logs of one tab."""
    names = [name for entry in files if not (entry["active"] or entry.get("local")) for name in drives.names(entry)]
    if names:
        app.upload_now(names)


def logs(ui, c, app, screen, box):
    """Every saved log, what it holds and where it went. A tap opens its report."""
    x0, y0, x1, y1 = box
    search = (x0, y0, x1, y0 + 46)
    live.card(c, search, radius=14, weight=1)
    c.draw.ellipse((x0 + 18, y0 + 13, x0 + 31, y0 + 26), outline=c.hue(GOLD), width=3)
    c.line((x0 + 29, y0 + 25, x0 + 35, y0 + 32), fill=GOLD, width=3)
    c.text((x0 + 50, y0 + 23), "Search every log by device, or by time and place", BODY, MUTED, width=x1 - x0 - 90, anchor="lm")
    ui.callback(search, app.open_history)
    y0 += 56
    files, status = screen.files(app), app.upload_status()
    screen.refresh = 1.0 if status["next_try"] and not status["current"] else 2.0

    def choose(kind):
        screen.__init__(kind)
    chips(ui, c, x0, y0, [(kind, TABS[kind]) for kind in LOG_TYPES], screen.kind, choose)
    listens = screen.kind in ("aircraft", "mesh")
    if any(not entry.get("local") for entry in files):
        button(ui, c, (x1 - 128, y0, x1, y0 + 42), "Upload all", (lambda: press(app, screen, "U")) if screen.kind == "all" else
               lambda: upload_listed(app, files))
    words, color = headline(status, app.uploader.clock(), "Tap Upload all")
    saved_keys = app.accounts()
    if files and screen.kind != "all" and status["keys"] and not status["current"] and not status.get("queue_error"):
        # The line above counts every log. A tab counts its own.
        waiting = sum("waiting" in drive_marks(app, entry, saved_keys).values() for entry in files
                      if not (entry["active"] or entry.get("local")))
        words, color = many(len(files), "log") + ("  ·  %s waiting to upload" % count(waiting) if waiting else ""), \
            AMBER if waiting else MUTED
    c.text((x0 + 4, y0 + 66), words, BODY, color, width=x1 - x0 - 120, anchor="lm")
    c.put((x1 - 2, y0 + 66), "Automatic" if status["auto"] else "Manual", SMALL, MUTED, "rm")
    first = y0 + 88
    if not files:
        nothing(c, (x0, first, x1, y1), *(EMPTY.get(screen.kind) or screen.empty_words()))
        return
    pitch = 76
    screen.VISIBLE = visible = (y1 - first + 8) // pitch
    screen.clamp(len(files), visible)
    driven = held.wardrives(app.log_files())
    services = [service for service in uploads.SERVICES if not listens or service != "wigle"]      # it takes neither
    for offset, entry in enumerate(files[screen.top:screen.top + visible]):
        index, y = screen.top + offset, first + offset * pitch
        selected = index == screen.index
        row = (x0, y, x1 - RAIL, y + pitch - 8)
        live.card(c, row, GOLD if selected else None, selected, radius=12, weight=1)
        kind, icon, tint = ("Aircraft", "plane", CYAN) if entry.get("aircraft") else ("LoRa", "mesh", GREEN) \
            if entry.get("mesh") else ("Local only", "folder", AMBER) if entry.get("local") else ("Wi-Fi / BT", "wifi", GOLD)
        live.icon(c, icon, x0 + 18, y + 19, 30, tint)
        c.put((x0 + 66, y + 23), when(entry["epoch"]), font("bold", 20), TEXT, "lm")
        parts = len(drives.parts(entry))
        if entry.get("aircraft") or entry.get("mesh"):
            detail = held.words(app, entry, driven, listens)
        else:
            detail = kind + "  ·  " + size_text(entry["size"]) + ("  ·  %d parts" % parts if parts > 1 else "")
        c.text((x0 + 66, y + 48), detail, SMALL, tint if listens else MUTED,
               width=x1 - RAIL - 40 - 92 * len(services) - x0 - 66, anchor="lm")
        right = x1 - RAIL - 40
        if entry["active"]:
            live.tag(c, (right - 110, y + 20, right, y + 48), "Recording", RED, CAPTION)
        elif entry.get("local"):
            c.put((right, y + 34), "Never uploaded", SMALL, MUTED, "rm")
        else:
            marks = drive_marks(app, entry, saved_keys)
            for service in reversed(services):
                name, mark = accounts.SERVICE_NAMES[service], marks[service]
                said, ink = MARKS.get(mark, ("–" if mark == "none" else "No key", FAINT))
                c.put((right, y + 23), name, CAPTION, MUTED if mark in MARKS else FAINT, "rm")
                c.put((right, y + 47), said, SMALL, ink, "rm")
                right -= 92
        c.line((x1 - RAIL - 24, y + 26, x1 - RAIL - 16, y + 34, x1 - RAIL - 24, y + 42), fill=GOLD if selected else MUTED, width=2)
        ui.row_target(row, index)
    ui.scrollbar(c, screen, len(files), visible, first, first + visible * pitch - 8)


# --- the end of a drive -----------------------------------------------------------------------------------------

def saved(ui, c, app, screen, box):
    x0, y0, x1, y1 = box
    c.text((x0 + 4, y0 + 22), "Wardrive saved" if "SAVED" in screen.title.upper() else "Wardrive ended", font("display", 30), TEXT, anchor="lm")
    first, rows = y0 + 50, screen.rows()
    live.card(c, (x0, first, x1, first + 44 * len(rows) + 10))
    for i, (label, value) in enumerate(rows):
        y = first + 27 + i * 44
        if i:
            c.line((x0 + 18, y - 22, x1 - 18, y - 22), fill=LINE)
        c.put((x0 + 20, y), label, BODY, MUTED, "lm")
        c.text((x1 - 20, y), value, font("bold", 20), TEXT, width=(x1 - x0) * .6, anchor="rm")
    words, color = (screen.s["failed"], RED) if screen.s["failed"] else screen.sentence(app)
    for i, line in enumerate(c.wrap(words, x1 - x0 - 12, BODY)[:2]):
        c.put((x0 + 6, first + 44 * len(rows) + 32 + i * 24), line, BODY, color, "lm")
    if screen.saved:
        wide = (x1 - x0, y1 - 128, y1 - 66)
        button(ui, c, (x0, wide[1], x1, wide[2]), "Open the report", lambda: press(app, screen, "R"), True)
    choices = [(words, name) for name, words in (("U", "Upload now"), ("L", "Logs"), ("W", "New drive"))
               if any(hint[0] == name for hint in screen.hints(app))]
    each = (x1 - x0 - GAP * (len(choices) - 1)) / len(choices)
    for i, (words, name) in enumerate(choices):
        left = round(x0 + i * (each + GAP))
        button(ui, c, (left, y1 - 54, round(left + each), y1), words, lambda name=name: press(app, screen, name))


# --- a report ---------------------------------------------------------------------------------------------------

def log(ui, c, app, screen, box):
    x0, y0, x1, y1 = box
    if len(screen.tabs) > 1:
        words = {"List": "Aircraft" if screen.entry.get("aircraft") else "Nodes"}
        wide = (x1 - x0) / len(screen.tabs)
        for i, name in enumerate(screen.tabs):
            tab = (round(x0 + i * wide) + 2, y0, round(x0 + (i + 1) * wide) - 3, y0 + 42)
            on = name == screen.tab
            live.card(c, tab, GOLD if on else None, on, radius=12, weight=1)
            c.text(((tab[0] + tab[2]) / 2, y0 + 21), words.get(name, name), BODY, GOLD if on else MUTED,
                   width=tab[2] - tab[0] - 6, anchor="mm")
            ui.callback((tab[0] - 2, y0 - 6, tab[2] + 2, y0 + 48), lambda name=name: screen.choose(tab=name))
        y0 += 54
    area = (x0, y0, x1, y1)
    screen.scrollable = 0
    if screen.tab == "Log":
        return log_page(ui, c, app, screen, area)
    note = screen.notice(app)
    if note:
        return nothing(c, area, *note)
    if "more" in screen.report:
        page = {"Overview": overview, "Security": security, "Signal": signal, "Drive": journey, "Alerts": alerts,
                "Networks": networks}[screen.tab]
    else:
        page = {"Overview": kind_overview, "Map": kind_map, "List": kind_list}[screen.tab]
    page(ui, c, app, screen, area)


def overview(ui, c, app, screen, box):
    x0, y0, x1, y1 = box
    r, more = screen.report, screen.report["more"]
    left = x0 + round((x1 - x0) * .34)
    color = GRADE_COLOR[r["grade"][0]] if r["grade"] else FAINT
    live.card(c, (x0, y0, left, y0 + 172), color, True, radius=16)
    c.put((x0 + 18, y0 + 22), "WI-FI SECURITY", CAPTION, MUTED, "lm")
    middle = (x0 + left) / 2
    c.put((middle, y0 + 82), r["grade"][0] if r["grade"] else "–", font("display", 82), color, "mm")
    c.put((middle, y0 + 133), "%d of 100" % r["score"] if r["grade"] else "No Wi-Fi", LABEL, TEXT, "mm")
    meter(c, x0 + 20, y0 + 150, left - 20, (r["score"] or 0) / 100, color, 8)
    wide, x = (x1 - left - 2 * GAP) // 2, left + GAP
    for i, (label, value, tint) in enumerate((
            ("WI-FI", count(r["wifi"]), GOLD), ("BLUETOOTH", count(r["bluetooth"]), live.BT),
            ("DISTANCE", human_distance(r["distance_m"]) if r["distance_m"] >= 1 else "–", TEXT),
            ("TIME", clock(r["duration"]), TEXT))):
        a, b = x + (i % 2) * (wide + GAP), y0 + (i // 2) * 91
        tile(c, (a, b, a + wide, b + 81), label, value, tint)
    y = y0 + 172 + GAP
    timeline(c, (x0, y, x1, y + 122), r)
    y += 122 + GAP
    raised = sum(item["alert"] for item in more["alerts"])
    links = [(many(raised, "alert") if raised else "No alerts", RED if raised else GREEN, lambda: screen.choose(tab="Alerts"))]
    for kind, words, tint in (("aircraft", "aircraft", CYAN), ("mesh", "mesh", GREEN)):
        if kind in more["companions"]:
            total = more["companions"][kind][1]
            links.append((many(total, words, words), tint,
                          lambda kind=kind: screen.open_companion(app, kind)))
    links.append((many(len(more["names"]), "name"), GOLD, lambda: (screen.choose(tab="Networks"), screen.look("Names"))))
    wide = (x1 - x0 - GAP * (len(links) - 1)) / len(links)
    for i, (words, tint, action) in enumerate(links):
        a = round(x0 + i * (wide + GAP))
        part = (a, y, round(a + wide), y + 44)
        live.card(c, part, tint, radius=12)
        live.dot(c, a + 20, y + 22, tint, 9)
        c.text((a + 36, y + 22), words, BODY, TEXT, width=wide - 62, anchor="lm")
        c.line((part[2] - 18, y + 16, part[2] - 12, y + 22, part[2] - 18, y + 28), fill=MUTED, width=2)
        ui.callback(part, action)
    y += 44 + GAP
    findings(ui, c, screen, (x0, y, x1, y1))


def timeline(c, box, r):
    """New devices over the drive: Wi-Fi below, Bluetooth on top of it."""
    x0, y0, x1, y1 = box
    live.card(c, box)
    c.put((x0 + 18, y0 + 20), "NEW DEVICES OVER THE DRIVE", CAPTION, MUTED, "lm")
    c.put((x1 - 18, y0 + 20), span(r), SMALL, MUTED, "rm")
    minutes = r["more"]["minutes"]
    if not minutes:
        return
    first, last = min(minutes), max(minutes)
    total = last - first + 1
    slots = min(total, (x1 - x0 - 36) // 8)
    sums = [[0, 0] for _ in range(slots)]
    for minute, pair in minutes.items():
        slot = sums[(minute - first) * slots // total]
        slot[0] += pair[0]
        slot[1] += pair[1]
    most = max(a + b for a, b in sums) or 1
    floor, room, pitch = y1 - 14, y1 - y0 - 52, (x1 - x0 - 36) / slots
    c.line((x0 + 18, floor + 1, x1 - 18, floor + 1), fill=LINE)
    for i, (a, b) in enumerate(sums):
        left, right = round(x0 + 18 + i * pitch), round(x0 + 18 + (i + 1) * pitch) - (2 if pitch >= 5 else 1)
        high, tall = round(room * a / most), round(room * (a + b) / most)
        if b:
            c.rect((left, floor - max(tall, high + 1), right, floor - high), fill=live.BT)
        if a:
            c.rect((left, floor - max(1, high), right, floor), fill=GOLD)


def findings(ui, c, screen, box):
    x0, y0, x1, y1 = box
    live.card(c, box)
    r = screen.report
    lines = []
    if r["grade"]:
        tint = GRADE_COLOR[r["grade"][0]]
        lines += [(text, tint, tint if i == 0 else None) for i, text in
                  enumerate(c.wrap(verdict_text(r["grade"][1]), x1 - x0 - 66 - RAIL, LABEL))]
    for level, text in screen.lines:
        tint = LEVEL_COLOR[level]
        lines += [(part, TEXT, tint if i == 0 else None) for i, part in
                  enumerate(c.wrap(text, x1 - x0 - 66 - RAIL, BODY))]
    if not lines:
        c.put(((x0 + x1) / 2, (y0 + y1) / 2), "This log is too small to say more about.", BODY, MUTED, "mm")
        return
    pitch = 25
    visible = rows_that_fit(screen, len(lines), y1 - y0 - 22, pitch)
    for i, (text, color, bullet) in enumerate(lines[screen.top:screen.top + visible]):
        y = y0 + 24 + i * pitch
        if bullet:
            live.dot(c, x0 + 22, y, bullet, 9)
        c.put((x0 + 40, y), text, LABEL if color != TEXT else BODY, color, "lm")
    ui.scrollbar(c, screen, len(lines), visible, y0 + 10, y1 - 10)


def network_row(c, x0, x1, y, device, tall=38):
    """One network or Bluetooth device on one line."""
    r, wifi = reading, bool(device[reading.SECURITY])
    color = live.band_color(device[r.BAND]) if wifi else live.BT
    middle = y + tall / 2
    live.tag(c, (x0 + 10, y + 7, x0 + 54, y + tall - 7), (device[r.BAND] or "?") if wifi else "BT", color, CAPTION)
    right = x1 - 12
    ink = rssi_color(device[r.RSSI])
    live.bars(c, right - 30, round(middle) + 10, device[r.RSSI], ink, tall=20)
    c.put((right - 40, middle), str(device[r.RSSI]), VALUE, ink, "rm")
    right -= 92
    c.put((right, middle), clock_of(device[r.FIRST]), SMALL, MUTED, "rm")
    right -= 54
    if wifi:
        c.put((right, middle), "ch %s" % (device[r.CHANNEL] or "?"), SMALL, MUTED, "rm")
        right -= 62
        name = {"WPA2/3": "WPA2/3", "OWE": "OWE", "EAP": "Enterprise"}.get(device[r.SECURITY], SECURITY_NAMES[device[r.SECURITY]])
        c.put((right, middle), name, CAPTION, CLASS_COLOR[device[r.SECURITY]], "rm")
        right -= 96
    name = device[r.NAME]
    c.text((x0 + 68, middle), name or device[r.MAC].upper(), BODY, TEXT if name else MUTED, width=right - x0 - 76, anchor="lm")


def to_history(ui, app, box, device):
    """A tap on a network or Bluetooth device shows every time and place it was heard, in every log."""
    ui.callback(box, lambda: app.open_device(device[reading.MAC], "wifi" if device[reading.SECURITY] else "bluetooth",
                                             device[reading.FIRST]))


def security(ui, c, app, screen, box):
    x0, y0, x1, y1 = box
    r = screen.report
    pitch, tall = 31, 31 * len(report.SECURITY_ORDER) + 18
    live.card(c, (x0, y0, x1, y0 + tall))
    most = max(r["security"].values()) or 1
    for i, label in enumerate(report.SECURITY_ORDER):
        total, y = r["security"][label], y0 + 24 + i * pitch
        c.text((x0 + 18, y), SECURITY_NAMES[label], BODY, TEXT if total else FAINT, width=140, anchor="lm")
        meter(c, x0 + 170, y - 5, x1 - 150, total / most, CLASS_COLOR[label])
        c.put((x1 - 76, y), count(total), VALUE, TEXT if total else FAINT, "rm")
        c.put((x1 - 18, y), share(total, r["wifi"]), SMALL, MUTED if total else FAINT, "rm")
    y = y0 + tall + GAP
    wide = (x1 - x0 - 2 * GAP) // 3
    for i, (label, key, tint) in enumerate((("WPS ON", "wps", AMBER), ("TKIP ONLY", "tkip", AMBER), ("HIDDEN NAME", "hidden", CYAN))):
        a = x0 + i * (wide + GAP)
        tile(c, (a, y, a + wide, y + 68), label, "%s  (%s)" % (count(r[key]), share(r[key], r["wifi"])) if r[key] else "0",
             tint if r[key] else TEXT, (26, 22, 18))
    y += 68 + GAP
    weak = screen.weak()
    live.card(c, (x0, y, x1, y1))
    c.put((x0 + 18, y + 22), "OPEN AND OUTDATED NETWORKS", CAPTION, MUTED, "lm")
    c.put((x1 - 18, y + 22), count(len(weak)), VALUE, RED if weak else GREEN, "rm")
    if not weak:
        c.put(((x0 + x1) / 2, (y + y1) / 2 + 14), "Every network heard has a password and no broken encryption.", BODY, MUTED, "mm")
        return
    first = y + 40
    visible = rows_that_fit(screen, len(weak), y1 - first - 6, 38)
    for i, device in enumerate(weak[screen.top:screen.top + visible]):
        network_row(c, x0 + 6, x1 - RAIL, first + i * 38, device)
        to_history(ui, app, (x0 + 6, first + i * 38, x1 - RAIL, first + i * 38 + 37), device)
    ui.scrollbar(c, screen, len(weak), visible, first, first + visible * 38 - 4)


def signal(ui, c, app, screen, box):
    """Every channel of each band, and how near the networks were."""
    x0, y0, x1, y1 = box
    r = screen.report
    tick, y = font("mono", 12), y0
    for band in report.BANDS:
        seen, color, total = r["more"]["channels"][band], live.band_color(band), r["bands"][band]
        live.card(c, (x0, y, x1, y + 118), color if total else None)
        c.put((x0 + 18, y + 28), band + " GHz", LABEL, color if total else FAINT, "lm")
        c.put((x0 + 18, y + 62), count(total), font("display", 30), TEXT if total else FAINT, "lm")
        c.put((x0 + 18, y + 92), share(total, r["wifi"]) + " of Wi-Fi", SMALL, MUTED, "lm")
        a, b = x0 + 140, x1 - 18
        numbers = sorted({live.channel(freq) for freq in live.PLAN[band]} | set(seen))
        pitch, most = (b - a) / len(numbers), max(seen.values(), default=0)
        floor = y + 94
        busiest = max(seen, key=lambda number: (seen[number], -number)) if seen else None
        spots = {}
        for i, number in enumerate(numbers):
            left, right = round(a + i * pitch), round(a + (i + 1) * pitch) - (3 if pitch > 12 else 1)
            spots[number] = (left + right) / 2
            high = round(74 * math.sqrt(seen[number] / most)) if number in seen else 0
            c.rect((left, floor - max(2, high), max(left, right), floor), radius=2 if right - left > 5 else 0,
                   fill=color if high else LINE)
        labels = [busiest] if busiest is not None else []
        for number in live.TICKS[band]:
            if number in spots and all(abs(spots[number] - spots[k]) > 34 for k in labels):
                labels.append(number)
        for number in labels:
            c.put((spots[number], y + 106), str(number), tick, TEXT if number == busiest else MUTED, "mm")
        if not seen:
            c.put(((a + b) / 2, y + 50), "None heard", BODY, FAINT, "mm")
        y += 118 + GAP
    live.card(c, (x0, y, x1, y1))
    c.put((x0 + 18, y + 20), "BEST SIGNAL OF EACH NETWORK, dBm", CAPTION, MUTED, "lm")
    most, pitch = max(r["signal"]) or 1, (y1 - y - 44) / len(SIGNAL_NAMES)
    for i, (name, total) in enumerate(zip(SIGNAL_NAMES, r["signal"])):
        at = y + 38 + pitch * (i + .5)
        c.put((x0 + 18, at), name, BODY, TEXT if total else FAINT, "lm")
        meter(c, x0 + 140, round(at) - 5, x1 - 150, total / most, rssi_color(SIGNAL_TINT[i]))
        c.put((x1 - 76, at), count(total), VALUE, TEXT if total else FAINT, "rm")
        c.put((x1 - 18, at), share(total, r["wifi"]), SMALL, MUTED if total else FAINT, "rm")


def scale_words(per_pixel, room):
    """(length in pixels, words) of a round distance that fits."""
    reach = room * per_pixel
    power = 10 ** math.floor(math.log10(max(reach, 1)))
    meters = max((power * n for n in (1, 2, 5) if power * n <= reach), default=power)
    return max(4, round(meters / per_pixel)), "%d km" % (meters / 1000) if meters >= 1000 else "%d m" % meters


def smooth(values, reach):
    """The mean of each value and its neighbors up to `reach` away."""
    sums = [0]
    for value in values:
        sums.append(sums[-1] + value)
    out = []
    for i in range(len(values)):
        a, b = max(0, i - reach), min(len(values), i + reach + 1)
        out.append((sums[b] - sums[a]) / (b - a))
    return out


def chart(c, size, lines, spots):
    """A map without streets: the route, brighter where more was found, and marks. North is up.

    lines: [[(lat, lon, found)]]. spots: [(lat, lon, color, radius)]. Returns a picture, or None without a place."""
    places = [(p[0], p[1]) for line in lines for p in line] + [(s[0], s[1]) for s in spots]
    if not places:
        return None
    w, h = size
    south, north = min(p[0] for p in places), max(p[0] for p in places)
    base = min(p[1] for p in places)
    wests = [(p[1] - base + 180) % 360 - 180 for p in places]       # a route may cross the date line
    west, east = min(wests), max(wests)
    shrink = max(.05, math.cos(math.radians((south + north) / 2)))
    meters = 111_195.0
    wide, tall = max((east - west) * shrink * meters, 1), max((north - south) * meters, 1)
    per_pixel = max(wide / (w - 60), tall / (h - 76), .25)
    k = 2
    paper = c.hue(SURFACE)
    image = Image.new("RGB", (w * k, h * k), paper)
    d = ImageDraw.Draw(image)
    grid = mix(c.hue(LINE), paper, .55)
    for x in range(40, w, 40):
        d.line((x * k, 0, x * k, h * k), fill=grid)
    for y in range(40, h, 40):
        d.line((0, y * k, w * k, y * k), fill=grid)

    def at(lat, lon):
        x = ((lon - base + 180) % 360 - 180 - (west + east) / 2) * shrink * meters / per_pixel + w / 2
        y = ((south + north) / 2 - lat) * meters / per_pixel + h / 2 - 8
        return x * k, y * k
    cold, hot = mix(c.hue(CYAN), paper, .55), c.hue(GOLD)
    # What was found is spread over some 20 pixels of the way, or a route would be all speckles.
    reach = max(1, round(10 * per_pixel / report.ROUTE_STEP_M))
    heats = [smooth([p[2] for p in line], reach) for line in lines]
    found = sorted(heat for line in heats for heat in line if heat)
    low, full = (found[int(.1 * (len(found) - 1))], found[int(.9 * (len(found) - 1))]) if found else (0, 1)
    for line, heat in zip(lines, heats):
        points = [at(p[0], p[1]) for p in line]
        for i in range(1, len(points)):
            tint = mix(hot, cold, max(0, min(1, (heat[i] - low) / (full - low))) if full > low else 0)
            d.line((*points[i - 1], *points[i]), fill=tint, width=4 * k)
            x, y = points[i]
            d.ellipse((x - 2 * k, y - 2 * k, x + 2 * k, y + 2 * k), fill=tint)
    ends = [(lines[0][0], GREEN), (lines[-1][-1], TEXT)] if lines else []
    for point, color in ends:
        x, y = at(point[0], point[1])
        d.ellipse((x - 8 * k, y - 8 * k, x + 8 * k, y + 8 * k), fill=c.hue(color), outline=paper, width=2 * k)
    for lat, lon, color, radius in spots:
        x, y = at(lat, lon)
        d.ellipse((x - radius * k, y - radius * k, x + radius * k, y + radius * k), fill=c.hue(color), outline=paper, width=2 * k)
    image = image.resize(size, Image.Resampling.LANCZOS)
    image.info["scale"] = scale_words(per_pixel, 130)
    image.info["view"] = ((south + north) / 2, base + (west + east) / 2), per_pixel
    return image


def show_chart(c, screen, box, lines, spots, legend):
    x0, y0, x1, y1 = box
    live.card(c, box)
    size = (x1 - x0 - 8, y1 - y0 - 8)
    key = screen.tab, size, c.hue(SURFACE), c.hue(GOLD)
    if key not in screen.pictures:
        screen.pictures[key] = chart(c, size, lines, spots)
    picture = screen.pictures[key]
    if picture is None:
        return False
    c.paste(picture, (x0 + 4, y0 + 4))
    long, words = picture.info["scale"]
    c.line((x1 - 22 - long, y1 - 20, x1 - 22, y1 - 20), fill=TEXT, width=2)
    c.put((x1 - 22 - long / 2, y1 - 33), words, SMALL, TEXT, "mm")
    c.put((x1 - 24, y0 + 26), "N", LABEL, TEXT, "mm")
    c.line((x1 - 29, y0 + 46, x1 - 24, y0 + 38, x1 - 19, y0 + 46), fill=TEXT, width=2)
    x = x0 + 18
    for color, text in legend:
        live.dot(c, x + 5, y1 - 22, color, 10)
        x = x + 16 + round(c.text_width(text, SMALL)) + 16
        c.put((x - 16 - round(c.text_width(text, SMALL)), y1 - 22), text, SMALL, MUTED, "lm")
    return True


def journey(ui, c, app, screen, box):
    x0, y0, x1, y1 = box
    r, more = screen.report, screen.report["more"]
    facts = [("STARTED", clock_of(r["started"])), ("TIME", clock(r["duration"])), ("MOVING", clock(r["moving_s"])),
             ("DISTANCE", human_distance(r["distance_m"]) if r["distance_m"] >= 1 else "–"),
             ("AVERAGE SPEED", "%d km/h" % round(r["avg_kmh"]) if r["avg_kmh"] else "–"),
             ("TOP SPEED", "%d km/h" % round(r["top_kmh"]) if r["top_kmh"] else "–"),
             ("FOUND PER KM", count(round(r["per_km"])) if r["per_km"] is not None else "–"),
             ("FOUND A MINUTE", "%.1f" % r["per_minute"] if r["per_minute"] is not None else "–"),
             ("BUSIEST MINUTE", "%s at %s" % (count(r["busiest"][1]), clock_of(r["busiest"][0])) if r["busiest"] else "–"),
             ("ROWS", count(r["rows"])), ("DAMAGED ROWS", count(r["skipped"])),
             ("FILES", str(len(drives.parts(screen.entry))))]
    pitch = 68
    first = y1 - 3 * pitch + 8
    raised = [item for item in more["alerts"] if item["alert"] and item["place"]]
    spots = [(*item["place"], recon_screens.CATEGORY_COLOR.get(item["category"], AMBER), 6) for item in raised]
    area = (x0, y0, x1, first - GAP)
    legend = [(GREEN, "Start"), (TEXT, "End"), (GOLD, "Most found")] + ([(RED, "Alerts")] if raised else [])
    if show_chart(c, screen, area, more["route"], spots, legend):
        c.put((x0 + 18, y0 + 24), "Tap the map to see what was heard there", SMALL, MUTED, "lm")
        ui.spot(area, lambda x, y: what_was_here(app, screen, area, x, y))
    else:
        nothing(c, area, "No route", "The rows of this log hold no place.", icon="pin")
    wide = (x1 - x0 - 3 * GAP) // 4
    for i, (label, value) in enumerate(facts):
        a, b = x0 + (i % 4) * (wide + GAP), first + (i // 4) * pitch
        live.card(c, (a, b, a + wide, b + pitch - 8), radius=12)
        c.text((a + 12, b + 17), label, font("monob", 13), MUTED, width=wide - 18, anchor="lm")
        face = font("bold", 20) if c.text_width(value, font("bold", 20)) <= wide - 20 else font("bold", 16)
        c.text((a + 12, b + 41), value, face, TEXT, width=wide - 18, anchor="lm")


def what_was_here(app, screen, area, x, y):
    """Every device of this drive near a tapped spot of its map."""
    picture = next((picture for key, picture in screen.pictures.items() if key[0] == screen.tab and picture is not None), None)
    if picture is None:
        return
    center, per_pixel = picture.info["view"]
    # The chart keeps 8 pixels below the route free for its legend.
    right, down = x - (area[0] + area[2]) / 2, y - (area[1] + area[3]) / 2 + 8
    places = [point for line in screen.report["more"]["route"] for point in line]
    if not places:                  # only alerts are on this map
        return app.toast("The rows of this log hold no place", AMBER)
    place = at_pixel(center, per_pixel, right, down)
    near = min(places, key=lambda point: reading.distance_m(point[:2], place))
    if reading.distance_m(near[:2], place) > max(100, 40 * per_pixel):
        return app.toast("Tap closer to the route", AMBER)
    app.open_history("Time and place", place=tuple(near[:2]), log=(screen.report["started"], screen.report["ended"]))


def alerts(ui, c, app, screen, box):
    x0, y0, x1, y1 = box
    items = screen.report["more"]["alerts"]
    raised = sum(item["alert"] for item in items)
    if not items:
        return nothing(c, box, "Nothing was flagged", "No camera, tracker or other watched device was noticed on this "
                       "drive, or its alert log was deleted.", GREEN, "eye")
    words = many(raised, "alert") + ("  ·  %s noted without an alert" % count(len(items) - raised) if len(items) > raised else "")
    c.put((x0 + 6, y0 + 14), words, LABEL, RED if raised else TEXT, "lm")
    first, pitch = y0 + 34, 76
    visible = rows_that_fit(screen, len(items), y1 - first + 8, pitch)
    for i, item in enumerate(items[screen.top:screen.top + visible]):
        y, color = first + i * pitch, recon_screens.CATEGORY_COLOR.get(item["category"], MUTED)
        right = x1 - RAIL
        live.card(c, (x0, y, right, y + pitch - 8), color if item["alert"] else None, radius=12)
        live.tag(c, (x0 + 12, y + 12, x0 + 116, y + 38), c.fit(recon_screens.category_short(item["category"]), 96, CAPTION),
                 color, CAPTION)
        c.text((x0 + 130, y + 25), item["name"] or item["label"], font("bold", 18), TEXT, width=right - x0 - 290, anchor="lm")
        detail = "  ·  ".join(word for word in (item["address"].upper(), item["evidence"] or item["label"]) if word)
        c.text((x0 + 14, y + 52), detail, SMALL, MUTED, width=right - x0 - 28, anchor="lm")
        c.put((right - 14, y + 25), clock_of(item["time"]), SMALL, MUTED, "rm")
        if item["rssi"] is not None:
            c.put((right - 66, y + 25), "%d dBm" % item["rssi"], VALUE, rssi_color(item["rssi"]), "rm")
        if item["address"]:
            ui.callback((x0, y, right, y + pitch - 8), lambda item=item: app.open_device(item["address"], "all", item["time"]))
    ui.scrollbar(c, screen, len(items), visible, first, first + visible * pitch - 8)


def networks(ui, c, app, screen, box):
    x0, y0, x1, y1 = box
    more = screen.report["more"]
    totals = {"Wi-Fi": len(more["wifi"]), "Bluetooth": len(more["bluetooth"]), "Names": len(more["names"])}
    chips(ui, c, x0, y0, [(view, "%s  %s" % (view, count(totals[view]))) for view in VIEWS], screen.view, screen.look)
    if screen.view != "Names":
        wide = round(c.text_width(screen.sort, LABEL)) + 60
        button(ui, c, (x1 - wide, y0, x1, y0 + 42), "↕  " + screen.sort, screen.next_sort)
    rows, first = screen.devices(), y0 + 54
    if not rows:
        return nothing(c, (x0, first, x1, y1), "None in this log", "Nothing of this kind was heard on the drive.")
    live.card(c, (x0, first, x1, y1))
    pitch = 38
    visible = rows_that_fit(screen, len(rows), y1 - first - 12, pitch)
    most = more["names"][0][1] if more["names"] else 1
    for i, row in enumerate(rows[screen.top:screen.top + visible]):
        y = first + 6 + i * pitch
        if i:
            c.line((x0 + 14, y, x1 - RAIL - 8, y), fill=LINE)
        if screen.view == "Names":
            c.text((x0 + 18, y + pitch / 2), row[0], BODY, TEXT, width=(x1 - x0) * .5, anchor="lm")
            meter(c, round(x0 + (x1 - x0) * .56), y + pitch // 2 - 5, x1 - RAIL - 84, row[1] / most, GOLD)
            c.put((x1 - RAIL - 14, y + pitch / 2), count(row[1]), VALUE, TEXT, "rm")
        else:
            network_row(c, x0 + 6, x1 - RAIL, y, row, pitch)
            to_history(ui, app, (x0 + 6, y, x1 - RAIL, y + pitch - 1), row)
    ui.scrollbar(c, screen, len(rows), visible, first + 6, first + 6 + visible * pitch)


# --- a log of aircraft or mesh nodes ----------------------------------------------------------------------------

def best(items, field, pick=max):
    return pick((item for item in items if item.get(field) is not None), key=lambda item: item[field], default=None)


def called(item):
    return item["name"] or item["id"]


def kind_overview(ui, c, app, screen, box):
    x0, y0, x1, y1 = box
    items, sky = screen.report["items"], screen.report["kind"] == "aircraft"
    placed = sum(item["place"] is not None for item in items)
    if sky:
        tiles = [("AIRCRAFT", count(len(items)), CYAN), ("WITH A POSITION", count(placed), GREEN),
                 ("WITH A CALLSIGN", count(sum(bool(item["name"]) for item in items)), TEXT)]
        facts = []
        for label, item, words in (
                ("Closest", best(items, "near", min), lambda item: "%.1f km" % item["near"]),
                ("Furthest heard", best(items, "far"), lambda item: "%.1f km" % item["far"]),
                ("Highest", best(items, "altitude"), lambda item: "%s ft" % count(round(item["altitude"]))),
                ("Fastest", best(items, "speed"), lambda item: "%d kt" % item["speed"]),
                ("Strongest signal", best(items, "rssi"), lambda item: "%.1f dB" % item["rssi"]),
                ("Last heard", best(items, "last"), lambda item: clock_of(item["last"]))):
            if item is not None:
                facts.append((label, called(item), words(item)))
        emergencies = [item for item in items if item["squawk"] in ("7500", "7600", "7700")]
        facts += [("Emergency code", called(item), item["squawk"]) for item in emergencies[:2]]
        note = "Aircraft go to WDGWars and Wardrift. Distances are from where you were."
    else:
        kinds = {name: sum(item["network"] == name for item in items) for name in ("meshtastic", "meshcore")}
        tiles = [("MESH NODES", count(len(items)), GREEN), ("MESHTASTIC", count(kinds["meshtastic"]), TEXT),
                 ("MESHCORE", count(kinds["meshcore"]), TEXT)]
        own = sum(item["own"] for item in items)
        facts = [("Nodes that sent their position", "", count(own)),
                 ("Nodes with a name", "", count(sum(bool(item["name"]) for item in items)))]
        for label, item, words in (
                ("Strongest signal", best(items, "rssi"), lambda item: "%d dBm" % item["rssi"]),
                ("Weakest signal", best(items, "rssi", min), lambda item: "%d dBm" % item["rssi"]),
                ("Most hops", best(items, "hops"), lambda item: str(item["hops"])),
                ("Heard most", best(items, "heard"), lambda item: many(item["heard"], "packet")),
                ("Last heard", best(items, "last"), lambda item: clock_of(item["last"]))):
            if item is not None:
                facts.append((label, called(item), words(item)))
        note = "WDGWars takes only nodes that sent their position. Wardrift takes every node."
    wide = (x1 - x0 - 2 * GAP) // 3
    for i, (label, value, tint) in enumerate(tiles):
        a = x0 + i * (wide + GAP)
        tile(c, (a, y0, a + wide, y0 + 100), label, value, tint)
    first = y0 + 110
    live.card(c, (x0, first, x1, first + 48 * len(facts) + 8))
    for i, (label, name, value) in enumerate(facts):
        y = first + 28 + i * 48
        if i:
            c.line((x0 + 18, y - 24, x1 - 18, y - 24), fill=LINE)
        c.put((x0 + 20, y), label, BODY, MUTED, "lm")
        c.text((x0 + 250, y), name, LABEL, TEXT, width=x1 - x0 - 400, anchor="lm")
        c.put((x1 - 20, y), value, VALUE, GOLD, "rm")
    c.text((x0 + 6, first + 48 * len(facts) + 30), note, SMALL, MUTED, width=x1 - x0 - 12, anchor="lm")


def kind_map(ui, c, app, screen, box):
    sky = screen.report["kind"] == "aircraft"
    spots = [(*item["place"], CYAN if sky else GREEN if item["own"] else AMBER, 7)
             for item in screen.report["items"] if item["place"]]
    legend = [(CYAN, "Each aircraft at its closest")] if sky else [(GREEN, "Where the node says it is"), (AMBER, "Where you heard it")]
    if not show_chart(c, screen, box, [], spots, legend):
        nothing(c, box, "No positions", "None of these %s sent where it was." % ("aircraft" if sky else "nodes"), icon="pin")


def kind_list(ui, c, app, screen, box):
    x0, y0, x1, y1 = box
    items, sky = screen.report["items"], screen.report["kind"] == "aircraft"
    if not items:
        return nothing(c, box, "Nothing in this log", "The file holds no entries.")
    live.card(c, box)
    pitch = 54
    visible = rows_that_fit(screen, len(items), y1 - y0 - 12, pitch)
    for i, item in enumerate(items[screen.top:screen.top + visible]):
        y, right = y0 + 6 + i * pitch, x1 - RAIL - 12
        if i:
            c.line((x0 + 14, y, right, y), fill=LINE)
        live.icon(c, "plane" if sky else "mesh", x0 + 18, y + 15, 24, CYAN if sky else GREEN)
        c.text((x0 + 58, y + 18), called(item), LABEL, TEXT, width=x1 - x0 - 260, anchor="lm")
        if sky:
            words = [item["id"] if item["name"] else "", "On the ground" if item["ground"] else
                     "%s ft" % count(round(item["altitude"])) if item["altitude"] is not None else "",
                     "%d kt" % item["speed"] if item["speed"] is not None else "",
                     "squawk " + item["squawk"] if item["squawk"] else ""]
            value = "%.1f km" % item["near"] if item["near"] is not None else "No position"
        else:
            words = [{"meshtastic": "Meshtastic", "meshcore": "MeshCore"}.get(item["network"], item["network"]),
                     item["id"] if item["name"] else "", item["role"].replace("_", " ").capitalize(),
                     many(item["hops"], "hop") if item["hops"] is not None else "", many(item["heard"], "packet")]
            value = "%d dBm" % item["rssi"] if item["rssi"] is not None else ""
        c.text((x0 + 58, y + 39), "  ·  ".join(word for word in words if word), SMALL, MUTED, width=x1 - x0 - 200, anchor="lm")
        c.put((right, y + 18), value, VALUE, GOLD, "rm")
        c.put((right, y + 39), clock_of(item["last"]), SMALL, MUTED, "rm")
    ui.scrollbar(c, screen, len(items), visible, y0 + 6, y0 + 6 + visible * pitch)


# --- the file ---------------------------------------------------------------------------------------------------

def log_page(ui, c, app, screen, box):
    """The file, where it was sent, and what can be done with it."""
    x0, y0, x1, y1 = box
    wanted = [("U", "Upload", GOLD), ("T", "Upload to…", GOLD), ("P", "Performance", GOLD), ("D", "Delete", RED)]
    hints = {hint[0] for hint in screen.hints(app)}
    buttons = [item for item in wanted if item[0] in hints]
    wide = (x1 - x0 - GAP * (len(buttons) - 1)) / len(buttons)
    for i, (name, words, color) in enumerate(buttons):
        a = round(x0 + i * (wide + GAP))
        button(ui, c, (a, y1 - 54, round(a + wide), y1), words, lambda name=name: press(app, screen, name), color=color)
    y1 -= 54 + GAP
    lines = []
    for label, value, *rest in screen.rows(app):
        color = rest[0] if rest else TEXT
        room = x1 - x0 - 50 - RAIL - (150 if label else 0)
        for i, text in enumerate(c.wrap(str(value), room, BODY) or [""]):
            lines.append((label if i == 0 else None, text, color, bool(label)))
    live.card(c, (x0, y0, x1, y1))
    pitch = 32
    visible = rows_that_fit(screen, len(lines), y1 - y0 - 16, pitch)
    for i, (label, text, color, indent) in enumerate(lines[screen.top:screen.top + visible]):
        y = y0 + 26 + i * pitch
        if label:
            c.text((x0 + 20, y), label, BODY, MUTED, width=140, anchor="lm")
        c.put((x0 + (170 if indent else 20), y), text, BODY, color, "lm")
    ui.scrollbar(c, screen, len(lines), visible, y0 + 8, y1 - 8)
