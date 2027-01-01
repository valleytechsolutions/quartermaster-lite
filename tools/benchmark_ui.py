#!/usr/bin/env python3
"""Compare duplicate-frame composition with native-only rendering on identical sample state."""
import argparse
import json
from pathlib import Path
import statistics
import sys
import tempfile
import threading
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import qmlite
qmlite.use_vendored()
sys.path.insert(0, str(qmlite.VENDOR / "tools"))
import render_screens as sample
from qmlite.app import LiteApp
from quartermaster.ui.app import App
from quartermaster.alerts import tones


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path)
    parser.add_argument("--frames", type=int, default=30)
    args = parser.parse_args()
    sample.App = LiteApp
    tones.find_player = lambda: None
    results = {}
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        sample.old_logs(root)
        app = sample.build(root)
        try:
            for label, route in (("home", ()), ("settings", ("S",)), ("hardware", ("ESC", "H")),
                                 ("wardrive", ("ESC", "W"))):
                sample.press(app, *route)
                if label == "wardrive":
                    sample.heard(app)
                old = lambda: app.lite.render(app, App.compose(app), app.banners())
                new = app.compose
                old(); new()  # Warm fonts and artwork before measuring.
                measurements = {"previous_ms": [], "native_ms": []}
                for i in range(args.frames):
                    order = (("previous_ms", old), ("native_ms", new))
                    for name, render in order if i % 2 else reversed(order):
                        started = time.process_time()
                        render()
                        measurements[name].append((time.process_time() - started) * 1000)
                medians = {name: round(statistics.median(values), 3) for name, values in measurements.items()}
                medians["cpu_reduction_percent"] = round(100 * (1 - medians["native_ms"] / medians["previous_ms"]), 1)
                results[label] = medians
        finally:
            app.shutdown()
            for thread in threading.enumerate():     # the core still writes its name history for a moment
                if thread is not threading.current_thread():
                    thread.join(10)
    report = dict(kind="Synthetic UI process CPU; not a reception or physical hardware benchmark",
                  frames_per_path=args.frames, screens=results)
    text = json.dumps(report, indent=2)
    if args.out:
        args.out.write_text(text + "\n")
    print(text)


if __name__ == "__main__":
    main()
