"""Run Quartermaster Typix as an ordinary Linux desktop application."""

import argparse
from contextlib import ExitStack
from functools import partial
import os
from pathlib import Path
import signal
import sys
import threading

import qtypix
from qtypix import profile


def main(argv=None):
    parser = argparse.ArgumentParser(prog="quartermaster-typix")
    parser.add_argument("--window", action="store_true", help="open a resizable desktop window")
    parser.add_argument("--version", action="store_true")
    args = parser.parse_args(argv)
    os.umask(0o077)
    profile.configure()
    qtypix.use_vendored()
    from quartermaster import __version__ as engine
    if args.version:
        print("Quartermaster Typix %s (Quartermaster %s)" % (qtypix.__version__, engine))
        return 0

    from quartermaster.system import config, hardware, faults
    from quartermaster.radio import helper_client
    from quartermaster.logbook.gnss import GPS
    from quartermaster.modes.engine import DEFAULT_ROOT
    from quartermaster.system.power import Rails
    from quartermaster.ui.app import HardwareWatch
    from quartermaster.lora import sx1262
    from qmlite.desktop import Instance, AlreadyRunning
    from qmlite.touch import Gestures, open_input
    from qtypix.display import SdlDisplay
    from qtypix.render import TypixUI
    from qtypix.app import TypixApp
    from qtypix.shortcuts import Shortcuts
    from qmrecord import options, pipe
    from qmupdate import page as update_page

    # The node modes read WORDS, everything else PI_WORDS.
    for words in (helper_client.WORDS, helper_client.PI_WORDS):
        words.update(missing="Typix radio helper missing. Install the Typix .deb package.",
                     no_group="Run quartermaster-typix-setup-user, then log out and back in.")
    profile.install_serial_filter(hardware)
    options.install()
    cfg = config.load()
    update_page.remember(cfg, config)
    if cfg.get("gps_source", "auto").startswith("/dev/") and profile.management_port(cfg["gps_source"], hardware):
        print("The Typix management port cannot be used as GPS. Select an external receiver.", file=sys.stderr)
        return 2
    faults.path = DEFAULT_ROOT / "errors.log"
    with ExitStack() as cleanup:
        try:
            cleanup.enter_context(Instance(config.PATH))
        except AlreadyRunning:
            print("Quartermaster Typix is already running with this profile.", file=sys.stderr)
            return 3
        ui = TypixUI()
        try:
            display = SdlDisplay(window=args.window)
            cleanup.callback(display.close)
        except (OSError, ImportError) as exc:
            print("Cannot open the display: %s" % exc, file=sys.stderr)
            return 2
        keyboard = open_input(display, Gestures(lambda: ui.targets, lambda: ui.scroll))
        cleanup.callback(keyboard.close)
        gps_ports = partial(hardware.gps_candidates, cardputer=False)
        rails = Rails(())
        cleanup.callback(rails.restore_all)
        gps = GPS(cfg.get("gps_source", "auto"), candidates=gps_ports, rails=rails, power=False)
        stopped = threading.Event()
        worker = threading.Thread(target=gps.run, args=(stopped,), daemon=True, name="gps")
        worker.start()
        cleanup.callback(worker.join, 3)
        cleanup.callback(stopped.set)
        app = TypixApp(display, keyboard, gps, cfg, root=DEFAULT_ROOT, splash=False, updates=None, ui=ui,
                       config_path=config.PATH, shortcuts=Shortcuts(Path(config.PATH).with_name("shortcuts.json")),
                       hw=HardwareWatch(gps_ports=gps_ports, battery_reader=profile.battery),
                       cap=pipe.Radios(sx1262.Cap(rails, cardputer=False), usb_supported=True))

        def stop(*_):
            app.running = False
            stopped.set()
        for sig in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
            signal.signal(sig, stop)
        app.run()
    update_page.hand_over(app, sys.argv[1:] if argv is None else argv)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
