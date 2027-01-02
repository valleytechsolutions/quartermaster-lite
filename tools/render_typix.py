#!/usr/bin/env python3
"""Render the real Typix UI against the core's synthetic hardware fixtures. No radio I/O."""

import argparse
from functools import partial
from pathlib import Path
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import qtypix

qtypix.use_vendored()
sys.path.insert(0, str(qtypix.VENDOR / "tools"))
import render_screens as samples
import sample_drive
from quartermaster.alerts import tones
from qtypix.app import TypixApp
from qtypix.settings import ShortcutSettings, DeviceHealth
from qtypix.shortcuts import Shortcuts


def build(root):
    tones.find_player = lambda: None
    samples.App = partial(TypixApp, shortcuts=Shortcuts(root / "shortcuts.json"))
    display = samples.Display()
    display.profile = "typix"
    display.width, display.height = 1024, 768
    app = samples.build(root, display=display)
    app.cap.cardputer, app.cap.usb_supported = False, True
    # A made-up channel picture and a working scan service, so that the live parts have something to show.
    from qmlite import live
    app.scan_country, app.scan_problem = "US", ""
    app.apply_country = lambda say=False: None
    app.survey = lambda: live.sample_survey() if app.wardriving or app.recon_running else None
    import math
    for name, size in (("wifi", 9), ("ble", 4), ("rows", 11)):
        trend = app.lite.trends[name]
        trend.add = lambda *args, **kwargs: None
        trend.steps.extend(round(size * (1 + .6 * math.sin(i / 4 + size) + .3 * math.sin(i * 1.7))) for i in range(60))
    return app


def animated_home(frame, destination):
    """Preview the same bounded inset updates that SDL draws on idle Home."""
    from qmlite import compass
    x, y, ink = frame.info["idle_dial"]
    size = 2 * compass.HALF + 1
    base = frame.crop((x, y, x + size, y + size))
    palette = frame.convert("RGB").quantize(colors=256)
    frames = []
    for index in range(144):
        elapsed = index * compass.FRAME_INTERVAL
        current = frame.copy().convert("RGB")
        current.paste(compass.glint(base, ink, elapsed), (x, y))
        for symbol in frame.info.get("idle_symbols", ()):
            current.paste(symbol.draw(symbol.pose(elapsed)), (symbol.x, symbol.y))
        frames.append(current.quantize(palette=palette))
    frames[0].save(destination, save_all=True, append_images=frames[1:], duration=83, loop=0, optimize=True)


def animated_alert(frame, destination):
    pulse = frame.info["alert_pulse"]
    palette = frame.convert("RGB").quantize(colors=256)
    frames = []
    for index in range(48):
        current = frame.copy().convert("RGB")
        current.paste(pulse.draw(pulse.pose(pulse.started + index / 8)), (pulse.x, pulse.y))
        frames.append(current.quantize(palette=palette))
    frames[0].save(destination, save_all=True, append_images=frames[1:], duration=125, loop=0, optimize=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--tour", action="store_true", help="also render the complete core screen tour")
    parser.add_argument("--animated-home", action="store_true", help="save an actual idle Home animation preview")
    parser.add_argument("--animated-save", action="store_true", help="save the compass animation used while saving")
    parser.add_argument("--animated-alert", action="store_true", help="save a synthetic alert presentation preview")
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="typix-render-") as temporary:
        root = Path(temporary)
        app = build(root)
        try:
            saving = app.lite.saving("Saving the wardrive…")
            saving.save(args.out / "saving.png")
            if args.animated_save:
                animated_home(saving, args.out / "typix-saving.gif")
            def shot(name):
                if name.startswith(("top-board", "scout-")):
                    return  # Shared fixtures include GPIO-only routes unavailable on Typix.
                # Some core tours construct a stock Settings page directly.
                # Render that sample with the desktop options, just as Typix's
                # production navigation does, without adding Cardputer clocks/GPIO.
                if type(app.screen) is samples.screens.Settings:
                    page = app.screen
                    selected = page.items[page.index][0]
                    page.items = samples.screens.Settings(diy=True, updates=False, cardputer=False).items
                    page.index = next((i for i, row in enumerate(page.items) if row[0] == selected), 1)
                    page.top = min(page.top, page.index)
                print("Rendering", name, flush=True)
                frame = samples.steady(app)
                assert frame.size == (1024, 768), (name, frame.size)
                frame.save(args.out / (name + ".png"))
            for name in ("Home", "Wardrive", "Hardware", "Settings", "Radio"):
                app.navigate(name)
                shot(name.lower())
                if name == "Home" and args.animated_home:
                    animated_home(app.compose(), args.out / "typix-home.gif")
            for name, page in (("shortcuts", ShortcutSettings()), ("device-health", DeviceHealth())):
                app.home()
                app.push(page)
                shot(name)
            from quartermaster.ui.screens.dialogs import Confirm, TextInput
            for name, page in (("confirm", Confirm("Save this wardrive?", "Save the active log and stop recording.", "Save & stop", lambda: None)),
                               ("text-input", TextInput("Network password", lambda text: None, initial="sample", secret=True))):
                app.home()
                app.push(page)
                shot(name)
            app.home()
            app.start_wardrive(ask=False)
            shot("wardrive-live")
            from tests.test_drive_watch import AXON_BLE, Player, watch
            original = app.drive.watch
            detector = watch(root / "synthetic-alert", player=Player(), **app.cfg)
            try:
                app.drive.watch = detector
                detector.offer_ble(AXON_BLE)
                detector.drain()
                app.toast_until = 0
                shot("wardrive-alert")
                if args.animated_alert:
                    animated_alert(app.compose(), args.out / "typix-alert.gif")
            finally:
                detector.stop()
                app.drive.watch = original
            app.home()
            shot("home-recording")
            app.navigate("Wardrive")
            fixed = app.gps.fix
            app.gps.fix = {"valid": False, "source": "/dev/ttyUSB0"}
            shot("wardrive-gps-lost")
            app.stop_wardrive()
            app.start_wardrive(ask=False)
            shot("wardrive-waiting")
            app.stop_wardrive()
            app.gps.fix = fixed
            app.home()
            from quartermaster.ui.screens.radio_assignments import RadioAssignments
            app.push(RadioAssignments())
            shot("radio-assignments")
            if args.tour:
                samples.old_logs(root)
                app.home()
                # The shared tour predates the Typix landing page. Exercise its explicit
                # Start action when the tour navigates to a stopped wardrive.
                from qtypix.render import Standby
                press = samples.press

                def press_typix(app, *names):
                    press(app, *names)
                    if isinstance(app.screen, Standby) and "W" in names:
                        press(app, "ENTER")
                samples.press = press_typix
                sample_drive.match_tour()
                samples.tour(app, root, shot)
                sample_drive.tour(app, root, samples.NOW - 3600, shot)
                sample_drive.history_tour(app, root, samples.NOW - 3600, shot)
        finally:
            app.shutdown()
    print("Rendered Typix screens to", args.out)


if __name__ == "__main__":
    main()
