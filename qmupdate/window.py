"""What is on screen while the app itself is closed: the download, the check, the install, then the app again.

The app puts this process in its own place, so the package can be replaced while nothing of the app runs. Everything
it needs is loaded before the install starts, because the files it came from are replaced under it.
"""

import argparse
from functools import lru_cache
import os
import signal
import sys
import threading
import time

from qmupdate import client, releases

FRAME = 1 / 20
LINGER = (1.2, 7.0)          # s the outcome stays: worked, failed
STEPS = (("download", "Download"), ("verify", "Check"), ("install", "Install"), ("open", "Open"))
SHARE = {"check": (0, 0), "download": (0, .6), "verify": (.6, .65), "close": (.65, .68), "install": (.68, .97),
         "open": (1, 1)}
INSTALL_SECONDS = 25         # s an install takes on a Pi; the bar slows down and never claims to be done


class Progress:
    """Where the update is, from the service's reports. Read by the picture, written by the thread that listens."""

    def __init__(self, clock=time.monotonic):
        self.clock, self.step, self.since = clock, "check", clock()
        self.done = self.size = 0
        self.worked, self.words = None, ""

    def report(self, said):
        step = said.get("step")
        if step not in SHARE:
            return
        if step != self.step:
            self.step, self.since = step, self.clock()
        if step == "download" and isinstance(said.get("size"), int) and said["size"] > 0:
            self.done, self.size = int(said.get("done") or 0), said["size"]

    def finish(self, worked, words):
        self.words, self.worked = words, worked
        if worked:
            self.report({"step": "open"})

    @property
    def share(self):
        """How much of the bar is filled."""
        low, high = SHARE[self.step]
        if self.step == "download":
            return low + (high - low) * (self.done / self.size if self.size else 0)
        if self.step == "install":
            waited = (self.clock() - self.since) / INSTALL_SECONDS
            return low + (high - low) * waited / (1 + waited)
        return high

    @property
    def line(self):
        if self.worked is not None:
            return self.words
        return {"check": "Asking GitHub for the release", "verify": "Checking the file against the release",
                "close": "Waiting for Quartermaster to close", "install": "Installing. Keep the device powered on.",
                "open": "Opening Quartermaster",
                "download": "Downloading %.1f of %.1f MB" % (self.done / 1e6, self.size / 1e6)}[self.step]


@lru_cache(maxsize=4)
def _bar(width, height):
    """The three bands' colors running into each other, rounded."""
    from PIL import Image, ImageDraw
    from quartermaster.ui.gfx import BAND_COLOR, mix
    green, cyan, violet = (BAND_COLOR[band] for band in ("2.4", "5", "6"))
    line = Image.new("RGB", (width, 1))
    for x in range(width):
        t = 2 * x / max(1, width - 1)
        line.putpixel((x, 0), tuple(mix(cyan, green, t) if t < 1 else mix(violet, cyan, t - 1)))
    bar = line.resize((width, height)).convert("RGBA")
    mask = Image.new("L", (width * 3, height * 3))
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, width * 3 - 1, height * 3 - 1), radius=height * 3 // 2, fill=255)
    bar.putalpha(mask.resize((width, height), Image.Resampling.LANCZOS))
    return bar


def _cut(bar, width):
    """The first part of the bar, with the round end of the whole."""
    part, end = bar.crop((0, 0, width, bar.height)), bar.height // 2
    alpha = part.getchannel("A")
    alpha.paste(bar.getchannel("A").crop((bar.width - end, 0, bar.width, bar.height)), (width - end, 0))
    part.putalpha(alpha)
    return part


def picture(progress, before, after, size, now=0.0):
    """One frame, for either screen."""
    from qmlite import compass, live
    from quartermaster.ui.gfx import AMBER, FAINT, GOLD, GREEN, LINE, MUTED, SURFACE_2, TEXT, Canvas, font
    width, height = size
    c = Canvas(size)
    live.backdrop(c)
    middle, top = width // 2, (height - 640) // 2
    failed, worked = progress.worked is False, progress.worked is True
    c.text((middle, top + 20), "Q U A R T E R M A S T E R", font("monob", 20), GOLD, anchor="mm")
    live.card(c, (middle - 320, top + 54, middle + 320, top + 604), GOLD if not failed else AMBER, radius=22)
    c.paste(compass.dial(c, now if progress.worked is None else None), (middle - compass.HALF, top + 84))
    title = "Update stopped" if failed else "Updated" if worked else "Updating"
    c.text((middle, top + 316), title, font("display", 34), AMBER if failed else GREEN if worked else TEXT, anchor="mm")
    c.text((middle, top + 354), "Version %s" % before if failed else "%s  to  %s" % (before, after), font("monob", 20),
           MUTED, anchor="mm")
    left, right = middle - 272, middle + 272
    if not failed:
        bar = _bar(right - left, 14)
        c.rect((left, top + 392, right, top + 406), fill=SURFACE_2, radius=7)
        filled = max(14, round((right - left) * min(1.0, progress.share)))
        c.paste(_cut(bar, filled), (left, top + 392))
        names = [name for name, _ in STEPS]
        at = names.index({"check": "download", "close": "verify"}.get(progress.step, progress.step))
        for index, (_, label) in enumerate(STEPS):
            sx = left + (right - left) * (2 * index + 1) // (2 * len(STEPS))
            ink = GREEN if index < at or worked else GOLD if index == at else FAINT
            live.dot(c, sx, top + 440, ink, 11, index == at and not worked)
            c.text((sx, top + 466), label, font("ui", 18), TEXT if index <= at else MUTED, anchor="mm")
    under = top + 396 if failed else top + 498
    c.line((left, under, right, under), fill=LINE)
    lines = c.wrap(progress.line, right - left, font("ui", 20))[:6 if failed else 3]
    for index, line in enumerate(lines):
        c.text((middle, under + 26 + index * 26), line, font("ui", 20), AMBER if failed else TEXT, anchor="mm")
    if not failed and len(lines) < 3:
        c.text((middle, top + 584), "Drives, settings and keys stay", font("ui", 17), MUTED, anchor="mm")
    return c.image


def open_screen(package, window):
    if package == "quartermaster-typix":
        from qtypix.display import SIZE, SdlDisplay
        return SdlDisplay(window=window), SIZE
    from qmlite.display import SIZE, open_display
    return open_display("sdl", window=window), (SIZE, SIZE)


def main(argv=None, install=client.install, reopen=client.reopen, screen=open_screen, linger=LINGER):
    parser = argparse.ArgumentParser(prog="qmupdate.window")
    parser.add_argument("package", choices=releases.PACKAGES)
    parser.add_argument("before")
    parser.add_argument("version")
    parser.add_argument("arguments", nargs="*")
    args = parser.parse_args(argv)
    if args.package == "quartermaster-typix":
        import qtypix
        qtypix.use_vendored()
    else:
        import qmlite
        qmlite.use_vendored()
    # Closing the window or logging out must not leave a half-told story: the service finishes on its own.
    for sig in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
        signal.signal(sig, lambda *_: os._exit(0))
    progress, after, started = Progress(), releases.shown(args.version), time.monotonic()
    display = None
    try:
        display, size = screen(args.package, "--window" in args.arguments)
        # Draw every kind of frame once, so that fonts and modules are loaded while their files are still there.
        for worked in (True, False, None):
            trial = Progress()
            if worked is not None:
                trial.finish(worked, "Ready")
            frame = picture(trial, args.before, after, size)
        display.show(frame)
    except Exception as exc:                      # without a picture the update still works
        print("The update runs without a window: %s" % exc, file=sys.stderr)

    def follow():
        progress.finish(*install(args.version, progress.report))
    worker = threading.Thread(target=follow, daemon=True, name="update")
    worker.start()
    ended = None
    while True:
        now = time.monotonic()
        if not worker.is_alive():
            if progress.worked is None:
                progress.finish(False, "The update stopped. Check the version in Settings.")
            ended = ended or now
            if now - ended >= linger[0 if progress.worked else 1]:
                break
        if display is not None:
            try:
                display.show(picture(progress, args.before, after, size, now - started))
            except Exception as exc:
                print("The update window stopped drawing: %s" % exc, file=sys.stderr)
                display.close()
                display = None
        time.sleep(FRAME)
    if display is not None:
        display.close()
    print(progress.words, flush=True)
    reopen(args.package, args.arguments, progress.worked, progress.words)
    return 0 if progress.worked else 1


if __name__ == "__main__":
    raise SystemExit(main())
