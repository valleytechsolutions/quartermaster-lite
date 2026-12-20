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
    return app


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--tour", action="store_true", help="also render the complete core screen tour")
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="typix-render-") as temporary:
        root = Path(temporary)
        app = build(root)
        try:
            def shot(name):
                if name.startswith(("top-board", "scout-")):
                    return  # Shared fixtures include GPIO-only routes unavailable on Typix.
                print("Rendering", name, flush=True)
                frame = samples.steady(app)
                assert frame.size == (1024, 768), (name, frame.size)
                frame.save(args.out / (name + ".png"))
            for name in ("Home", "Wardrive", "Hardware", "Settings", "Radio"):
                app.navigate(name)
                shot(name.lower())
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
            app.stop_wardrive()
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
                samples.tour(app, root, shot)
        finally:
            app.shutdown()
    print("Rendered Typix screens to", args.out)


if __name__ == "__main__":
    main()
