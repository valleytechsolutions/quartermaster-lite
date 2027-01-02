"""The report a tap on a log opens, and the way to it from the end of a drive.

LogReport is Quartermaster's own log page with the report in front of it: its keys for uploading, deleting and the
performance page do what they always did. pages.py draws it.
"""

import os
from pathlib import Path
import threading
import time

from quartermaster.logbook import drives
from quartermaster.modes import report
from quartermaster.system import faults
from quartermaster.ui import screens
from quartermaster.ui.gfx import AMBER, GOLD
from quartermaster.ui.report_text import finding_text
from quartermaster.ui.screens.logs import entry_active
from quartermaster.ui.screens.report import stamp

from qmreport import reading

KEEP = 2                # a report keeps every network of its drive, so only the last ones stay in memory
_kept = {}
DRIVE_TABS = ("Overview", "Security", "Signal", "Drive", "Alerts", "Networks", "Log")
LIST_TABS = ("Overview", "Map", "List", "Log")
SORTS = ("Strongest", "Weakest security", "Name", "Newest")
VIEWS = ("Wi-Fi", "Bluetooth", "Names")


class LogReport(screens.LogDetail):
    refresh = 2.0

    def __init__(self, entry):
        super().__init__(entry)
        self.title = "Report" if self.wardrive else "Aircraft report" if entry.get("aircraft") else \
            "Mesh report" if entry.get("mesh") else "Local recording"
        self.tabs = DRIVE_TABS if self.wardrive else ("Log",) if entry.get("local") else LIST_TABS
        self.tab, self.view, self.sort = self.tabs[0], VIEWS[0], SORTS[0]
        self.report, self.reader, self.failed, self.lines = None, None, "", ()
        self.scrollable = 0            # how far the page on screen scrolls, which its painter knows
        self.pictures = {}             # finished drawings of this report, such as its map
        self._listed = None

    # Reading, away from the screen thread
    def notice(self, app):
        """(title, detail, color) to show in place of the report, or None once it is there."""
        if self.report is not None:
            return None
        if self.failed:
            return "This log could not be read", self.failed, AMBER
        if entry_active(app, self.entry):
            return "Still recording", "The report is ready after the wardrive stops.", AMBER
        if self.reader is None:
            if app.wardriving or app.recon_running:
                return ("The scan comes first", "The report is read when no %s is running, so that nothing slows it."
                        % ("wardrive" if app.wardriving else "Recon"), AMBER)
            paths = [part["path"] for part in drives.parts(self.entry)]
            try:
                key = tuple(stamp(path) for path in paths)
            except OSError as exc:
                self.failed = exc.strerror or str(exc)
                return "This log could not be read", self.failed, AMBER
            if key in _kept:
                self.show(_kept[key])
                return None
            self.reader = threading.Thread(target=self.read, args=(app, paths, key), daemon=True, name="log-report")
            self.reader.start()
        return "Reading the log…", "Counting what was found.", GOLD

    def read(self, app, paths, key):
        try:
            os.setpriority(os.PRIO_PROCESS, threading.get_native_id(), 10)
        except (AttributeError, OSError):
            pass
        found, failed = None, ""
        try:
            if self.entry.get("aircraft"):
                found = reading.sky(paths[0])
            elif self.entry.get("mesh"):
                found = reading.nodes(paths[0])
            else:
                found = reading.drive(paths, app.root / "recon",
                                      lambda: self.gone or app.wardriving or app.recon_running)
        except report.Cancelled:
            pass
        except OSError as exc:
            failed = exc.strerror or str(exc)
        except Exception:
            faults.note("Wardrive report")
            failed = "Something in it is not as expected. See the error log in Settings."
        app.call_soon(lambda: self.done(app, key, found, failed))

    def done(self, app, key, found, failed):
        self.reader, self.failed = None, failed
        if found is not None:
            while len(_kept) >= KEEP:
                del _kept[next(iter(_kept))]
            _kept[key] = found
            self.show(found)
        app.dirty = True

    def show(self, found):
        self.report = found
        if "more" in found:
            self.lines = [(level, finding_text(text)) for level, text in report.findings(found)] + \
                reading.extra_findings(found)

    def devices(self):
        """What the Networks page lists, in the chosen order. Sorted once for each choice."""
        choice = self.view, self.sort
        if self._listed is None or self._listed[0] != choice:
            more, r = self.report["more"], reading
            if self.view == "Names":
                rows = more["names"]
            else:
                rows = list(more["wifi" if self.view == "Wi-Fi" else "bluetooth"])
                rows.sort(key={
                    "Strongest": lambda d: -d[r.RSSI],
                    "Weakest security": lambda d: (report.SECURITY_SCORE.get(d[r.SECURITY], 999), -d[r.RSSI]),
                    "Name": lambda d: (not d[r.NAME], d[r.NAME].lower(), d[r.MAC]),
                    "Newest": lambda d: -(d[r.FIRST] or 0)}[self.sort])
            self._listed = choice, rows
        return self._listed[1]

    def weak(self):
        """The networks with no password or broken encryption, worst and strongest first."""
        if "weak" not in self.report["more"]:
            self.report["more"]["weak"] = sorted(
                (d for d in self.report["more"]["wifi"] if d[reading.SECURITY] in reading.WEAK),
                key=lambda d: (report.SECURITY_SCORE[d[reading.SECURITY]], -d[reading.RSSI]))
        return self.report["more"]["weak"]

    # Keys
    def choose(self, **values):
        """A tab, a list or an order. Each starts at its top."""
        for name, value in values.items():
            setattr(self, name, value)
        self.top = self.index = 0

    def sorts(self):
        return SORTS if self.view == "Wi-Fi" else tuple(sort for sort in SORTS if sort != "Weakest security")

    def next_sort(self):
        sorts = self.sorts()
        self.choose(sort=sorts[(sorts.index(self.sort) + 1) % len(sorts)] if self.sort in sorts else sorts[0])

    def next_view(self):
        self.look(VIEWS[(VIEWS.index(self.view) + 1) % len(VIEWS)])

    def look(self, view):
        self.choose(view=view)
        if self.sort not in self.sorts():
            self.sort = SORTS[0]

    def hints(self, app):
        pages = [("Z/C", "page")] if len(self.tabs) > 1 else []
        lists = [("V", "Next list"), ("S", "Change order")] if self.tab == "Networks" and self.report is not None else []
        return pages + lists + [hint for hint in super().hints(app) if hint[0] != "R"]

    def handle(self, key, app):
        if key.name in ("LEFT", "RIGHT"):
            step = -1 if key.name == "LEFT" else 1
            self.choose(tab=self.tabs[(self.tabs.index(self.tab) + step) % len(self.tabs)])
        elif key.name in ("UP", "DOWN", "PAGEUP", "PAGEDOWN"):
            step = {"UP": -1, "DOWN": 1, "PAGEUP": -self.VISIBLE, "PAGEDOWN": self.VISIBLE}[key.name]
            self.top = self.index = max(0, min(self.scrollable, self.top + step))
        elif key == "R" and self.tabs[0] != "Log":
            self.choose(tab=self.tabs[0])
        elif key == "S" and self.tab == "Networks":
            self.next_sort()
        elif key == "V" and self.tab == "Networks":
            self.next_view()
        else:
            return super().handle(key, app)
        return True

    def open_companion(self, app, kind):
        """The aircraft or mesh log the same drive saved."""
        path = self.report["more"]["companions"][kind][0]
        entry = next((entry for entry in app.log_files(refresh=True) if entry["path"] == path), None)
        if entry is not None:
            app.push(LogReport(entry))


class Saved(screens.Summary):
    """The end of a drive, one step away from its report."""

    def entry(self, app):
        name = Path(self.saved).name if self.saved else ""
        return next((entry for entry in app.log_files() if name in drives.names(entry)), None) if name else None

    def hints(self, app):
        return ([("R", "Report")] if self.saved else []) + super().hints(app)

    def handle(self, key, app):
        if key == "R" and self.saved:
            app.stale()
            entry = self.entry(app)
            if entry is not None:
                app.push(LogReport(entry))
            return True
        return super().handle(key, app)


class ReportApp:
    """Mixed into an app in front of Quartermaster's: its log and summary pages become the ones above."""

    def push(self, screen):
        if type(screen) is screens.LogDetail:
            screen = LogReport(screen.entry)
        elif type(screen) is screens.Summary:
            screen = Saved(screen.s)
        return super().push(screen)


NATIVE = (LogReport, Saved, screens.Logs)


def clock_of(epoch):
    return time.strftime("%H:%M", time.localtime(epoch)) if epoch else "–"


def span(found):
    """When a drive was, in a few words."""
    if not found["started"]:
        return "Unknown time"
    return time.strftime("%b %d  %H:%M", time.localtime(found["started"])) + " – " + clock_of(found["ended"])
