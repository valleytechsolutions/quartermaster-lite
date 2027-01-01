#!/usr/bin/env python3
"""Write the scan service's two systemd units for one product. The dedicated image runs this file itself."""
import argparse
from pathlib import Path

TEMPLATES = Path(__file__).resolve().parents[1] / "packaging/scan"


def units(name, title, lib, user):
    for suffix in ("socket", "service"):
        text = (TEMPLATES / ("scan." + suffix)).read_text()
        for key, value in (("NAME", name), ("TITLE", title), ("LIB", lib), ("USER", user)):
            text = text.replace("@%s@" % key, value)
        yield "%s-scan.%s" % (name, suffix), text


def write(folder, name, title, lib, user):
    folder.mkdir(parents=True, exist_ok=True)
    for filename, text in units(name, title, lib, user):
        path = folder / filename
        path.write_text(text, newline="\n")
        path.chmod(0o644)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for option in ("folder", "name", "title", "lib", "user"):
        parser.add_argument("--" + option, required=True)
    options = parser.parse_args()
    write(Path(options.folder), options.name, options.title, options.lib, options.user)
