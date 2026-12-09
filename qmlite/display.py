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
FBIOGET_VSCREENINFO = 0x4600
FBIOGET_FSCREENINFO = 0x4602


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
    """Touches and clicks as (kind, x, y, seconds), kind "down", "move" or "up", in the frame's own pixels."""

    def __init__(self):
        self.events = deque(maxlen=256)

    def put(self, kind, x, y, at):
        self.events.append((kind, x, y, at))

    def take(self):
        out = []
        while self.events:
            out.append(self.events.popleft())
        return out


class SdlDisplay:
    """One thread owns SDL: it opens the screen, shows the newest frame and reads touches, so the app's own threads
    (the boot animation runs on one) never call SDL themselves."""

    profile = "lite"

    def __init__(self, size=SIZE, window=False):
        self.width = self.height = size
        self.window = window
        self.pointer = Pointer()
        self._frame, self._lock = None, threading.Lock()
        self._new, self._stop, self._ready = threading.Event(), threading.Event(), threading.Event()
        self.error = None
        self._thread = threading.Thread(target=self._run, daemon=True, name="sdl")
        self._thread.start()
        self._ready.wait(10)
        if self.error is not None:
            raise OSError("SDL2 could not open the screen: %s" % self.error)

    def show(self, img):
        picture = fit(img, (self.width, self.height)).convert("RGB")
        with self._lock:
            self._frame = picture.tobytes()
        self._new.set()

    def _run(self):
        try:
            os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
            import pygame
            pygame.display.init()
            flags = 0 if self.window else pygame.FULLSCREEN
            screen = pygame.display.set_mode((self.width, self.height), flags)
            pygame.display.set_caption("Quartermaster Lite")
            pygame.mouse.set_visible(self.window)
        except Exception as exc:
            self.error = exc
            self._ready.set()
            return
        self._ready.set()
        clock = __import__("time").monotonic
        surface_size = screen.get_size()
        sx, sy = self.width / surface_size[0], self.height / surface_size[1]
        down = False
        try:
            while not self._stop.is_set():
                self._new.wait(0.01)
                for event in pygame.event.get():
                    if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
                        down = True
                        self.pointer.put("down", event.pos[0] * sx, event.pos[1] * sy, clock())
                    elif event.type == pygame.MOUSEMOTION and down:
                        self.pointer.put("move", event.pos[0] * sx, event.pos[1] * sy, clock())
                    elif event.type == pygame.MOUSEBUTTONUP and event.button == 1:
                        down = False
                        self.pointer.put("up", event.pos[0] * sx, event.pos[1] * sy, clock())
                if not self._new.is_set():
                    continue
                self._new.clear()
                with self._lock:
                    data, self._frame = self._frame, None
                if data is None:
                    continue
                frame = pygame.image.frombuffer(data, (self.width, self.height), "RGB")
                if surface_size != (self.width, self.height):
                    frame = pygame.transform.smoothscale(frame, surface_size)
                screen.blit(frame, (0, 0))
                pygame.display.flip()
        finally:
            pygame.display.quit()

    def close(self):
        self._stop.set()
        self._new.set()
        self._thread.join(3)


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
        pass


def open_display(kind="auto", window=False):
    """The screen to draw on: "sdl", "fb", or "auto" for SDL2 with the framebuffer as the fallback."""
    if kind in ("auto", "sdl"):
        try:
            return SdlDisplay(window=window)
        except (OSError, ImportError) as exc:
            if kind == "sdl":
                raise
            print("SDL2 not available (%s), using the framebuffer" % exc)
    return FramebufferDisplay()
