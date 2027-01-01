"""Cardputer alert semantics, laid out for a touch screen without owning detection or audio."""

from dataclasses import dataclass
from functools import lru_cache
import time

from PIL import Image, ImageDraw
from quartermaster.ui import recon_screens as source
from quartermaster.ui.recon_text import category_label, category_name, confidence_name, evidence_text, flood_title
from quartermaster.ui.gfx import AMBER, WATCH_FILL


def current(app, banners):
    """Read the same current event as the original banner; never create a sighting."""
    if "drive" in banners:
        view = source.drive_alert(app)
        if view is None:
            return None
        shown, count = view["alert"], view["fold"]
        fill, ink = source.BANNER_FILL.get(view["category"], (WATCH_FILL, AMBER))
        if view.get("summary"):
            title = "%d new alert%s" % (count, "s" if count != 1 else "")
            detail = ", ".join(category_name(kind, kind) for kind in view["kinds"])
        elif shown.get("flood"):
            title, detail = flood_title(shown), evidence_text(shown["evidence"])
        else:
            title = category_label(shown["category"], shown["label"]) + ("  ×%d" % count if count > 1 else "")
            detail = "%s  ·  %s" % (flood_title(shown) or shown.get("address") or "—",
                                    confidence_name(shown["confidence"]))
            if shown.get("owner"):
                detail += "  ·  " + shown["owner"]
        return dict(title=title, detail=detail, rssi=view.get("rssi"), fill=fill, ink=ink,
                    age=view["age"], source="WARDRIVE ALERT", quiet=True)
    if "recon" in banners:
        shown = source.fresh_alert(app)
        if shown is None:
            return None
        strong = shown["confidence"] >= source.recon.STRONG or shown.get("follow")
        fill, ink = (source.ALARM_FILL, source.RED) if strong else (WATCH_FILL, AMBER)
        more = app.recon.unseen_alerts - 1
        title = ("FOLLOWING?  " if shown.get("follow") else "") + category_label(shown["category"], shown["label"])
        title += "  +%d" % more if more > 0 else ""
        return dict(title=title, detail="%s  ·  %s" % (shown.get("name") or shown["address"],
                    confidence_name(shown["confidence"])), rssi=shown.get("rssi"), fill=fill, ink=ink,
                    age=app.recon.clock() - shown["time"], source="RECON ALERT", quiet=False)
    return None


@lru_cache(maxsize=64)
def tile(ink, fill, pose):
    """A cached 64 px warning badge; only its small border breathes."""
    image = Image.new("RGB", (64, 64), fill)
    draw = ImageDraw.Draw(image)
    strength = (0.55, 0.75, 1.0, 0.75)[pose]
    edge = tuple(round(a + (b - a) * strength) for a, b in zip(fill, ink))
    draw.rounded_rectangle((1, 1, 62, 62), radius=16, outline=edge, width=2)
    draw.line(((32, 13), (51, 47), (13, 47), (32, 13)), fill=ink, width=3, joint="curve")
    draw.line((32, 26, 32, 35), fill=ink, width=3)
    draw.ellipse((30, 39, 34, 43), fill=ink)
    return image


@dataclass(frozen=True)
class Pulse:
    x: int
    y: int
    ink: tuple
    fill: tuple
    started: float

    def pose(self, now):
        age = max(0.0, now - self.started)
        return int(age * 4) % 4 if age < source.BLINK_SECONDS else 2

    size = (64, 64)

    def frame(self, now):
        return self.draw(self.pose(now))

    def draw(self, pose):
        return tile(self.ink, self.fill, pose)


def paint(ui, c, app, view, left, right, y):
    """Native touch banner with the original title, evidence and signal fields."""
    height = 146
    box = (left, y, right, y + height)
    fill, ink = view["fill"], view["ink"]
    c.rect(box, fill=fill, outline=ink, radius=15, width=2)
    c.rect((left + 2, y + 18, left + 6, y + height - 18), fill=ink, radius=2)
    pulse = Pulse(left + 16, y + 42, tuple(c.hue(ink)), tuple(c.hue(fill)),
                  time.monotonic() - max(0.0, view["age"]))
    c.paste(pulse.draw(pulse.pose(time.monotonic())), (pulse.x, pulse.y))
    c.image.info["alert_pulse"] = pulse
    c.image.info["feedback_blocker"] = box
    x = left + 96
    c.text((x, y + 14), view["source"], ui.mono, ink)
    c.text((x, y + 37), view["title"], ui.title, source.TEXT, width=right - x - 170)
    c.text((x, y + 76), view["detail"], ui.tiny, source.BANNER_TEXT, width=right - x - 20)
    c.text((x, y + 113), "Tap to dismiss  ·  Del hide", ui.tiny, source.MUTED)
    if view["rssi"] is not None:
        c.text((right - 18, y + 46), "%s dBm" % source.fmt_rssi(view["rssi"]), ui.monob, ink, anchor="ra")
    ui.target(box, "BACKSPACE")
    if view["quiet"]:
        quiet = (right - 162, y + 100, right - 12, y + 138)
        c.rect(quiet, fill=fill, outline=ink, radius=9)
        c.text(((quiet[0] + quiet[2]) // 2, y + 119), "Quiet 10 min", ui.tiny, ink, anchor="mm")
        ui.target(quiet, "Q")
