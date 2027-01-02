"""Quartermaster's own screens, drawn sharp at the HackberryPi's size.

Every Quartermaster screen lays itself out on a 320-pixel-wide canvas and draws through a handful of primitives:
text, rectangles, lines, ellipses, polygons, icons and pictures. ScaledCanvas keeps those coordinates and the text
measurements exactly as Quartermaster expects them, and draws each primitive k times larger on the real picture, with
the fonts at k times their size. So a screen is laid out as on the CardputerZero, pixel for pixel, but every letter
and line is drawn at full resolution instead of being enlarged afterwards.

The canvas is also taller than the Cardputer's 170 pixels, so a screen fills the square: `stretch()` moves
Quartermaster's height and the constants made from it, and lets the lists show as many more rows as now fit.
"""

from functools import lru_cache
import math

from PIL import Image, ImageFont

from quartermaster.ui import gfx, textlayout

K = 720 / 320
CARD_H = 170
TALL_H = 294   # 320 x 294 logical: the content between the status bar and the key row is 260, 585 px on screen


@lru_cache(maxsize=512)
def scaled_font(path, size, index=0):
    try:
        return ImageFont.truetype(path, size, index=index)
    except OSError:
        return ImageFont.load_default(size)


def big(f, k):
    """The font at k times its size."""
    path = getattr(f, "path", None)
    if not path:
        return f
    return scaled_font(path, max(1, round(f.size * k)), getattr(f, "index", 0))


# Quartermaster keeps 1,024 drawn strings; at this size a screen holds more of them, so Lite keeps its own.
_stamp = lru_cache(maxsize=4096)(getattr(gfx._stamp, "__wrapped__", gfx._stamp))


class ScaledDraw:
    """ImageDraw's calls in Quartermaster's coordinates, drawn k times larger."""

    def __init__(self, draw, k):
        self.real, self.k = draw, k

    def _p(self, v):
        return v * self.k

    def _box(self, box):
        x0, y0, x1, y1 = box
        k = self.k
        # Pillow's boxes include their last pixel: a box one pixel wide stays k pixels wide.
        return (x0 * k, y0 * k, x1 * k + k - 1, y1 * k + k - 1)

    def _points(self, points):
        if not points:
            return points
        if isinstance(points[0], (tuple, list)):
            return [(x * self.k, y * self.k) for x, y in points]
        return [v * self.k for v in points]

    def _w(self, width):
        return max(1, round((width or 1) * self.k))

    def text(self, xy, text, font=None, fill=None, anchor=None, **kwargs):
        self.real.text((xy[0] * self.k, xy[1] * self.k), text, font=big(font, self.k) if font else None, fill=fill,
                       anchor=anchor, **kwargs)

    def bitmap(self, xy, bitmap, fill=None):
        mask = bitmap.resize((max(1, round(bitmap.width * self.k)), max(1, round(bitmap.height * self.k))),
                             Image.Resampling.BILINEAR)
        self.real.bitmap((round(xy[0] * self.k), round(xy[1] * self.k)), mask, fill=fill)

    def rectangle(self, box, fill=None, outline=None, width=1):
        self.real.rectangle(self._box(box), fill=fill, outline=outline, width=self._w(width))

    def rounded_rectangle(self, box, radius=0, fill=None, outline=None, width=1, **kwargs):
        self.real.rounded_rectangle(self._box(box), radius=radius * self.k, fill=fill, outline=outline,
                                    width=self._w(width), **kwargs)

    def line(self, xy, fill=None, width=0, joint=None):
        points = self._points(list(xy))
        if len(points) == 4 and not isinstance(points[0], tuple):
            x0, y0, x1, y1 = points
            # A straight one-pixel line stays centred on the pixel row it was drawn on.
            if y0 == y1:
                y0 = y1 = y0 + (self.k - 1) / 2
            if x0 == x1:
                x0 = x1 = x0 + (self.k - 1) / 2
            points = [x0, y0, x1, y1]
        self.real.line(points, fill=fill, width=self._w(width), joint=joint)

    def ellipse(self, box, fill=None, outline=None, width=1):
        self.real.ellipse(self._box(box), fill=fill, outline=outline, width=self._w(width))

    def arc(self, box, start, end, fill=None, width=1):
        self.real.arc(self._box(box), start, end, fill=fill, width=self._w(width))

    def chord(self, box, start, end, fill=None, outline=None, width=1):
        self.real.chord(self._box(box), start, end, fill=fill, outline=outline, width=self._w(width))

    def pieslice(self, box, start, end, fill=None, outline=None, width=1):
        self.real.pieslice(self._box(box), start, end, fill=fill, outline=outline, width=self._w(width))

    def polygon(self, xy, fill=None, outline=None, width=1):
        self.real.polygon(self._points(list(xy)), fill=fill, outline=outline, width=self._w(width))

    def point(self, xy, fill=None):
        points = list(xy)
        if points and not isinstance(points[0], (tuple, list)):
            points = list(zip(points[::2], points[1::2]))
        for x, y in points:
            self.real.rectangle((x * self.k, y * self.k, x * self.k + self.k - 1, y * self.k + self.k - 1), fill=fill)

    def __getattr__(self, name):
        return getattr(self.real, name)


class ScaledCanvas(gfx.Canvas):
    """A gfx.Canvas in Quartermaster's coordinates whose picture is k times larger."""

    k = K

    def __init__(self, size=None, plain=False, k=None):
        if k is not None:
            self.k = k
        self.logical = size or (gfx.W, gfx.H)
        real = (round(self.logical[0] * self.k), round(self.logical[1] * self.k))
        super().__init__(real, plain)
        self.real_draw = self.draw
        self.draw = ScaledDraw(self.real_draw, self.k)
        self._native = set()

    def put(self, xy, text, f, fill=gfx.TEXT, anchor="la", *, direction=None):
        """Text at the anchor, drawn once at the real size and pasted from then on, as Quartermaster does.

        The font that has the letters, and the way they are read, are chosen as Quartermaster chooses them."""
        direction = direction or textlayout.ui_direction(text)
        text = gfx.one_line(text)
        f, language = textlayout.resolve(f, text)
        x, y = xy[0] * self.k, xy[1] * self.k
        face = big(f, self.k)
        fx, fy = math.modf(x)[0], math.modf(y)[0]
        if fx < 0 or fy < 0 or not isinstance(face, ImageFont.FreeTypeFont):
            self.real_draw.text((x, y), text, font=face, fill=fill, anchor=anchor,
                                **textlayout.options(direction, language))
            return
        stamp = _stamp(face, text, anchor, round(fx, 1), round(fy, 1), direction, language)
        if stamp:
            mask, dx, dy = stamp
            self.real_draw.bitmap((int(x) + dx, int(y) + dy), mask, fill)

    def art(self, name, size=None):
        """A picture from the assets, made at the size it is shown, so it stays sharp."""
        if size is None:
            picture = super().art(name, None)
            size = picture.size if picture is not None else None
            if picture is None:
                return None
        sharp = super().art(name, (max(1, round(size[0] * self.k)), max(1, round(size[1] * self.k))))
        if sharp is not None:
            self._native.add(id(sharp))
        return sharp

    def paste(self, img, xy):
        if img is None:
            return
        x, y = round(xy[0] * self.k), round(xy[1] * self.k)
        if id(img) not in self._native:
            sharp = img.mode in ("1", "L", "P") or (img.mode == "RGB" and len(img.getcolors(4) or ()) <= 2)
            img = img.resize((max(1, round(img.width * self.k)), max(1, round(img.height * self.k))),
                             Image.Resampling.NEAREST if sharp else Image.Resampling.LANCZOS)
        self.image.paste(img, (x, y), img if img.mode == "RGBA" else None)

    def paste_native(self, img, xy):
        """A picture already made at the real size, at a place in Quartermaster's coordinates."""
        self.image.paste(img, (round(xy[0] * self.k), round(xy[1] * self.k)), img if img.mode == "RGBA" else None)


def sharp_icons(icons):
    """Icons drawn at the size they are shown, instead of drawn small and enlarged."""
    plain = icons.draw
    if getattr(plain, "lite", False):
        return

    def draw(canvas, name, x, y, size, color):
        k = getattr(canvas, "k", None)
        if not isinstance(canvas, ScaledCanvas):
            return plain(canvas, name, x, y, size, color)
        size = int(size)
        for i, part in enumerate(icons.LOGOS.get(name, (name,))):
            canvas.paste_native(icons.render(part, round(size * k), canvas.hue(tuple(color))),
                                (x + i * (size + icons.gap(size)), y))
    draw.lite = True
    icons.draw = draw


# How tall a row is in the lists that show a fixed number of rows, where it is not the usual 14 pixels, so the
# taller canvas shows as many more rows as fit.
ROW_HEIGHTS = {"Settings": 16, "IgnoreList": 16, "Picker": 16, "Keys": 18, "HomeWifi": 16, "Hardware": 24,
               "Recon": 16, "MyAlerts": 16, "SkipList": 16, "DriveAlerts": 16, "Recordings": 16, "Nodes": 18,
               "Logs": 14, "Details": 13, "Categories": 16, "AlertTypes": 16}
ROW = 14
_STRETCHED = {}


def stretch(height=TALL_H, rows=ROW_HEIGHTS):
    """Make Quartermaster lay its screens out `height` pixels tall. Returns the rows added to each list."""
    import inspect
    import sys
    if _STRETCHED.get("height") == height:
        return _STRETCHED["added"]
    # Every screen module, so that every list is found.
    from importlib import import_module
    for name in ("app", "biscuit_screen", "jcmk_screen", "listen_screens", "lora_screens", "node_screen",
                 "radio_screens", "screens", "sky_screens", "stats_screen", "stick_screens"):
        import_module("quartermaster.ui." + name)
    from quartermaster.ui import fox_screen, recon_screens
    from quartermaster.ui.screens import base
    old_h, old_bottom = gfx.H, gfx.CONTENT_BOTTOM
    extra = height - old_h
    new_bottom = old_bottom + extra
    modules = [sys.modules[n] for n in list(sys.modules) if n == "quartermaster.ui" or n.startswith("quartermaster.ui.")]
    for module in modules:
        for attr, old, new in (("H", old_h, height), ("CONTENT_BOTTOM", old_bottom, new_bottom)):
            if getattr(module, attr, None) == old:
                setattr(module, attr, new)
    recon_screens.BANNER_TOP += extra
    fox_screen.TRACE = fox_screen.TRACE[:3] + (fox_screen.TRACE[3] + extra,)
    fox_screen.MAP = fox_screen.MAP[:3] + (fox_screen.MAP[3] + extra,)
    defaults = list(base.ListMixin.scrollbar.__defaults__)
    defaults[-1] = new_bottom - 2
    base.ListMixin.scrollbar.__defaults__ = tuple(defaults)
    plain_scrollbar = base.ListMixin.scrollbar

    def scrollbar(screen, canvas, count, visible, x=gfx.W - 4, y0=base.TOP, y1=new_bottom - 2):
        plain_scrollbar(screen, canvas, count, visible, x, y0, y1)
        canvas.image.info["list_scroll"] = (screen, count, visible, x, y0, y1)

    base.ListMixin.scrollbar = scrollbar
    added = {}
    for module in modules:
        for _, cls in inspect.getmembers(module, inspect.isclass):
            if cls.__module__ != module.__name__ or not isinstance(vars(cls).get("VISIBLE"), int):
                continue
            more = extra // rows.get(cls.__name__, ROW)
            cls.VISIBLE += more
            added[cls.__module__ + "." + cls.__name__] = more
    for name in ("VISIBLE",):
        for module in modules:
            if isinstance(getattr(module, name, None), int) and module.__name__.endswith("jcmk_screen"):
                setattr(module, name, getattr(module, name) + extra // 18)
    _STRETCHED.update(height=height, added=added)
    return added
