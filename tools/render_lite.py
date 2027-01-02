#!/usr/bin/env python3
"""Every screen of Quartermaster's own sample tour, as Lite draws it at 720x720:
python3 tools/render_lite.py [--out screenshots] [--theme dark] [--only home,wardrive]

It runs Quartermaster's tools/render_screens.py tour (the same sample wardrive, logs, Recon and aircraft) with Lite's
App and LiteUI in place of the CardputerZero's, so the pictures show exactly what Lite shows for that state."""

import argparse
import math
from pathlib import Path
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import qmlite  # noqa: E402

qmlite.use_vendored()
sys.path.insert(0, str(qmlite.VENDOR / "tools"))
import render_screens as qm  # noqa: E402
import sample_drive  # noqa: E402
from qmlite import boot, live  # noqa: E402
from qmlite.app import LiteApp  # noqa: E402
from quartermaster.alerts import tones  # noqa: E402
from quartermaster.ui import gfx  # noqa: E402


def main():
    tones.find_player = lambda: None
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", default=str(ROOT / "screenshots"))
    parser.add_argument("--theme", default="dark", choices=sorted(gfx.THEMES))
    parser.add_argument("--only", default="", help="comma-separated shot names to keep")
    parser.add_argument("--boot", action="store_true", help="also write the boot animation frames")
    parser.add_argument("--appliance", action="store_true", help="show dedicated-image system shortcuts")
    args = parser.parse_args()
    only = {name for name in args.only.split(",") if name}
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    if args.boot:
        for name, t in (("boot-1", 0.25), ("boot-2", 0.5), ("boot-3", 0.7), ("boot-4", 1.0)):
            boot.frame(t).save(out / (name + ".png"))
    root = Path(tempfile.mkdtemp(prefix="qmlite-shots-"))
    qm.App = LiteApp
    if args.appliance:
        from qmlite import utilities
        utilities.enabled = lambda: True
        utilities.Utilities.launch = lambda *_: None  # Sample tours must never start system applications.
    qm.old_logs(root)
    app = qm.build(root, theme=args.theme)
    # A made-up channel picture and a working scan service, so that the live parts have something to show.
    app.scan_country, app.scan_problem = "US", ""
    app.cfg["country_set"] = True
    app.apply_country = lambda say=False: None
    app.survey = lambda: live.sample_survey() if app.wardriving or app.recon_running else None
    for name, size in (("wifi", 9), ("ble", 4), ("rows", 11)):
        trend = app.lite.trends[name]
        trend.add = lambda *args, **kwargs: None
        trend.steps.extend(round(size * (1 + .6 * math.sin(i / 4 + size) + .3 * math.sin(i * 1.7))) for i in range(60))
    app.cap.cardputer = False
    app.cap.usb_supported = True
    count = [0]

    class Done(Exception):
        pass

    def shot(name):
        if only and name not in only:
            return
        qm.steady(app).save(out / (name + ".png"))
        count[0] += 1
        only.discard(name)
        if args.only and not only:
            raise Done()

    try:
        from qmlite.audio import Speakers
        from qmlite.keyboard import Controls
        from quartermaster.ui.recon_screens import AlertTypes, Categories
        from quartermaster.ui.screens.dialogs import Confirm, TextInput
        for name, screen in (("controls", Controls()), ("alert-types", AlertTypes()), ("watch-list", Categories()),
                             ("speaker-setup", Speakers()),
                             ("confirmation", Confirm("Save this wardrive?", "Save the current log and stop recording.",
                                                      "Save & stop", lambda: None)),
                             ("text-entry", TextInput("Network password", lambda _: None, initial="sample", secret=True,
                                                      hint="Type with the physical keyboard, then tap Join.", ok="Join"))):
            if not only or name in only:
                app.home()
                app.push(screen)
                shot(name)
        app.home()
        sample_drive.match_tour()
        qm.tour(app, root, shot)
        sample_drive.tour(app, root, qm.NOW - 3600, shot)
        sample_drive.history_tour(app, root, qm.NOW - 3600, shot)
    except Done:
        pass
    finally:
        app.shutdown()
    print("%d screenshots in %s" % (count[0], out))


if __name__ == "__main__":
    main()
