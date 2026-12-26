#!/usr/bin/env python3
"""Measure synthetic UI composition. This does not measure radio reception or throughput."""

import argparse
import json
from pathlib import Path
import statistics
import tempfile
import time

from render_typix import build


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    result = {"kind": "synthetic UI composition; not RF throughput", "screens": {}}
    with tempfile.TemporaryDirectory(prefix="typix-benchmark-") as directory:
        app = build(Path(directory))
        try:
            for name in ("Home", "Settings", "Hardware", "Wardrive", "Recording", "Recording home"):
                if name == "Recording":
                    app.start_wardrive(ask=False)
                else:
                    app.navigate("Home" if name == "Recording home" else name)
                app.compose()
                wall, cpu = [], []
                for _ in range(30):
                    at, used = time.perf_counter(), time.process_time()
                    app.compose()
                    wall.append((time.perf_counter() - at) * 1000)
                    cpu.append((time.process_time() - used) * 1000)
                result["screens"][name] = {"frames": 30, "collecting": app.wardriving, "median_wall_ms": statistics.median(wall),
                                           "median_cpu_ms": statistics.median(cpu), "max_wall_ms": max(wall)}
        finally:
            try:
                app.shutdown()
            finally:
                # The screenshot fixture injects a drive factory with a separate
                # name-history worker. Production shares the application's owner.
                # Stop requests are nonblocking there; settle this sample worker
                # before TemporaryDirectory removes the synthetic profile.
                if app.drive is not None and app.drive._own_wifi_names:
                    if not app.drive.wifi_names.close(timeout=5):
                        raise RuntimeError("Sample name-history worker did not finish")
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(result, indent=2) + "\n")


if __name__ == "__main__":
    main()
