"""The CM5 home masthead. The fixed compass rose is decorative, never a heading indicator."""

from functools import lru_cache
from math import cos, pi, sin

from PIL import Image, ImageDraw

from quartermaster.ui.gfx import BG, GOLD, MUTED, SURFACE, TEXT, font, mix


def masthead(c):
    return _rose(*(c.hue(ink) for ink in (BG, SURFACE, GOLD, TEXT, MUTED)))


@lru_cache(maxsize=2)
def _rose(bg, surface, gold, text, muted):
    """Rasterize the chart once per palette, off the frequent redraw path."""
    w, h, scale = 680, 200, 3
    paper = mix(muted, surface, .055)
    image = Image.new("RGB", (w * scale, h * scale), paper)
    d = ImageDraw.Draw(image)

    def xy(x, y):
        return round(x * scale), round(y * scale)

    def line(points, ink, weight=1):
        d.line([xy(*p) for p in points], ink, max(1, round(weight * scale)), joint="curve")

    def ring(cx, cy, radius, ink, fill=None, weight=1):
        d.ellipse([xy(cx - radius, cy - radius), xy(cx + radius, cy + radius)],
                  fill=fill, outline=ink, width=round(weight * scale))

    # Two sets of nested contours sweep behind a dark instrument dial.
    for cx, cy, aspect in ((332, -47, .63), (668, 222, .86), (403, 246, .67)):
        for i in range(1, 24):
            points = []
            for step in range(181):
                t = step * pi / 90
                r = (8 + 9 * i) * (1 + .085 * sin(5 * t + i * .07) + .075 * cos(3 * t - i * .05))
                points.append((cx + r * cos(t), cy + aspect * r * sin(t) - .25 * r * cos(t)))
            line(points, mix(muted, paper, .34 if i % 5 == 0 else .19), .9)
    fade = Image.new("L", (w * scale, 1))
    fade.putdata([round(255 * max(0, min(1, (445 - x / scale) / 220))) for x in range(w * scale)])
    image.paste(paper, (0, 0, w * scale, h * scale), fade.resize(image.size))
    cx, cy = 548, 100
    subdued, bright = mix(muted, paper, .52), mix(gold, paper, .66)
    ring(cx, cy, 93, subdued, mix(bg, surface, .4))
    ring(cx, cy, 89, bright)
    ring(cx, cy, 73, subdued, weight=.75)
    ring(cx, cy, 49, subdued, weight=.65)

    def polar(i, radius):
        return cx + sin(i * pi / 180) * radius, cy - cos(i * pi / 180) * radius

    for i in range(0, 360, 3):
        major = i % 30 == 0
        length = 11 if major else 7 if i % 15 == 0 else 4
        line([polar(i, 86 - length), polar(i, 86)], gold if major else muted, 1.6 if major else .85)
    for i in range(0, 360, 45):
        if i % 90 == 0:
            d.text(xy(*polar(i, 61)), "NESW"[i // 90], font=font("monob", 16 * scale),
                   fill=gold if not i else text, anchor="mm")
        else:
            line([polar(i, 38), polar(i, 72)], subdued, .7)
    for i in (45, 135, 225, 315, 0, 90, 180, 270):
        main = i % 90 == 0
        tip = polar(i, 49 if main else 37)
        for side, color in ((-1, gold if main else muted), (1, bright if main else subdued)):
            d.polygon([xy(cx, cy), xy(*tip), xy(*polar(i + side * 45, 12 if main else 8))], color)
    ring(cx, cy, 8, gold, surface, 1.6)
    ring(cx, cy, 3, text, text)
    out = image.resize((w, h), Image.Resampling.LANCZOS)
    return out
