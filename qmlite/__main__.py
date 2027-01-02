"""Entry point: `python3 -m qmlite`, installed as `quartermaster-lite`.

It starts Quartermaster as Quartermaster's own entry point does for a DIY Pi, with three differences: the screen is
Lite's (SDL2 or the framebuffer), touch is read with the keyboard, and the battery falls back on the HackberryPi's
fuel gauge."""

import argparse
from contextlib import ExitStack
from functools import partial
import gc
import os
import signal
import sys
import threading

import qmlite

qmlite.use_vendored()


SETTLE_AFTER = 10.0  # s after the app starts
GC_THRESHOLD = (5000, 20, 20)


def settle():
    """Once Quartermaster has loaded: what it made to start is kept out of the garbage collector's way, and the
    collector runs less often. On the CM5 that takes the small pauses out of the radar and the lists."""
    gc.collect()
    gc.freeze()
    gc.set_threshold(*GC_THRESHOLD)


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

    from qmlite import desktop
    desktop.configure()
    from quartermaster.system import config, power
    from qmlite import alert_tones, battery, preferences
    from qmrecord import options, pipe
    from qmupdate import page as update_page
    options.install()
    alert_tones.install()
    battery.install(power)
    cfg = preferences.load()
    update_page.remember(cfg, config)
    if cfg.get("gps_source") == "/dev/ttyS0":
        cfg["gps_source"] = "auto"  # A setting carried over from a Cardputer's Cap / Grove connector.
    with ExitStack() as cleanup:
        try:
            cleanup.enter_context(desktop.Instance(config.PATH))
        except desktop.AlreadyRunning as exc:
            print(str(exc), file=sys.stderr)
            return 3
        from qmlite.display import open_display
        from qmlite.render import LiteUI
        from qmlite.touch import Gestures, open_input
        lite = LiteUI()
        try:
            display = open_display(args.display, window=args.window)
            cleanup.callback(display.close)
            keyboard = open_input(display, Gestures(lambda: lite.targets, lambda: lite.scroll))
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
                      hw=HardwareWatch(gps_ports=gps_ports),
                      cap=pipe.Radios(sx1262.Cap(rails, cardputer=False), usb_supported=True),
                      updates=updates.check, lite=lite)
        wigle.prune_empty(app.logs_dir)

        def stop(*_):
            app.running = False
            stopped.set()
        for sig in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
            signal.signal(sig, stop)
        settling = threading.Timer(SETTLE_AFTER, settle)
        settling.daemon = True
        settling.start()
        cleanup.callback(settling.cancel)
        app.run()
    update_page.hand_over(app, sys.argv[1:] if argv is None else argv)
    if isinstance(getattr(app, "restart_for", None), str):
        restart(argv)
    return 0


def restart(argv=None):
    """A newer copy was installed over this one (the installer run again): start it in place of this process, as
    Quartermaster does for itself, but as Lite. Only returns when that fails."""
    args = [sys.executable, "-m", "qmlite"] + list(sys.argv[1:] if argv is None else argv)
    try:
        os.chdir(os.path.dirname(os.path.dirname(os.path.abspath(qmlite.__file__))))
        os.execv(sys.executable, args)
    except OSError:
        pass


if __name__ == "__main__":
    raise SystemExit(main())
