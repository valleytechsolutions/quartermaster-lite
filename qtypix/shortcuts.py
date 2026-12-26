"""Six configurable application shortcuts, stored separately from collection settings."""

import json
import os
from pathlib import Path
import tempfile

KEYS = tuple("F%d" % n for n in range(13, 19))
SYMBOLS = ("Square", "Triangle", "Cross", "Circle", "Clover", "Diamond")
ACTIONS = ("Home", "Wardrive", "Logs", "Stats", "Settings", "Hardware", "Radio", "Node", "Recon", "None")
DEFAULTS = dict(zip(KEYS, ("Wardrive", "Logs", "Stats", "Settings", "Hardware", "Home")))


class Shortcuts:
    def __init__(self, path):
        self.path = Path(path)
        self.bindings = dict(DEFAULTS)
        self.fallback = True
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                bindings = data.get("bindings", {})
                if isinstance(bindings, dict):
                    self.bindings.update({k: v for k, v in bindings.items() if k in KEYS and v in ACTIONS})
                self.fallback = data.get("function_keys", True) is not False
        except (OSError, ValueError):
            pass

    def save(self):
        self.path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        fd, name = tempfile.mkstemp(prefix=".shortcuts-", dir=self.path.parent)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as stream:
                json.dump({"version": 1, "bindings": self.bindings, "function_keys": self.fallback}, stream, indent=2)
                stream.write("\n")
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(name, self.path)
        finally:
            if os.path.exists(name):
                os.unlink(name)

    def action(self, key, *, text_mode=False, modal=False):
        # Never navigate away from a password, confirmation or held-key repeat.
        if text_mode or modal or key.repeat:
            return None
        name = key.name
        if self.fallback and name in tuple("F%d" % n for n in range(1, 7)):
            name = "F%d" % (int(name[1:]) + 12)
        result = self.bindings.get(name)
        return result if result != "None" else None
