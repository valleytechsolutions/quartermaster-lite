"""The HackberryPi screen: a 720x720 picture shown through SDL2, or written straight to the framebuffer.

Every frame is drawn with Pillow, as on the CardputerZero. SDL2 (pygame-ce) hands it to the GPU, on the bare console
through KMS/DRM and on the Pi desktop in a full-screen window. Without SDL2 the frame goes to /dev/fb0, as
Quartermaster writes it on the CardputerZero.

A picture of another size, such as the CardputerZero's 320x170 boot frames or a notice, is fitted to the screen with
its sides kept in proportion.
"""

from collections import deque
import fcntl
import mmap
import os
import struct
import threading

from PIL import Image

SIZE = 720
OPEN_TIMEOUT = 30  # Bound window startup even on a cold, slow desktop.
NAV_WHEEL = 40  # trackpad pixels one notch of a mouse wheel counts as: one row
FBIOGET_VSCREENINFO = 0x4600
FBIOGET_FSCREENINFO = 0x4602


def viewport(size):
    side = min(size)
    return ((size[0] - side) // 2, (size[1] - side) // 2, side)


def physical_rect(rect, size, logical=SIZE):
    x, y, side = viewport(size)
    scale = side / logical
    return (x + round(rect[0] * scale), y + round(rect[1] * scale),
            max(1, round(rect[2] * scale)), max(1, round(rect[3] * scale)))


def logical_position(position, size, logical=SIZE):
    x, y, side = viewport(size)
    return ((position[0] - x) * logical / max(1, side), (position[1] - y) * logical / max(1, side))


def fit(img, size=(SIZE, SIZE), fill=(0, 0, 0)):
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

    profile = "lite"

    def __init__(self, size=SIZE, window=False, direct=False):
        self.width = self.height = size
        self.window = window
        self.direct = direct or window
        from qmlite import utilities
        self.panel = not window and utilities.enabled()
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
                  picture.info.get("live", ()))
        with self._lock:
            if packet == self._shown:
                return  # The same picture as on the screen: nothing to send.
            self._frame = self._shown = packet
        self._new.set()

    def _run(self):
        video = None
        try:
            os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
            os.environ.setdefault("SDL_VIDEO_X11_WMCLASS", "quartermaster-lite")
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
                side = max(320, min(self.width, desktop[0] - 80, desktop[1] - 100))
                size = (side, side)
            screen = pygame.display.set_mode(size, flags)
            if self._stop.is_set():
                video.quit()
                return
            pygame.display.set_caption("Quartermaster Lite")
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
                                    "SHIFT+LEFT", "SHIFT+RIGHT", "SHIFT+HOME", "SHIFT+END", "SHIFT+TAB") or char.isprintable() and char:
                            self.pointer.put("repeat" if getattr(event, "repeat", False) else "key", name,
                                             char if char.isprintable() else "", clock())
                        continue
                    if pad:
                        self._pad_event(pygame, event, clock)
                        continue
                    # Touch controllers can produce both a finger stream and an emulated
                    # pointer. Never turn a synthesized button into an unconditional Enter.
                    if event.type in (pygame.FINGERDOWN, pygame.FINGERMOTION, pygame.FINGERUP):
                        self._pad_event(pygame, event, clock)
                        continue
                    if getattr(event, "touch", False):
                        continue
                    if event.type == pygame.MOUSEBUTTONDOWN and event.button == 3:
                        self.pointer.put("key", "ESC", "", clock())
                    elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
                        down = True
                        self.pointer.put("mouse_down", *logical_position(event.pos, surface_size, self.width), clock())
                    elif event.type == pygame.MOUSEMOTION and down:
                        self.pointer.put("mouse_move", *logical_position(event.pos, surface_size, self.width), clock())
                    elif event.type == pygame.MOUSEBUTTONUP and event.button == 1 and down:
                        down = False
                        self.pointer.put("mouse_up", *logical_position(event.pos, surface_size, self.width), clock())
                    elif event.type == pygame.MOUSEWHEEL:
                        self.pointer.put("wheel", getattr(event, "x", 0), event.y, clock())
                full = self._new.is_set()
                if full:
                    self._new.clear()
                    with self._lock:
                        packet, self._frame = self._frame, None
                    if packet is None:
                        continue
                    data, dial, symbols, moving = packet
                    frame = pygame.image.frombuffer(data, (self.width, self.height), "RGB")
                    if dial:
                        x, y, ink = dial
                        rect = pygame.Rect(x, y, 2 * compass.HALF + 1, 2 * compass.HALF + 1)
                        base = Image.frombytes("RGB", rect.size, pygame.image.tostring(frame.subsurface(rect), "RGB"))
                    if surface_size != (self.width, self.height):
                        x, y, side = viewport(surface_size)
                        scaled = pygame.transform.smoothscale(frame, (int(side), int(side)))
                        frame = pygame.Surface(surface_size)
                        frame.fill((0, 0, 0))
                        frame.blit(scaled, (int(x), int(y)))
                    poses = [0] * len(symbols)
                    screen.blit(frame, (0, 0))
                dirty = []

                def paint(tile, area):
                    target = pygame.Rect(physical_rect(area, surface_size, self.width))
                    bitmap = pygame.image.frombuffer(tile.tobytes(), tile.size, "RGB")
                    if target.size != tile.size:
                        bitmap = pygame.transform.smoothscale(bitmap, target.size)
                    return screen.blit(bitmap, target)

                # Only the idle Home view opts in. Group the rim and changed symbols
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
            point = logical_position((event.x * size[0], event.y * size[1]), size, self.width)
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


class FramebufferDisplay:
    """/dev/fb0 at 16 or 32 bits a pixel. The HackberryPi's DPI panel is 720x720; a larger console is letterboxed."""

    profile = "lite"

    def __init__(self, device=None, size=SIZE):
        self.device = device or os.environ.get("QMLITE_FBDEV", "/dev/fb0")
        self.width = self.height = size
        self.pointer = None
        self.fd = os.open(self.device, os.O_RDWR)
        try:
            var = bytearray(160)
            fcntl.ioctl(self.fd, FBIOGET_VSCREENINFO, var)
            self.screen_w, self.screen_h, _, _, _, _, self.bpp = struct.unpack_from("7I", var, 0)
            fix_format = "16sL" + "I" * 6 + "HHHI"
            fix = bytearray(struct.calcsize(fix_format))
            fcntl.ioctl(self.fd, FBIOGET_FSCREENINFO, fix)
            fields = struct.unpack(fix_format, fix)
            self.size, self.stride = fields[2], fields[8]
            if self.bpp not in (16, 32):
                raise OSError("Expected a 16 or 32-bit framebuffer, found %d bits" % self.bpp)
            self.map = mmap.mmap(self.fd, self.size, mmap.MAP_SHARED, mmap.PROT_READ | mmap.PROT_WRITE)
        except Exception:
            os.close(self.fd)
            raise

    def pixels(self, img):
        if self.bpp == 16:
            from quartermaster.ui.display import to_rgb565
            return to_rgb565(img)
        r, g, b = img.convert("RGB").split()
        return Image.merge("RGBA", (b, g, r, Image.new("L", img.size, 255))).tobytes()

    def show(self, img):
        picture = fit(fit(img, (self.width, self.height)), (self.screen_w, self.screen_h))
        data = self.pixels(picture)
        row = self.screen_w * self.bpp // 8
        if self.stride == row:
            self.map.seek(0)
            self.map.write(data)
            return
        for y in range(self.screen_h):
            self.map.seek(y * self.stride)
            self.map.write(data[y * row:(y + 1) * row])

    def close(self):
        try:
            self.map.seek(0)
            self.map.write(b"\x00" * min(self.size, self.stride * self.screen_h))
            self.map.close()
        finally:
            os.close(self.fd)


class MemoryDisplay:
    """Keeps the last frame. Used by the tests and the screenshot tool."""

    profile = "lite"

    def __init__(self, size=SIZE):
        self.width = self.height = size
        self.pointer = Pointer()
        self.frame = None
        self.frames = 0

    def show(self, img):
        self.frame = fit(img, (self.width, self.height)).convert("RGB")
        self.frames += 1

    def close(self):
        self.pointer.close()


def open_display(kind="auto", window=False):
    """The screen to draw on: "sdl", "fb", or "auto" for SDL2 with the framebuffer as the fallback."""
    if kind in ("auto", "sdl"):
        try:
            return SdlDisplay(window=window, direct=True)
        except (OSError, ImportError) as exc:
            if kind == "sdl":
                raise
            print("SDL2 not available (%s), using the framebuffer" % exc)
    return FramebufferDisplay()
