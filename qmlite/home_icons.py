"""Artwork for the square Lite menu. Animation frames never read application state."""

from functools import lru_cache
from math import cos, pi, sin
from typing import NamedTuple

from PIL import Image, ImageDraw

from quartermaster.ui import icons
from quartermaster.ui.gfx import mix


SIZE = (124, 72)
FPS = 12
CYCLE = 6 * FPS
ACTIVE_FRAMES = 18
SCALE = 3


class Symbol(NamedTuple):
    x: int
    y: int
    index: int
    name: str
    paper: tuple
    ink: tuple
    accent: tuple

    def pose(self, seconds):
        """One short gesture per icon in reading order, with two moving at a time."""
        step = (int(seconds * FPS) - self.index * (CYCLE // 8)) % CYCLE
        return step if step < ACTIVE_FRAMES else 0

    def draw(self, pose=0):
        return _draw(self.name, self.paper, self.ink, self.accent, pose)


@lru_cache(maxsize=12)
def plate(w, h, ground, paper, rule, accent, selected):
    """The center stays flat so restoring the animation patch leaves no seams."""
    k = SCALE
    out = Image.new("RGB", (w * k, h * k), ground)
    d = ImageDraw.Draw(out)
    d.rounded_rectangle((0, 0, w*k-1, h*k-1), 13*k, fill=paper,
                        outline=accent if selected else rule, width=(2 if selected else 1)*k)
    if selected:
        d.rounded_rectangle(((w//2-18)*k, 0, (w//2+18)*k, 4*k), 2*k, fill=accent)
    return out.resize((w, h), Image.Resampling.LANCZOS)


def _emblems(paper, ink, accent, phase):
    """Use both original alpha masks. Neither mark rotates, stretches or gets cropped."""
    tile = Image.new("RGB", SIZE, paper)
    # The right-hand artwork has wide transparent margins in its original square.
    for x, y, mask in ((3, 7, icons.biscuit(58)), (67, 9, icons.jcmk(54))):
        tile.paste(ink, (x, y, x+mask.width, y+mask.height), mask)
        if phase:
            # A narrow reflection passes over the artwork, leaving its outline fixed.
            trail = Image.new("L", (mask.width, 1))
            center = phase * (SIZE[0] + 44) - 22 - x
            trail.putdata([int(225 * max(0, 1 - abs(i-center)/21)**2) for i in range(mask.width)])
            reflection = Image.composite(trail.resize(mask.size), Image.new("L", mask.size), mask)
            tile.paste(accent, (x, y, x+mask.width, y+mask.height), reflection)
    return tile


@lru_cache(maxsize=160)
def _draw(name, paper, ink, accent, pose):
    """Generate a small supersampled glyph, once per pose and palette."""
    t = pose / ACTIVE_FRAMES
    if name == "node":
        return _emblems(paper, ink, accent, t)
    motion = sin(pi*t)**2
    k = SCALE
    img = Image.new("RGB", (SIZE[0]*k, SIZE[1]*k), paper)
    d = ImageDraw.Draw(img)
    wash = mix(ink, paper, .13)

    def xy(x, y):
        return round((x+SIZE[0]/2)*k), round((y+SIZE[1]/2)*k)

    def dot(x, y, r, fill):
        d.ellipse((xy(x-r, y-r), xy(x+r, y+r)), fill=fill)

    def line(points, color, width=3):
        ps = [xy(x, y) for x, y in points]
        d.line(ps, fill=color, width=round(k*width), joint="curve")
        for x, y in (points[0], points[-1]):
            dot(x, y, width/2, color)

    def box(x0, y0, x1, y1, r, color, fill=paper, width=3):
        d.rounded_rectangle([xy(x0, y0), xy(x1, y1)], round(r*k),
                            fill=fill, outline=color, width=round(k*width))

    def arc(x, y, r, a0, a1, color, width=3):
        pts = [(x+r*cos(a*pi/180), y+r*sin(a*pi/180))
               for a in (a0+(a1-a0)*n/36 for n in range(37))]
        line(pts, color, width)

    def lift(delay):
        return sin(pi * min(1, max(0, (t-delay)/.52)))**2

    if name == "wifi":
        for n, r in enumerate((17, 30, 43)):
            wave = lift(n*.18)
            arc(0, 20, r+2*wave, 225, 315, mix(accent, ink, wave), 4.7)
        dot(0, 20, 5, accent)
    elif name == "eye":
        # A horizontal glance. Keep the almond and its outer corners absolutely still.
        pts = [(x, 19*cos(x*pi/66)) for x in range(-33, 34)]
        line(pts, ink, 3.6)
        line([(x, -y) for x, y in pts], ink, 3.6)
        shift = sin(2*pi*t)*motion*11
        dot(shift, 0, 12, accent)
        dot(shift, 0, 7.7, paper)
        dot(shift-1, 0, 4.3, ink)
        dot(shift+4, -4, 1.8, ink)
    elif name == "folder":
        line([(-29, 17), (-29, -19), (-26, -22), (-10, -22),
              (-4, -16), (22, -16), (25, -13), (25, 0)], ink, 3.4)
        y = -12-11*motion
        box(-19, y, 18, 9, 3, accent, paper, 2.4)
        line([(-12, y+6), (6, y+6)], accent, 2)
        pts = [(-29, 18), (-22, -4), (-19, -6), (29, -6), (32, -3), (25, 19), (22, 22), (-26, 22), (-29, 18)]
        d.polygon([xy(x, y) for x, y in pts], fill=paper)
        line(pts, ink, 3.4)
    elif name == "tower":
        for side in (0, 180):
            for i, r in enumerate((18, 28)):
                wave = lift(i*.25)
                arc(0, -7, r+2.6*wave, side-41, side+41, mix(accent, ink, wave), 3.4)
        line([(-12, 26), (0, -7), (12, 26)], ink, 3.4)
        line([(-8, 16), (8, 16)], ink, 3)
        dot(0, -7, 9, paper)
        dot(0, -7, 5.8, accent)
    elif name == "chip":
        box(-20, -20, 20, 20, 5, ink, paper, 3.4)
        box(-10, -10, 10, 10, 2, accent, mix(accent, paper, .12+.30*motion), 2.7)
        for i in range(16):
            a = (i//4)*pi/2
            u = (i%4)*8-12
            flash = max(0, 1-abs(18*t-i-1)/2)
            line([(r*sin(a)+u*cos(a), -r*cos(a)+u*sin(a)) for r in (21, 27)],
                 mix(accent, ink, flash), 3)
    elif name == "sliders":
        for i, (y, x, offset) in enumerate(((-17, -10, 12), (0, 11, -13), (17, -6, 12))):
            x += offset * lift(i*.2)
            line([(-27, y), (27, y)], ink, 3.2)
            dot(x, y, 9.2, paper)
            dot(x, y, 7.3, accent if i == 1 else ink)
            dot(x, y, 3.6, paper)
    elif name == "podium":
        for i, height in enumerate((19, 36, 26, 48)):
            x = i*15-27
            top = 23 - height - (10 if i in (0, 2) else -9)*lift(i*.14)
            color = accent if i == 3 else ink
            box(x, top, x+9, 23, 2, color, color if i == 3 else wash, 2.5)
    elif name == "record":
        dot(0, 0, 25, ink)
        dot(0, 0, 22, paper)
        dot(0, 0, 14, ink)
    else:
        mark = icons.render(name, 48*k, ink)
        img.paste(mark, xy(-24, -24), mark)
    return img.resize(SIZE, Image.Resampling.LANCZOS)
