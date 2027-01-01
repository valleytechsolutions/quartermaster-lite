"""The moving parts both interfaces share: the live channel spectrum, trends, and the surfaces they sit on.

The app composes a page a few times a second. In between, the display thread asks each live part for its next frame
and paints that small area alone, so the picture moves smoothly while the collector gets the processor.
"""

from collections import deque
from functools import lru_cache
import math
import threading
import time

from PIL import Image, ImageChops, ImageDraw

from quartermaster.ui import gfx, icons
from quartermaster.ui.gfx import (AMBER, BAND_COLOR, BG, FAINT, GOLD, LINE, MUTED, SURFACE, SURFACE_2, TEXT,
                                  Canvas, font, mix)

BANDS = ("2.4", "5", "6")
BT = (104, 148, 255)             # Bluetooth keeps a blue of its own: cyan is 5 GHz
gfx.LIGHT.setdefault(BT, (38, 84, 196))      # dark enough to read on a light ground
FRAME = 1 / 20                   # seconds between frames of a live part
SHARE = {"2.4": .22, "5": .34, "6": .44}
GAP = 22                         # between two bands
FOOT = 20                        # the radio markers under the bars
TICKS = {"2.4": (1, 6, 11), "5": (36, 64, 100, 128, 149, 165), "6": (5, 37, 69, 101, 133, 165, 197, 229)}


def channel(freq):
    if freq == 2484:
        return 14
    return (freq - 2407) // 5 if freq < 3000 else (freq - 5000) // 5 if freq < 5925 else (freq - 5950) // 5


def frequency(number, band):
    if band == "2.4":
        return 2484 if number == 14 else 2407 + 5 * number
    return (5000 if band == "5" else 5950) + 5 * number


def band_color(band):
    return BAND_COLOR.get(band, GOLD)


# --- surfaces ---------------------------------------------------------------------------------------------------

@lru_cache(maxsize=4)
def _backdrop(size, ground, glow, accent):
    """A dark field with a little light from above and a fine measuring grid."""
    w, h = size
    column = Image.new("RGB", (1, h))
    column.putdata([mix(glow, ground, .55 * max(0, 1 - y / (h * .62)) ** 2) for y in range(h)])
    out = column.resize(size)
    d = ImageDraw.Draw(out)
    for y in range(0, h, 32):
        for x in range(0, w, 32):
            d.point((x, y), mix(accent, ground, .16))
    return out


def backdrop(c):
    c.image.paste(_backdrop(c.image.size, c.hue(BG), c.hue(SURFACE_2), c.hue(MUTED)), (0, 0))


@lru_cache(maxsize=256)
def _card(w, h, top, bottom, edge, radius, weight):
    k = 3
    shade = Image.new("RGB", (1, h))
    shade.putdata([mix(top, bottom, 1 - y / max(1, h - 1)) for y in range(h)])
    face = shade.resize((w, h))
    outer = Image.new("L", (w * k, h * k))
    ImageDraw.Draw(outer).rounded_rectangle((0, 0, w * k - 1, h * k - 1), radius * k, fill=255)
    inner = Image.new("L", (w * k, h * k))
    t = weight * k
    ImageDraw.Draw(inner).rounded_rectangle((t, t, w * k - 1 - t, h * k - 1 - t), max(1, radius * k - t), fill=255)
    outer, inner = (m.resize((w, h), Image.Resampling.LANCZOS) for m in (outer, inner))
    rim = Image.new("RGB", (w, h), edge)
    # The upper edge catches the light.
    light = Image.new("L", (1, h))
    light.putdata([max(0, int(70 * (1 - y / 26))) for y in range(h)])
    rim = Image.composite(Image.new("RGB", (w, h), mix((255, 255, 255), edge, .5)), rim, light.resize((w, h)))
    out = Image.composite(face, rim, inner).convert("RGBA")
    out.putalpha(outer)
    return out


def card(c, box, accent=None, strong=False, radius=14, weight=None):
    """A raised surface. With an accent its edge and its light take that color."""
    x0, y0, x1, y1 = (int(v) for v in box)
    surface, raised = c.hue(SURFACE), c.hue(SURFACE_2)
    tint = c.hue(accent) if accent else None
    top = mix(tint, raised, .16 if strong else .05) if tint else mix(raised, surface, .62)
    bottom = mix(tint, surface, .07 if strong else .01) if tint else surface
    edge = mix(tint, c.hue(LINE), .95 if strong else .38) if tint else mix(c.hue(LINE), surface, .9)
    c.paste(_card(x1 - x0 + 1, y1 - y0 + 1, top, bottom, edge, radius, weight or (2 if strong else 1)), (x0, y0))


@lru_cache(maxsize=64)
def _dot(size, color, halo):
    k = 4
    m = Image.new("L", (size * k, size * k))
    d = ImageDraw.Draw(m)
    r = size * k / 2
    if halo:
        d.ellipse((0, 0, size * k - 1, size * k - 1), fill=60)
        r *= .5
    d.ellipse((size * k / 2 - r, size * k / 2 - r, size * k / 2 + r - 1, size * k / 2 + r - 1), fill=255)
    out = Image.new("RGBA", (size, size), color + (0,))
    out.putalpha(m.resize((size, size), Image.Resampling.LANCZOS))
    return out


def dot(c, x, y, color, size=9, halo=False):
    """A round light centered on a point, with a halo while something is going on."""
    size = size * 2 if halo else size
    c.paste(_dot(size, c.hue(color), halo), (round(x - size / 2), round(y - size / 2)))


@lru_cache(maxsize=128)
def _icon(name, size, color):
    if name == "home":
        k = 4
        m = Image.new("L", (size * k, size * k))
        d, s = ImageDraw.Draw(m), size * k
        d.line([(s*.10, s*.50), (s*.50, s*.13), (s*.90, s*.50)], fill=255, width=int(s*.10), joint="curve")
        d.line([(s*.22, s*.46), (s*.22, s*.86), (s*.78, s*.86), (s*.78, s*.46)], fill=255, width=int(s*.09), joint="curve")
        d.rectangle((s*.42, s*.60, s*.58, s*.86), fill=255)
        out = Image.new("RGBA", (size, size), color + (0,))
        out.putalpha(m.resize((size, size), Image.Resampling.LANCZOS))
        return out
    if name == "bluetooth":
        k = 4
        m = Image.new("L", (size * k, size * k))
        d, s = ImageDraw.Draw(m), size * k
        d.line([(s*.28, s*.30), (s*.70, s*.68), (s*.50, s*.88), (s*.50, s*.12), (s*.70, s*.32), (s*.28, s*.70)],
               fill=255, width=int(s*.085), joint="curve")
        out = Image.new("RGBA", (size, size), color + (0,))
        out.putalpha(m.resize((size, size), Image.Resampling.LANCZOS))
        return out
    return icons.render(name, size, color)


def icon(c, name, x, y, size, color):
    if name == "node":
        name = "mesh"
    c.paste(_icon(name, size, c.hue(color)), (x, y))


def tag(c, box, words, color, face, filled=False):
    """A small colored label: a band, a kind of device, a state."""
    x0, y0, x1, y1 = (int(v) for v in box)
    ink, surface = c.hue(color), c.hue(SURFACE)
    paper = ink if filled else mix(ink, surface, .17)
    c.paste(_card(x1 - x0 + 1, y1 - y0 + 1, paper, paper, mix(ink, surface, 1 if filled else .5), 7, 1), (x0, y0))
    c.put(((x0 + x1 + 1) / 2, (y0 + y1 + 1) / 2), words, face, BG if filled else color, "mm")


def bars(c, x, y, rssi, color, step=8, tall=22):
    for i, threshold in enumerate((-100, -84, -70, -56)):
        h = round(tall * (i + 1) / 4)
        c.rect((x + i * step, y - h, x + i * step + step - 4, y), fill=color if rssi is not None and rssi >= threshold
               else LINE, radius=1)


def spark(c, box, values, color):
    """A filled trend line. Only shape: the number stands beside it."""
    x0, y0, x1, y1 = (int(v) for v in box)
    w, h, k = x1 - x0, y1 - y0, 2
    if len(values) < 2 or w < 8:
        return
    most = max(max(values), 1)
    step = w * k / (len(values) - 1)
    points = [(i * step, (h - 3 - (h - 6) * v / most) * k) for i, v in enumerate(values)]
    shape = Image.new("L", (w * k, h * k))
    ImageDraw.Draw(shape).polygon(points + [(w * k, h * k), (0, h * k)], fill=255)
    fade = Image.new("L", (1, h * k))
    fade.putdata([int(95 * (1 - y / (h * k)) ** 1.2) for y in range(h * k)])
    shape = ImageChops.multiply(shape, fade.resize(shape.size))
    ImageDraw.Draw(shape).line(points, fill=255, width=3, joint="curve")
    c.image.paste(Image.new("RGB", (w, h), c.hue(color)), (x0, y0), shape.resize((w, h), Image.Resampling.BILINEAR))


# --- numbers over time ------------------------------------------------------------------------------------------

class Trend:
    """How fast a counter climbs: new ones a minute, and the shape of the last two minutes."""
    EVERY, KEEP = 2.0, 60

    def __init__(self):
        self.reset()

    def reset(self):
        self.key, self.at, self.last, self.steps = None, None, 0, deque(maxlen=self.KEEP)

    def add(self, key, value, now=None):
        now = time.monotonic() if now is None else now
        if key != self.key or value < self.last:
            self.reset()
            self.key, self.at, self.last = key, now, value
            return
        while now - self.at >= self.EVERY:
            self.steps.append(value - self.last if now - self.at < 2 * self.EVERY else 0)
            self.at += self.EVERY
            if len(self.steps) == self.KEEP and now - self.at > self.EVERY * self.KEEP:
                self.at = now
            if now - self.at < self.EVERY:
                self.last = value

    def per_minute(self):
        recent = list(self.steps)[-15:]
        return round(sum(recent) * 60 / (len(recent) * self.EVERY)) if len(recent) >= 2 else None

    def smooth(self):
        s = list(self.steps)
        return [sum(s[max(0, i - 2):i + 1]) / len(s[max(0, i - 2):i + 1]) for i in range(len(s))]


# --- the spectrum -----------------------------------------------------------------------------------------------

def from_devices(devices, now, seconds=45):
    """A channel picture made from the devices heard lately, for the scanner that does not report its channels."""
    rows, bands = {}, {}
    for device in devices:
        if not device.channel or device.band not in BANDS:
            continue
        freq = frequency(device.channel, device.band)
        row = rows.setdefault(freq, {"freq": freq, "band": device.band, "age": 999.0, "heard": 0, "radio": None})
        age = max(0.0, now - device.last_seen)
        row["age"] = min(row["age"], age)
        row["heard"] += age < seconds
    return {"channels": [rows[f] for f in sorted(rows)], "bands": bands, "radios": {}, "estimated": True}


PLAN = {"2.4": [frequency(n, "2.4") for n in range(1, 12)],
        "5": [5180 + 20 * n for n in range(8)] + [5500 + 20 * n for n in range(12)] + [5745 + 20 * n for n in range(5)],
        "6": [5955 + 20 * n for n in range(59)]}


class Spectrum:
    """Every channel of every band as one row of bars: green, cyan and violet from left to right.

    A bar is as high as the channel was busy on its last visit and glows from the moment a radio has been there. The
    light behind the bars is where each radio listens right now.
    """

    def __init__(self):
        self.lock = threading.Lock()
        self.size, self.base, self.inks = (0, 0), None, {}
        self.lanes, self.where = {}, {}
        self.level, self.goal, self.peak = {}, {}, {}
        self.age, self.beams, self.labels = {}, {}, {}
        self.at = self.drawn = None
        self.columns = {}

    def reset(self):
        with self.lock:
            self.level, self.goal, self.peak, self.age, self.beams = {}, {}, {}, {}, {}

    def layout(self, width, channels):
        """band: (left, right, [frequencies]) across the whole width."""
        x, out, room = 0, {}, width - GAP * (len(BANDS) - 1)
        for band in BANDS:
            span = round(room * SHARE[band])
            out[band] = (x, min(width, x + span), channels.get(band) or PLAN[band])
            x += span + GAP
        return out

    def place(self, c, box, survey, now=None):
        """Draw the spectrum here and hand it to the display to keep moving."""
        now = time.monotonic() if now is None else now
        x0, y0, x1, y1 = (int(v) for v in box)
        size = (x1 - x0, y1 - y0)
        known = {}
        for row in (survey or {}).get("channels", ()):
            known.setdefault(row["band"], []).append(row["freq"])
        if (survey or {}).get("estimated"):
            known = {band: sorted(set(PLAN[band]) | set(known.get(band, ()))) for band in BANDS}
        with self.lock:
            self.lanes = self.layout(size[0], known)
            self.where = {}
            d = c.draw
            floor = y1 - FOOT
            for band, (left, right, freqs) in self.lanes.items():
                pitch = (right - left) / len(freqs)
                thick = max(2, int(pitch - (2 if pitch >= 5 else 1)))
                there = band in known
                ink = band_color(band) if there else FAINT
                for i, freq in enumerate(freqs):
                    x = left + round(i * pitch + (pitch - thick) / 2)
                    self.where[freq] = (x, thick, band)
                    d.rectangle((x0 + x, floor, x0 + x + thick - 1, floor + 1),
                                fill=mix(c.hue(ink), c.hue(SURFACE), .38))
            self.size = size
            self.base = c.image.crop((x0, y0, x1, y1))
            self.inks = {band: c.hue(band_color(band)) for band in BANDS}
            self.paper, self.white = c.hue(SURFACE), c.hue(TEXT)
            rows = (survey or {}).get("channels", ())
            most = max([6.0] + [float(r.get("heard") or 0) for r in rows])
            self.goal = {r["freq"]: math.sqrt((r.get("heard") or 0) / most) for r in rows}
            self.age = {r["freq"]: r.get("age") for r in rows}
            self.at = now
            live = {}
            for number, (name, radio) in enumerate(sorted((survey or {}).get("radios", {}).items())):
                freqs = [f for f in radio.get("freqs", ()) if f in self.where]
                old = self.beams.get(name)
                if freqs:
                    lows = [self.where[f] for f in freqs]
                    left, right = min(x for x, _, _ in lows), max(x + w for x, w, _ in lows)
                    goal = ((left + right) / 2, max(14, right - left), lows[0][2])
                    live[name] = [*(old[:2] if old else goal[:2]), goal, now, old[4] if old else 0.0]
                elif old and now - old[3] < 3:
                    live[name] = old
                if name not in self.labels:
                    face = font("monob", 12)
                    words = Canvas((round(c.text_width(name, face)) + 2, 14), plain=True)
                    words.image.paste((0, 0, 0), (0, 0, *words.image.size))
                    words.draw.text((1, 7), name, font=face, fill=(255, 255, 255), anchor="lm")
                    self.labels[name] = words.image.convert("L")
            self.beams = live
            image = self._frame(now)
        c.image.paste(image, (x0, y0))
        c.image.info["live"] = (*c.image.info.get("live", ()), (self, x0, y0))

    def frame(self, now):
        """The next picture of the moving area, for the display thread."""
        with self.lock:
            return None if self.base is None else self._frame(now)

    def _column(self, band, thick, light):
        """One full-height bar: dim at its foot, brighter the higher it reaches."""
        key = (band, thick, light, self.inks[band], self.size[1])
        found = self.columns.get(key)
        if found is None:
            if len(self.columns) > 600:
                self.columns.clear()
            h = self.size[1] - FOOT
            ink = mix(self.inks[band], self.paper, .50 + .50 * light / 8)
            strip = Image.new("RGB", (1, h))
            strip.putdata([mix(ink, self.paper, .34 + .66 * (1 - y / h)) for y in range(h)])
            found = self.columns[key] = strip.resize((thick, h))
        return found

    def _frame(self, now):
        w, h = self.size
        floor = h - FOOT
        step = 0.0 if self.drawn is None else min(.25, max(0.0, now - self.drawn))
        self.drawn = now
        out = self.base.copy()
        d = ImageDraw.Draw(out)
        ease, glide = 1 - math.exp(-step * 7), 1 - math.exp(-step * 9)
        for name, beam in self.beams.items():
            goal, seen = beam[2], beam[3]
            beam[0] += (goal[0] - beam[0]) * glide
            beam[1] += (goal[1] - beam[1]) * glide
            beam[4] += ((1.0 if now - seen < .6 else 0.0) - beam[4]) * ease
            if step == 0 and beam[4] == 0:
                beam[4] = 1.0
            if beam[4] < .03:
                continue
            x, wide, ink = beam[0], beam[1] + 22, self.inks[goal[2]]
            left, right = round(x - wide / 2), round(x + wide / 2)
            mask = _beam().resize((max(2, right - left), floor), Image.Resampling.BILINEAR)
            if beam[4] < .97:
                mask = mask.point([int(v * beam[4]) for v in range(256)])
            out.paste(mix(ink, self.white, .7), (left, 0), mask)
            d.rectangle((round(x - beam[1] / 2), floor + 4, round(x + beam[1] / 2), floor + 5),
                        fill=mix(ink, self.paper, beam[4]))
            label = self.labels[name]
            lx = max(0, min(w - label.width, round(x - label.width / 2)))
            out.paste(mix(ink, self.paper, .25 + .75 * beam[4]), (lx, floor + 7), label)
        waited = now - self.at if self.at is not None else 0
        for freq, (x, thick, band) in self.where.items():
            goal = self.goal.get(freq, 0.0)
            level = self.level.get(freq, goal if step == 0 else 0.0)
            level += (goal - level) * ease
            self.level[freq] = level
            peak = max(level, self.peak.get(freq, 0.0) - step * .22)
            self.peak[freq] = peak
            age = self.age.get(freq)
            if age is None:
                continue
            glow = math.exp(-(age + waited) / 3.5)
            tall = round(level * (floor - 6)) + 3
            column = self._column(band, thick, round(glow * 8))
            out.paste(column.crop((0, floor - tall, thick, floor)), (x, floor - tall))
            if glow > .3:
                d.rectangle((x, floor - tall, x + thick - 1, floor - tall + 1), fill=mix(self.white, self.inks[band], glow * .7))
            top = round(peak * (floor - 6)) + 3
            if top > tall + 3:
                d.rectangle((x, floor - top, x + thick - 1, floor - top), fill=mix(self.inks[band], self.paper, .55))
        return out


@lru_cache(maxsize=1)
def _beam():
    """Light from below that fades to the sides and upward."""
    w, h = 64, 64
    m = Image.new("L", (w, h))
    m.putdata([int(118 * math.exp(-((x - 31.5) / 20) ** 2 * 1.6) * (.25 + .75 * y / h)) for y in range(h) for x in range(w)])
    return m


def seconds_words(value):
    if value is None:
        return ""
    return "%.1f s" % value if value < 9.95 else "%d s" % round(value)


def spectrum_card(ui, c, box, app, survey, counts, faces, top=62):
    """The whole panel: what each band has found, how often each channel is heard, the bars, and the channel numbers.

    faces: (band name, count, small). Returns nothing; the bars go on moving by themselves.
    """
    x0, y0, x1, y1 = box
    card(c, box)
    left, right = x0 + 18, x1 - 18
    name_face, count_face, small = faces
    bands = (survey or {}).get("bands", {})
    lanes = ui.spectrum.layout(right - left, {})
    estimated = not survey or survey.get("estimated")
    blocked = (survey or {}).get("blocked", {})
    for band in BANDS:
        a, b, _ = lanes[band]
        info, color = bands.get(band), band_color(band)
        missing = not estimated and not info
        c.put((left + a, y0 + 24), band + " GHz", name_face, MUTED if missing else color, "lm")
        c.put((left + b, y0 + 24), "{:,}".format(counts.get(band, 0)), count_face, MUTED if missing else TEXT, "rm")
        if missing:
            words = "Off until a country is set" if blocked.get(band) and not survey.get("country", "").strip("0") else \
                "Off in Linux" if blocked.get(band) else "No radio for it"
            ink = AMBER if blocked.get(band) else MUTED
        elif estimated:
            words, ink = "", MUTED
        else:
            age = seconds_words(info.get("median_age"))
            words, ink = "%d channels" % info["channels"] + ("  ·  " + age if age else ""), MUTED
            if c.text_width(words, small) > b - a:
                words = "%d ch" % info["channels"] + ("  ·  " + age if age else "")
        c.text((left + a, y0 + 47), words, small, ink, width=b - a, anchor="lm")
    ui.spectrum.place(c, (left, y0 + top, right, y1 - 20), survey)
    tick = font("mono", 11)
    for band in BANDS:
        last = -99
        for number in TICKS[band]:
            spot = ui.spectrum.where.get(frequency(number, band))
            if spot and spot[0] - last > 26:
                c.put((left + spot[0] + spot[1] / 2, y1 - 11), str(number), tick, MUTED, "mm")
                last = spot[0]


def span_words(freqs):
    """Where a radio is now: "ch 36-48"."""
    numbers = sorted(channel(f) for f in freqs)
    return "ch %d" % numbers[0] if len(numbers) == 1 else "ch %d–%d" % (numbers[0], numbers[-1])


def radio_chips(app, state, survey):
    """(name, what it does now, color, busy) for every radio of a drive, Bluetooth last."""
    from qmradio.conductor import band as band_of
    out = []
    radios = (survey or {}).get("radios", {})
    for adapter in state.get("adapters", ()):
        name = adapter["interface"]
        if adapter.get("error"):
            out.append((name, "Needs attention", AMBER, False))
            continue
        radio = radios.get(name)
        if radio is None:
            out.append((name, "Node" if adapter.get("method") == "node" else "Scanning", GOLD, True))
        elif radio["freqs"] or radio.get("last"):
            # A radio that rests between slices, for the connection it carries, keeps the words of its last one.
            freqs = radio["freqs"] or radio["last"]
            band = band_of(freqs[0])
            out.append((name, band + " GHz  " + span_words(freqs), band_color(band), True))
        else:
            out.append((name, "Starting", MUTED, False))
    blue = (survey or {}).get("bluetooth")
    if state.get("ble_error"):
        out.append(("Bluetooth", "Off", AMBER, False))
    elif blue is not None:
        rate = blue.get("rate")
        out.append(("Bluetooth", "%d signals/s" % round(rate) if rate else "Listening", BT, True))
    elif app.cfg.get("ble", True):
        out.append(("Bluetooth", "Listening", BT, True))
    return out


def sample_survey(seed=3, blocked=False):
    """A made-up moment of a drive for pictures of the interface. No radio is involved."""
    import random
    r = random.Random(seed)
    rows, radios = [], {"wlan1": [5180, 5200, 5220, 5240], "wlan2": [6135, 6215, 6295], "wlan0": [2412, 2437]}
    owner = {f: name for name, freqs in radios.items() for f in freqs}
    for band, freqs in PLAN.items():
        if band == "6" and blocked:
            continue
        for f in freqs:
            busy = {2412: 31, 2437: 36, 2462: 28, 5180: 18, 5220: 12, 5745: 16, 5785: 11}.get(
                f, r.choice((0, 1, 2, 3, 5)) if f < 5925 else 9 if (f - 5975) % 80 == 0 and r.random() < .7 else r.choice((0, 0, 1)))
            rows.append({"freq": f, "band": band, "age": 0.0 if f in owner else r.random() * (3 if f < 3000 else 9),
                         "heard": busy, "total": busy * 9, "every": 2.0, "visits": 12, "radio": owner.get(f)})
    bands = {band: {"channels": sum(x["band"] == band for x in rows), "median_age": age, "found": n, "per_minute": n // 3}
             for band, age, n in (("2.4", .9, 163), ("5", 2.1, 175), ("6", 3.4, 74)) if any(x["band"] == band for x in rows)}
    return {"channels": rows, "bands": bands, "radios": {n: {"freqs": f} for n, f in radios.items()}, "country": "US",
            "blocked": {"2.4": 0, "5": 0, "6": 59 if blocked else 0},
            "bluetooth": {"mode": "direct", "rate": 64.0, "radios": 1, "classic": False, "error": ""}}
