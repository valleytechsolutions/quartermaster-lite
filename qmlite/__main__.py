"""Entry point: `python3 -m qmlite`, installed as `quartermaster-lite`.

It starts Quartermaster as Quartermaster's own entry point does for a DIY Pi, with three differences: the screen is
Lite's (SDL2 or the framebuffer), touch is read with the keyboard, and the battery falls back on the HackberryPi's
fuel gauge."""

import argparse
from contextlib import ExitStack
from functools import partial
import os
import signal
import sys
import threading

import qmlite

qmlite.use_vendored()


def main(argv=None):
    parser = argparse.ArgumentParser(prog="quartermaster-lite", description="Quartermaster Lite wardriver")
    parser.add_argument("--display", choices=("auto", "sdl", "fb"), default="auto",
                        help="SDL2 (KMS on the console, a window on the desktop) or /dev/fb0; auto tries SDL2 first")
    parser.add_argument("--window", action="store_true", help="a window instead of full screen, for testing")
    parser.add_argument("--no-splash", action="store_true", help="skip the boot animation")
    parser.add_argument("--version", action="store_true", help="print the versions, then exit")
    args = parser.parse_args(argv)
    os.umask(0o077)
    path = [d for d in os.environ.get("PATH", "/usr/bin:/bin").split(os.pathsep) if d]
    os.environ["PATH"] = os.pathsep.join(path + [d for d in ("/usr/sbin", "/sbin") if d not in path])

    from quartermaster import __version__ as engine
    if args.version:
        print("Quartermaster Lite %s (Quartermaster %s)" % (qmlite.__version__, engine))
        return 0

    from quartermaster.system import config, power
    from qmlite import battery
    battery.install(power)
    cfg = config.load()
    if cfg.get("gps_source") == "/dev/ttyS0":
        cfg["gps_source"] = "auto"  # A setting carried over from a Cardputer's Cap / Grove connector.
    with ExitStack() as cleanup:
        from qmlite.display import open_display
        from qmlite.render import LiteUI
        from qmlite.touch import Gestures, open_input
        lite = LiteUI()
        try:
            display = open_display(args.display, window=args.window)
            cleanup.callback(display.close)
            keyboard = open_input(display, Gestures(lambda: lite.targets))
            cleanup.callback(keyboard.close)
        except (OSError, ImportError) as exc:
            print("Cannot open the screen or the keyboard: %s" % exc, file=sys.stderr)
            return 2
        intro = None
        if not args.no_splash and cfg.get("splash", True):
            from qmlite.boot import Intro
            intro = Intro(display)
            cleanup.callback(intro.stop)

        from quartermaster.lora import sx1262
        from quartermaster.system import faults, hardware
        from quartermaster.logbook import wigle
        from quartermaster.modes.engine import DEFAULT_ROOT
        from quartermaster.logbook.gnss import GPS
        from quartermaster.system.power import Rails
        from quartermaster.ui.app import HardwareWatch
        from qmlite import updates
        from qmlite.app import LiteApp
        faults.path = DEFAULT_ROOT / "errors.log"
        gps_ports = partial(hardware.gps_candidates, cardputer=False)
        rails = Rails(())
        cleanup.callback(rails.restore_all)
        gps = GPS(cfg.get("gps_source", "auto"), candidates=gps_ports, rails=rails, power=cfg.get("gps_power", True))
        stopped = threading.Event()
        worker = threading.Thread(target=gps.run, args=(stopped,), daemon=True, name="gps")
        worker.start()
        cleanup.callback(worker.join, 3)
        cleanup.callback(stopped.set)
        app = LiteApp(display, keyboard, gps, cfg, root=DEFAULT_ROOT, splash=not args.no_splash, intro=intro,
                      hw=HardwareWatch(gps_ports=gps_ports), cap=sx1262.Cap(rails, cardputer=False),
                      updates=updates.check, lite=lite)
        wigle.prune_empty(app.logs_dir)

        def stop(*_):
            app.running = False
            stopped.set()
        for sig in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
            signal.signal(sig, stop)
        app.run()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
