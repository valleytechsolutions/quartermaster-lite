"""The CM5 home masthead. The fixed compass rose is decorative, never a heading indicator."""

from functools import lru_cache
from math import cos, pi, sin
from pathlib import Path

from PIL import Image, ImageDraw

from quartermaster.ui.gfx import BG, GOLD, MUTED, SURFACE, TEXT, font, mix


CENTER = (548, 100)
HALF = 95
PERIOD = 12.0
FRAME_INTERVAL = 1 / 12


def mark_idle(canvas, left, top):
    """Only a visible, unobstructed Home dial opts in to SDL updates."""
    x, y = CENTER
    canvas.image.info["idle_dial"] = (left + x - HALF, top + y - HALF, canvas.hue(GOLD))


def glint(base, color, elapsed):
    """Return a fresh dial inset. Keep the chart, compass points and logo fixed."""
    tile = base.copy()
    draw = ImageDraw.Draw(tile)
    angle = 360 * (elapsed % PERIOD) / PERIOD - 90
    radius = 91
    bounds = (HALF - radius, HALF - radius, HALF + radius, HALF + radius)
    for step in range(14):
        start = angle - (14 - step) * 3
        draw.arc(bounds, start, start + 3, mix(color, (42, 43, 41), (step + 1) / 14), width=2)
    theta = angle * pi / 180
    x, y = round(HALF + 90 * cos(theta)), round(HALF + 90 * sin(theta))
    draw.ellipse((x - 3, y - 3, x + 3, y + 3), fill=color)
    draw.ellipse((x - 1, y - 1, x + 1, y + 1), fill=(255, 251, 215))
    return tile


def masthead(c):
    return _rose(*(c.hue(ink) for ink in (BG, SURFACE, GOLD, TEXT, MUTED)))


def dial(c, elapsed=None):
    """The round chart alone, clear around it. With a time its rim glints, as on Home."""
    cx, cy = CENTER
    face = masthead(c).crop((cx - HALF, cy - HALF, cx + HALF + 1, cy + HALF + 1)).convert("RGB")
    if elapsed is not None:
        face = glint(face, c.hue(GOLD), elapsed)
    face = face.convert("RGBA")
    mask = Image.new("L", face.size)
    ImageDraw.Draw(mask).ellipse((0, 0, face.width - 1, face.height - 1), fill=255)
    face.putalpha(mask)
    return face


@lru_cache(maxsize=2)
def _rose(bg, surface, gold, text, muted):
    """Rasterize the chart once per palette, off the frequent redraw path."""
    w, h, scale = 680, 200, 3
    paper = mix(bg, surface, .44)
    image = Image.new("RGB", (w * scale, h * scale), paper)
    d = ImageDraw.Draw(image)

    def xy(x, y):
        return round(x * scale), round(y * scale)

    def line(points, ink, weight=1):
        d.line([xy(*p) for p in points], ink, max(1, round(weight * scale)), joint="curve")

    def ring(cx, cy, radius, ink, fill=None, weight=1):
        d.ellipse([xy(cx - radius, cy - radius), xy(cx + radius, cy + radius)],
                  fill=fill, outline=ink, width=round(weight * scale))

    # Chart grid and contour lines fade out gently behind the status text.
    grid = mix(muted, paper, .095)
    for u in range(23, w, 35):
        line([(u, 0), (u, h)], grid, .6)
    for v in range(10, h, 35):
        line([(0, v), (w, v)], grid, .6)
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
    for x, y in ((338, 45), (408, 150), (443, 80), (653, 45), (653, 150)):
        mark = mix(gold, paper, .58)
        line([(x-3, y), (x+3, y)], mark, .85)
        line([(x, y-3), (x, y+3)], mark, .85)
    cx, cy = CENTER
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
    # The original spyglass is designed for dark backgrounds in both themes.
    ground = (8, 14, 17)
    ring(cx, cy, 29, bright, ground, 1.4)
    ring(cx, cy, 26, (81, 68, 32), weight=.75)
    with Image.open(Path(__file__).with_name("assets") / "icon.png") as source:
        logo = source.convert("RGBA").resize((48 * scale, 48 * scale), Image.Resampling.LANCZOS)
    image.paste(logo, xy(cx - 24, cy - 24), logo)
    return image.resize((w, h), Image.Resampling.LANCZOS)
