"""Write the update service's two systemd units for one package. The dedicated image updates as a whole instead."""
from pathlib import Path

TEMPLATES = Path(__file__).resolve().parents[1] / "packaging/update"


def write(folder, name, title, package):
    folder.mkdir(parents=True, exist_ok=True)
    for suffix in ("socket", "service"):
        text = (TEMPLATES / ("update." + suffix)).read_text()
        for key, value in (("NAME", name), ("TITLE", title), ("LIB", "/usr/lib/" + package), ("PACKAGE", package)):
            text = text.replace("@%s@" % key, value)
        path = folder / ("%s-update.%s" % (name, suffix))
        path.write_text(text, newline="\n")
        path.chmod(0o644)
