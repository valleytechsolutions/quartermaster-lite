"""Rectangular SDL surface for TypixDeck, derived from the shared Lite display.

Pointer coordinates use the same letterbox transform as presentation.
"""

from collections import deque
import os
import threading

from PIL import Image
from qtypix.pointer_feedback import Feedback

SIZE = (1024, 768)
OPEN_TIMEOUT = 30


def viewport(size, logical=SIZE):
    scale = min(size[0] / logical[0], size[1] / logical[1])
    width, height = max(1, round(logical[0] * scale)), max(1, round(logical[1] * scale))
    return ((size[0] - width) // 2, (size[1] - height) // 2, width, height)


def physical_rect(rect, size, logical=SIZE):
    x, y, width, height = viewport(size, logical)
    sx, sy = width / logical[0], height / logical[1]
    return (x + round(rect[0] * sx), y + round(rect[1] * sy),
            max(1, round(rect[2] * sx)), max(1, round(rect[3] * sy)))


def logical_position(position, size, logical=SIZE):
    x, y, width, height = viewport(size, logical)
    return ((position[0] - x) * logical[0] / width, (position[1] - y) * logical[1] / height)


def fit(img, size=SIZE, fill=(0, 0, 0)):
    """The picture as large as it fits, centered, with the sides kept in proportion."""
    if img.size == size:
        return img
    picture = img.convert("RGB")
    scale = min(size[0] / picture.width, size[1] / picture.height)
    shown = picture.resize((max(1, round(picture.width * scale)), max(1, round(picture.height * scale))),
                           Image.Resampling.LANCZOS)
    out = Image.new("RGB", size, fill)
    out.paste(shown, ((size[0] - shown.width) // 2, (size[1] - shown.height) // 2))
    return out


class Pointer:
    """Touches and clicks as (kind, x, y, seconds), kind "down", "move" or "up", in the frame's own pixels.

    The trackpad of the HackberryPi's BlackBerry keyboard comes as kind "nav", x and y being how far it slid, and
    "press" for its click. A mouse wheel comes as "nav" too.

    `fd` becomes readable when something is waiting, so the input loop wakes for a touch at once instead of at its
    next turn."""

    def __init__(self):
        self.events = deque(maxlen=256)
        self.lock = threading.Lock()
        self.fd, self._wake = os.pipe()
        os.set_blocking(self.fd, False)
        os.set_blocking(self._wake, False)

    def put(self, kind, x, y, at):
        with self.lock:
            # Thousands of pointer samples must not evict a press or its release.
            if (kind in ("move", "mouse_move") and len(self.events) >= 2
                    and self.events[-1][0] == self.events[-2][0] == kind
                    and all(min(a, b) <= mid <= max(a, b)
                            for a, mid, b in zip(self.events[-2][1:3], self.events[-1][1:3], (x, y)))):
                self.events[-1] = (kind, x, y, at)
            else:
                if len(self.events) == self.events.maxlen:
                    # Overload is explicit cancellation, never a release paired with an old press.
                    self.events.clear()
                    self.events.append(("focus", 0, 0, at))
                self.events.append((kind, x, y, at))
        try:
            os.write(self._wake, b"!")
        except OSError:
            pass  # Full: the loop is awake already.

    def take(self):
        try:
            while os.read(self.fd, 512):
                pass
        except OSError:
            pass
        with self.lock:
            out = list(self.events)
            self.events.clear()
        return out

    def close(self):
        for fd in (self.fd, self._wake):
            try:
                os.close(fd)
            except OSError:
                pass


class SdlDisplay:
    """One thread owns SDL: it opens the screen, shows the newest frame and reads touches, so the app's own threads
    (the boot animation runs on one) never call SDL themselves."""

    profile = "typix"

    def __init__(self, size=SIZE, window=False, direct=True):
        self.width, self.height = size
        self.window = window
        self.direct = direct or window
        self.panel = False
        self.pointer = Pointer()
        self._frame, self._shown, self._lock = None, None, threading.Lock()
        self._finger = None
        self._new, self._stop, self._ready = threading.Event(), threading.Event(), threading.Event()
        self.error = None
        self._thread = threading.Thread(target=self._run, daemon=True, name="sdl")
        try:
            self._thread.start()
        except RuntimeError:
            self.pointer.close()
            raise
        if not self._ready.wait(OPEN_TIMEOUT):
            self.close()
            raise TimeoutError("SDL2 did not open the screen in time")
        if self.error is not None:
            self.close()
            raise OSError("SDL2 could not open the screen: %s" % self.error) from self.error

    def show(self, img):
        picture = fit(img, (self.width, self.height))
        data = (picture if picture.mode == "RGB" else picture.convert("RGB")).tobytes()
        # Keep display metadata together with its pixels across focus changes.
        packet = (data, picture.info.get("idle_dial"), picture.info.get("idle_symbols", ()),
                  picture.info.get("control_regions", ()), picture.info.get("control_view"),
                  picture.info.get("alert_pulse"), picture.info.get("live", ()))
        with self._lock:
            if packet == self._shown:
                return  # The same picture as on the screen: nothing to send.
            self._frame = self._shown = packet
        self._new.set()

    def _run(self):
        video = None
        try:
            os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
            os.environ.setdefault("SDL_VIDEO_X11_WMCLASS", "quartermaster-typix")
            import pygame
            from qmlite import compass, live
            if self._stop.is_set():
                return
            video = pygame.display
            video.init()
            if self._stop.is_set():
                video.quit()
                return
            # A borderless surface lets the compositor put a terminal or browser above Lite.
            flags = pygame.RESIZABLE if self.window else (pygame.NOFRAME if self.panel else pygame.FULLSCREEN)
            size = (self.width, self.height)
            if self.window:
                desktop = pygame.display.get_desktop_sizes()[0]
                scale = min(1.0, max(320, desktop[0] - 80) / self.width, max(240, desktop[1] - 100) / self.height)
                size = (round(self.width * scale), round(self.height * scale))
            screen = pygame.display.set_mode(size, flags)
            if self._stop.is_set():
                video.quit()
                return
            pygame.display.set_caption("Quartermaster Typix")
            pygame.mouse.set_visible(self.direct)
        except Exception as exc:
            self.error = exc
            try:
                if video is not None:
                    video.quit()
            finally:
                self._ready.set()
            return
        self._ready.set()
        clock = __import__("time").monotonic
        surface_size = screen.get_size()
        self.surface_size = surface_size
        down = False
        # Low-level relative input mode only. On the handheld and desktop the cursor stays visible.
        # When using relative input, the mouse, which there is the
        # BlackBerry keyboard's trackpad, moves the selection and clicks it. Relative mode keeps the hidden pointer
        # from stopping at the screen's edge. In a window, a mouse points and clicks like a finger.
        pad = not self.direct
        focused = True
        dial, symbols, poses, moving, next_move = None, (), [], (), 0.0
        pulse, pulse_pose = None, None
        feedback, outline, frame = Feedback(), None, None
        start = clock()
        next_tick = start
        if pad:
            try:
                # Raspberry Pi OS ships pygame, where a hidden pointer and grab enable relative movement.
                if hasattr(pygame.mouse, "set_relative_mode"):
                    pygame.mouse.set_relative_mode(True)
                else:
                    pygame.event.set_grab(True)
            except (AttributeError, pygame.error):
                pass
        try:
            while not self._stop.is_set():
                self._new.wait(0.01)
                if screen.get_size() != surface_size:
                    surface_size = self.surface_size = screen.get_size()
                    down = False
                    feedback.clear()
                    self._finger = None
                    self.pointer.put("focus", 0, 0, clock())
                    with self._lock:
                        if self._frame is None:
                            self._frame = self._shown
                    self._new.set()
                for event in pygame.event.get():
                    if event.type in (pygame.WINDOWFOCUSLOST, pygame.WINDOWFOCUSGAINED):
                        if focused == (event.type == pygame.WINDOWFOCUSGAINED):
                            continue  # SDL also announces the initial focus at startup.
                        focused = event.type == pygame.WINDOWFOCUSGAINED
                        down = False
                        feedback.clear()
                        self._finger = None
                        self.pointer.put("focus", 0, 0, clock())
                        if pad:
                            pygame.event.set_grab(focused)
                            pygame.mouse.set_visible(not focused)
                        if focused:
                            with self._lock:
                                if self._frame is None:
                                    self._frame = self._shown
                            self._new.set()
                        continue
                    if event.type == pygame.QUIT:
                        self.pointer.put("key", "QUIT", "", clock())
                        continue
                    if not focused:
                        continue
                    if event.type == pygame.KEYDOWN:
                        feedback.clear()
                        name = pygame.key.name(event.key).upper().replace(" ", "")
                        name = {"RETURN": "ENTER", "ESCAPE": "ESC", "[ENTER]": "ENTER",
                                "KPENTER": "ENTER", "KEYPADENTER": "ENTER"}.get(name, name)
                        char = getattr(event, "unicode", "")
                        modifiers = getattr(event, "mod", 0)
                        if modifiers & (pygame.KMOD_CTRL | pygame.KMOD_ALT | pygame.KMOD_GUI) and not modifiers & pygame.KMOD_MODE:
                            if modifiers & pygame.KMOD_CTRL and not modifiers & (pygame.KMOD_ALT | pygame.KMOD_GUI) and name == "A":
                                self.pointer.put("key", "CTRL+A", "", clock())
                            continue  # Keep desktop shortcuts with the desktop.
                        if modifiers & pygame.KMOD_SHIFT and name in ("LEFT", "RIGHT", "HOME", "END", "TAB"):
                            name = "SHIFT+" + name
                        if name in ("UP", "DOWN", "LEFT", "RIGHT", "ESC", "ENTER", "TAB", "HOME", "END",
                                    "BACKSPACE", "DELETE", "PAGEUP", "PAGEDOWN", "SPACE", "F1", "MENU",
                                    "SHIFT+LEFT", "SHIFT+RIGHT", "SHIFT+HOME", "SHIFT+END", "SHIFT+TAB") or name in {"F%d" % n for n in range(1, 25)} or char.isprintable() and char:
                            self.pointer.put("repeat" if getattr(event, "repeat", False) else "key", name,
                                             char if char.isprintable() else "", clock())
                        continue
                    if pad:
                        self._pad_event(pygame, event, clock)
                        continue
                    # Touch controllers can produce both a finger stream and an emulated
                    # pointer. Never turn a synthesized button into an unconditional Enter.
                    if event.type in (pygame.FINGERDOWN, pygame.FINGERMOTION, pygame.FINGERUP):
                        if (event.type == pygame.FINGERDOWN and self._finger is None) or event.finger_id == self._finger:
                            kind = {pygame.FINGERDOWN: "down", pygame.FINGERMOTION: "move", pygame.FINGERUP: "up"}[event.type]
                            point = logical_position((event.x * surface_size[0], event.y * surface_size[1]),
                                                     surface_size, (self.width, self.height))
                            feedback.event(kind, point, touch=True)
                        self._pad_event(pygame, event, clock)
                        continue
                    if getattr(event, "touch", False):
                        continue
                    if event.type == pygame.MOUSEBUTTONDOWN and event.button == 3:
                        self.pointer.put("key", "ESC", "", clock())
                    elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
                        down = True
                        point = logical_position(event.pos, surface_size, (self.width, self.height))
                        feedback.event("down", point)
                        self.pointer.put("mouse_down", *point, clock())
                    elif event.type == pygame.MOUSEMOTION:
                        point = logical_position(event.pos, surface_size, (self.width, self.height))
                        feedback.event("move", point)
                        if down:
                            self.pointer.put("mouse_move", *point, clock())
                    elif event.type == pygame.MOUSEBUTTONUP and event.button == 1 and down:
                        down = False
                        point = logical_position(event.pos, surface_size, (self.width, self.height))
                        feedback.event("up", point)
                        self.pointer.put("mouse_up", *point, clock())
                    elif event.type == pygame.MOUSEWHEEL:
                        self.pointer.put("wheel", getattr(event, "x", 0), event.y, clock())
                dirty = []
                full = self._new.is_set()
                if full:
                    self._new.clear()
                    with self._lock:
                        packet, self._frame = self._frame, None
                    if packet is None:
                        continue
                    data, dial, symbols, regions, view, pulse, moving = packet
                    pulse_pose = None
                    feedback.targets(regions, view)
                    outline = None
                    frame = pygame.image.frombuffer(data, (self.width, self.height), "RGB")
                    if dial:
                        x, y, ink = dial
                        rect = pygame.Rect(x, y, 2 * compass.HALF + 1, 2 * compass.HALF + 1)
                        base = Image.frombytes("RGB", rect.size, pygame.image.tostring(frame.subsurface(rect), "RGB"))
                    if surface_size != (self.width, self.height):
                        x, y, width, height = viewport(surface_size, (self.width, self.height))
                        scaled = pygame.transform.smoothscale(frame, (width, height))
                        frame = pygame.Surface(surface_size)
                        frame.fill((0, 0, 0))
                        frame.blit(scaled, (int(x), int(y)))
                    poses = [0] * len(symbols)
                    screen.blit(frame, (0, 0))
                def paint(tile, area):
                    target = pygame.Rect(physical_rect(area, surface_size, (self.width, self.height)))
                    bitmap = pygame.image.frombuffer(tile.tobytes(), tile.size, "RGB")
                    if target.size != tile.size:
                        bitmap = pygame.transform.smoothscale(bitmap, target.size)
                    return screen.blit(bitmap, target)
                # Idle Home and the save notice opt in. Group rim and symbol updates
                # in one presentation, without invoking the application or moving targets.
                if dial and focused and (full or clock() >= next_tick):
                    elapsed = clock() - start
                    patch = compass.glint(base, ink, elapsed)
                    dirty.append(paint(patch, rect))
                    for index, symbol in enumerate(symbols):
                        pose = symbol.pose(elapsed)
                        if poses[index] == pose:
                            continue
                        tile = symbol.draw(pose)
                        dirty.append(paint(tile, (symbol.x, symbol.y, *tile.size)))
                        poses[index] = pose
                    # Missed frames are skipped, never queued up after suspension.
                    step = int(elapsed / compass.FRAME_INTERVAL) + 1
                    next_tick = start + step * compass.FRAME_INTERVAL
                # The live channel picture: a small area of its own, drawn here so that it stays smooth while the
                # collector has the processor.
                if moving and focused and (full or clock() >= next_move):
                    now = clock()
                    next_move = now + live.FRAME
                    for part, x, y in moving:
                        tile = part.frame(now)
                        if tile is not None:
                            dirty.append(paint(tile, (x, y, *tile.size)))
                # A new alert breathes for three seconds, then becomes static.
                # Its cached 64 px badge never invokes collection or repaints a page.
                if pulse is not None and focused:
                    pose = pulse.pose(clock())
                    if pose != pulse_pose:
                        dirty.append(paint(pulse.draw(pose), (pulse.x, pulse.y, 64, 64)))
                        pulse_pose = pose
                # Hover stays in SDL: it neither navigates nor wakes the app's
                # collection loop. Restore only the old outline's perimeter so
                # the cached animated symbols inside a tile are undisturbed.
                selected = feedback.selected() if focused else None
                if frame is not None and selected != outline:
                    def bounds(selection):
                        box, _ = selection
                        area = (box[0], box[1], box[2] - box[0] + 1, box[3] - box[1] + 1)
                        return pygame.Rect(physical_rect(area, surface_size, (self.width, self.height)))
                    edge = max(1, round(15 * viewport(surface_size, (self.width, self.height))[2] / self.width))
                    if outline:
                        old = bounds(outline)
                        for area in ((old.x, old.y, old.w, edge), (old.x, old.bottom - edge, old.w, edge),
                                     (old.x, old.y, edge, old.h), (old.right - edge, old.y, edge, old.h)):
                            strip = pygame.Rect(area).clip(frame.get_rect())
                            if strip.w and strip.h:
                                dirty.append(screen.blit(frame, strip, strip))
                    if selected:
                        color = (255, 240, 180) if selected[1] else (202, 171, 106)
                        dirty.append(pygame.draw.rect(screen, color, bounds(selected),
                                                     width=3 if selected[1] else 2, border_radius=max(1, edge - 3)))
                    outline = selected
                if full:
                    pygame.display.flip()
                elif dirty:
                    pygame.display.update(dirty)
        finally:
            pygame.display.quit()

    def _pad_event(self, pygame, event, clock):
        """Full screen: the first finger on the glass, and the trackpad. Mouse events made from a touch are left
        out, the finger events carry the same touch."""
        kind = event.type
        if kind in (pygame.FINGERDOWN, pygame.FINGERMOTION, pygame.FINGERUP):
            if kind == pygame.FINGERDOWN and self._finger is None:
                self._finger = event.finger_id
                what = "down"
            elif event.finger_id != self._finger:
                return
            elif kind == pygame.FINGERUP:
                self._finger = None
                what = "up"
            else:
                what = "move"
            size = getattr(self, "surface_size", (self.width, self.height))
            point = logical_position((event.x * size[0], event.y * size[1]), size, (self.width, self.height))
            self.pointer.put(what, *point, clock())
        elif getattr(event, "touch", False):
            return
        elif kind == pygame.MOUSEBUTTONDOWN and event.button == 1:
            self.pointer.put("press", 0, 0, clock())
        elif kind == pygame.MOUSEBUTTONDOWN and event.button == 3:
            self.pointer.put("key", "ESC", "", clock())
        elif kind == pygame.MOUSEMOTION:
            self.pointer.put("nav", event.rel[0], event.rel[1], clock())
        elif kind == pygame.MOUSEWHEEL:
            self.pointer.put("wheel", getattr(event, "x", 0), event.y, clock())

    def close(self):
        self._stop.set()
        self._new.set()
        self._thread.join(3)
        self.pointer.close()
