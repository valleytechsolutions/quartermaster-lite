"""History: find a device in every saved log, or list every device of one time and place. pages.py draws it."""

import math
import os
from pathlib import Path
import sqlite3
import threading
import time

from quartermaster.logbook import drives
from quartermaster.system import faults
from quartermaster.ui import screens
from quartermaster.ui.gfx import AMBER
from quartermaster.ui.screens.base import ListMixin, Screen
from quartermaster.ui.screens.dialogs import Picker, TextInput

from qmhistory import store

TABS = ("Find a device", "Time and place")
KINDS = ("all", "bluetooth", "wifi")
SORTS = ("Newest", "Most logs", "Strongest", "Name")
WINDOWS = (1, 5, 15, 60, 720)           # minutes each way
RADII = (25, 50, 100, 250, 500, 1000, 5000)     # meters


def day(epoch):
    """A date, with its year only when it is not this year's."""
    made = time.localtime(epoch)
    return time.strftime("%a %b %d" if made.tm_year == time.localtime().tm_year else "%b %d %Y", made)


def hour(epoch):
    return time.strftime("%H:%M", time.localtime(epoch))


def span(first, last, full=True):
    """"Sat Dec 30  14:05 – 14:09"."""
    if first is None:
        return "Time not recorded"
    words = day(first) + "  " + hour(first) if full else hour(first)
    if last - first < 60 and hour(first) == hour(last):
        return words
    return words + " – " + ("" if day(first) == day(last) else day(last) + "  ") + hour(last)


def log_words(log):
    """A log by the time in its name, as the Logs page lists it."""
    from quartermaster.ui.screens.logs import log_epoch
    name = Path(log["path"]).name
    started = log_epoch(name) or log.get("first")
    return "Log " + time.strftime("%b %d %H:%M", time.localtime(started)) if started else name


class Index:
    """Keeps the searchable copy up to date and answers questions, both away from the screen thread."""

    def __init__(self, app):
        self.app = app
        self.store = store.Store(app.root)
        self.reader, self.done_for, self.progress = None, None, (0, 0)
        self.problem, self.unread = "", []
        self.version = 0                    # goes up when answers may have changed
        self.closed = False
        self._lock = threading.Condition()
        self._asked, self._running, self._thread = {}, None, None
        self._latest = {}               # who asked: what cancels the last question, until its answer is given

    def busy(self):
        return self.app.wardriving or self.app.recon_running

    def update(self):
        """Read new logs, unless a scan runs: it comes first. Cheap to call on every frame."""
        if self.reader is not None or self.busy() or self.closed:
            return
        files = [part for entry in self.app.log_files() if not (entry.get("aircraft") or entry.get("mesh") or entry["active"])
                 for part in drives.parts(entry)]
        wanted = tuple((str(part["path"]), part["size"]) for part in files)
        if wanted == self.done_for:
            return
        self.progress = 0, 0
        self.reader = threading.Thread(target=self._read, args=(wanted,), daemon=True, name="history-reader")
        self.reader.start()

    def _read(self, wanted):
        try:
            os.setpriority(os.PRIO_PROCESS, threading.get_native_id(), 10)
        except (AttributeError, OSError):
            pass
        problem, unread, finished, shown = "", [], True, [time.monotonic()]

        def progress(done, total):
            self.progress = done, total
            if time.monotonic() - shown[0] > 2:         # what is read so far can already be searched
                shown[0] = time.monotonic()
                self.app.call_soon(self._changed)
        try:
            unread = self.store.refresh([Path(path) for path, _ in wanted], lambda: self.closed or self.busy(), progress)
        except store.Canceled:
            finished = False
        except (sqlite3.Error, OSError) as exc:
            problem = str(exc)
        except Exception:
            faults.note("History")
            problem = "Something in a log is not as expected. See the error log in Settings."

        def done():
            self.reader, self.problem, self.unread = None, problem, unread
            if finished:
                self.done_for = wanted
            self._changed()
        self.app.call_soon(done)

    def _changed(self):
        self.version += 1
        self.app.dirty = True

    def ask(self, who, done, question, *args, **options):
        """Answer on the screen thread with done(found, problem). A newer question of the same screen replaces an older one."""
        cancel = threading.Event()
        with self._lock:
            self._asked.pop(who, None)
            if who in self._latest:             # waiting, being worked out, or answered and not given yet
                self._latest[who].set()
            self._latest[who] = cancel
            self._asked[who] = cancel, done, question, args, options
            if self._thread is None:
                self._thread = threading.Thread(target=self._answer, daemon=True, name="history-search")
                self._thread.start()
            self._lock.notify()

    def _answer(self):
        while True:
            with self._lock:
                self._running = None
                while not self._asked and not self.closed:
                    self._lock.wait()
                if self.closed:
                    return
                who = next(iter(self._asked))
                cancel, done, question, args, options = self._asked.pop(who)
                self._running = who, cancel
            found, problem = None, ""
            try:
                found = self.store.ask(question, *args, cancelled=lambda: cancel.is_set() or self.closed, **options)
            except store.Canceled:
                continue
            except (sqlite3.Error, OSError) as exc:
                problem = str(exc)
            except Exception:
                faults.note("History search")
                problem = "The search failed. See the error log in Settings."

            def deliver(who=who, done=done, found=found, problem=problem, cancel=cancel):
                if not cancel.is_set():
                    self._latest.pop(who, None)
                    done(found, problem)
                    self.app.dirty = True
            self.app.call_soon(deliver)

    def idle(self):
        """Whether nothing is being read or asked. For tests and pictures."""
        with self._lock:
            return self.reader is None and not self._asked and self._running is None

    def close(self):
        with self._lock:
            self.closed = True
            if self._running:
                self._running[1].set()
            self._lock.notify()


class Asking(Screen, ListMixin):
    """A page whose list comes from a question. It asks again when the question or the logs change."""
    refresh = 1.0
    VISIBLE = 1                     # until it is drawn

    def __init__(self):
        self.index = self.top = 0
        self.scrollable = 0
        self.found, self.problem = None, ""
        self._for = None
        self.pictures = {}

    def question(self):
        raise NotImplementedError

    def look(self, app):
        """Ask what this page needs, once for each question. Called when it is drawn."""
        app.history.update()
        wanted = self.question()
        if (app.history.version, wanted) != self._for:
            if self._for is None or self._for[1] != wanted:
                self.found = None
            self._for = app.history.version, wanted
            name, args, options = wanted
            app.history.ask(self, self.answered, name, *args, **dict(options))

    def answered(self, found, problem):
        self.found, self.problem = found, problem
        self.pictures.clear()

    def rows(self):
        return self.found["rows"] if self.found else []

    def choose(self, **values):
        for name, value in values.items():
            setattr(self, name, value)
        self.index = self.top = 0


def open_log(app, log):
    """The report on a log, or a word on why there is none."""
    from qmreport.screens import LogReport
    name = Path(log["path"]).name
    entry = next((entry for entry in app.log_files(refresh=True) if name in drives.names(entry)), None)
    if entry is None:
        return app.toast("That log is not on this device any more", AMBER)
    app.push(LogReport(entry))


class History(Asking):
    title = "History"

    def __init__(self, tab=TABS[0], text="", at=None, place=None, log=None):
        super().__init__()
        self.tab, self.text, self.kind, self.sort = tab, text, "all", SORTS[0]
        self.at, self.place = at, place         # seconds since 1970; (lat, lon)
        self.log = log                          # (first, last) of one log in place of a time and a window
        self.window, self.radius = 5, 100
        self.view = "Devices"
        self.totals, self._totals_for = None, None
        self._begun = at is not None or place is not None or log is not None

    # What is asked
    def times(self):
        if self.log is not None:
            return self.log
        return None if self.at is None else (self.at - 60 * self.window, self.at + 60 * self.window)

    def area(self):
        return None if self.place is None else (*self.place, self.radius)

    def question(self):
        if self.tab == TABS[0]:
            return "find", (self.text, self.kind, self.sort), ()
        if self.view == "Times" and self.place is not None:
            return "stays", (self.area(),), ()
        return "around", (*(self.times() or (None, None)), self.area(), self.kind), ()

    def look(self, app):
        app.history.update()
        if self._totals_for != app.history.version:
            self._totals_for = app.history.version
            app.history.ask((self, "totals"), self.counted, "totals")
        if self.tab == TABS[0] or self._begun and (self.times() or self.place):
            super().look(app)
        else:
            self.found = self._for = None       # so the same question is asked again after this

    def counted(self, found, problem):
        self.totals, self.problem = found, problem
        latest = found and found["latest"]
        if latest and not self._begun:
            self._begun, self.at = True, latest["last"] // 60 * 60

    def rows(self):
        if self.view == "Times" and self.tab == TABS[1] and isinstance(self.found, list):
            return self.found
        return self.found["rows"] if isinstance(self.found, dict) else []

    # Choices
    def next(self, name, values):
        value = getattr(self, name)
        self.choose(**{name: values[(values.index(value) + 1) % len(values)]})

    def search(self, app):
        def typed(text):
            self.choose(tab=TABS[0], text=text)
        box = TextInput("Find a device", typed, self.text, hint="Part of a name or an address, such as AirPods, Pixel or A4:91:B1. "
                        "Every saved log is searched.", ok="Search")
        app.push(box)

    def set_time(self, at):
        self._begun = True
        self.choose(at=at, log=None, view="Devices")

    def step(self, way):
        """To the window before or after this one."""
        if self.log is not None:
            first, last = self.log
            self.set_time(first if way < 0 else last)
        elif self.at is not None:
            self.set_time(self.at + way * 120 * self.window)

    def pick_time(self, app):
        latest = self.totals and self.totals["latest"]
        options = [("type", "Type a date and time…", ""), ("log", "One of your logs…", "")]
        if latest:
            options.append(("last", "End of the last drive", time.strftime("%b %d %H:%M", time.localtime(latest["last"]))))
        if self.place is not None:
            options += [("stays", "The times I was at this place", ""), ("any", "Any time", "")]

        def chosen(choice):
            if choice == "type":
                self.type_time(app)
            elif choice == "log":
                app.history.ask((self, "logs"), lambda logs, problem: self.pick_log(app, logs or []), "logs")
            elif choice == "last":
                self.set_time(latest["last"] // 60 * 60)
            elif choice == "stays":
                self.choose(view="Times", at=None, log=None)
            else:
                self.choose(at=None, log=None, view="Devices")
        app.push(Picker("When", options, on_select=chosen))

    def type_time(self, app, text=None):
        def typed(text):
            at = store.read_time(text)
            if at is None:
                app.toast("That is not a date and time. Try 2026-12-30 18:22", AMBER, 5)
                return self.type_time(app, text)
            self.set_time(at)
        now = time.strftime("%Y-%m-%d %H:%M", time.localtime(self.at if self.at is not None else None))
        app.push(TextInput("Date and time", typed, now if text is None else text, ok="Show",
                           hint="Local time, such as 2026-12-30 18:22, Dec 30 6:22 pm, yesterday 18:22 or 18:22."))

    def pick_log(self, app, logs):
        if app.screen is not self:
            return
        if not logs:
            return app.toast("No saved log has a time yet", AMBER)
        spans = {log["id"]: (log["first"], log["last"]) for log in logs}

        def chosen(log):
            self._begun = True
            self.choose(log=spans[log], at=None, view="Devices")
        app.push(Picker("Which log", [(log["id"], span(log["first"], log["last"]), "") for log in logs], on_select=chosen))

    def pick_place(self, app):
        fix = app.gps.snapshot()
        here = (fix["latitude"], fix["longitude"]) if fix.get("valid") and fix.get("latitude") is not None else None
        options = [("map", "Pick it on the map", ""), ("here", "Where I am now", "" if here else "No GPS fix"),
                   ("type", "Type a latitude and longitude…", "")]
        if self.place is not None and (self.at is not None or self.log is not None):
            options.append(("any", "Anywhere", ""))

        def chosen(choice):
            if choice == "map":
                app.push(PlacePicker(self, here))
            elif choice == "here":
                if here is None:
                    return app.toast("There is no GPS fix yet", AMBER)
                self.set_place(here)
            elif choice == "type":
                self.type_place(app)
            else:
                self.choose(place=None, view="Devices")
        app.push(Picker("Where", options, on_select=chosen))

    def set_place(self, place):
        self._begun = True
        self.choose(place=place)

    def type_place(self, app, text=None):
        def typed(text):
            place = store.read_place(text)
            if place is None:
                app.toast("That is not a place. Try 40.7128, -74.0060", AMBER, 5)
                return self.type_place(app, text)
            self.set_place(place)
        now = "%.5f, %.5f" % self.place if self.place else ""
        app.push(TextInput("Latitude and longitude", typed, now if text is None else text, ok="Show",
                           hint="Such as 40.7128, -74.0060. A copied map link works too."))

    def open_row(self, app):
        rows = self.rows()
        if not rows:
            return
        row = rows[min(self.index, len(rows) - 1)]
        if self.tab == TABS[1] and self.view == "Times":
            self._begun = True
            return self.choose(log=(row["first"], row["last"]), at=None, view="Devices")
        when = row["first"] if self.tab == TABS[1] else None
        app.push(Device(row["mac"], "wifi" if row["kind"] == store.WIFI else "bluetooth", when))

    def go_nearest(self):
        nearest = self.found and self.found.get("nearest")
        if nearest is not None:
            self.set_time(nearest)

    # Keys
    def hints(self, app):
        if self.tab == TABS[0]:
            keys = [("S", "Search"), ("B", "Wi-Fi or Bluetooth"), ("O", "Change order")]
        else:
            keys = [("T", "Time"), ("P", "Place"), ("W", "Minutes around it"), ("R", "Distance around it"),
                    ("B", "Wi-Fi or Bluetooth"), ("S", "Find a device")]
        return [("OK", "Open")] * bool(self.rows()) + [("Z/C", "page")] + keys + [("Esc", "Back")]

    def handle(self, key, app):
        rows = self.rows()
        if self.move(key, len(rows), self.VISIBLE):
            return True
        if key.name in ("LEFT", "RIGHT"):
            self.choose(tab=TABS[1 - TABS.index(self.tab)])
        elif key == "ENTER":
            if rows:
                self.open_row(app)
            elif self.tab == TABS[0]:
                self.search(app)
            elif isinstance(self.found, dict) and self.found.get("nearest") is not None:
                self.go_nearest()
            else:
                self.pick_time(app)
        elif key == "S" or key.char == "/":
            self.search(app)
        elif key == "B":
            self.next("kind", KINDS)
        elif key == "O" and self.tab == TABS[0]:
            self.next("sort", SORTS)
        elif key == "T":
            self.choose(tab=TABS[1])
            self.pick_time(app)
        elif key == "P":
            self.choose(tab=TABS[1])
            self.pick_place(app)
        elif key == "W" and self.tab == TABS[1]:
            self.next("window", WINDOWS)
        elif key == "R" and self.tab == TABS[1]:
            self.next("radius", RADII)
        elif key.char in ("<", ",") and self.tab == TABS[1]:
            self.step(-1)
        elif key.char in (">", ".") and self.tab == TABS[1]:
            self.step(1)
        else:
            return super().handle(key, app)
        return True


class Device(Asking):
    """Every time and place one address was heard, in every log."""
    title = "Device"

    def __init__(self, mac, kind="all", when=None):
        super().__init__()
        self.mac, self.kind, self.when = mac, kind, when

    def question(self):
        return "history", (self.mac, self.kind), ()

    def answered(self, found, problem):
        chosen = self.visit()
        super().answered(found, problem)
        when = chosen["first"] if chosen else self.when
        if when is not None:
            # Opened from a time: start at the visit of that time. After an update, stay at the same one.
            self.index = next((i for i, visit in enumerate(self.rows())
                               if visit["first"] is not None and visit["first"] <= when <= visit["last"]), 0)
            self.top = max(0, self.index - 1)
        self.when = None

    def rows(self):
        return self.found["visits"] if self.found else []

    def visit(self):
        rows = self.rows()
        return rows[min(self.index, len(rows) - 1)] if rows else None

    def others(self, app):
        """Who else was there then."""
        visit = self.visit()
        if visit is None or visit["at"] is None and visit["lat"] is None:
            return app.toast("This log holds no time or place for it", AMBER)
        place = (visit["lat"], visit["lon"]) if visit["lat"] is not None else None
        app.push(History(TABS[1], at=visit["at"], place=place))

    def hints(self, app):
        return ([("OK", "Who else was here"), ("L", "Open the log")] if self.rows() else []) + [("Esc", "Back")]

    def handle(self, key, app):
        if self.move(key, len(self.rows()), self.VISIBLE):
            return True
        if key in ("ENTER", "W") and self.rows():
            self.others(app)
        elif key == "L" and self.rows():
            open_log(app, self.visit())
        else:
            return super().handle(key, app)
        return True


class PlacePicker(Asking):
    """The routes of every drive, to choose a place on. There are no streets: nothing is downloaded."""
    title = "Pick a place"

    def __init__(self, page, here=None):
        super().__init__()
        self.page, self.here = page, here
        self.center, self.scale = page.place, 2.0 if page.place else None      # meters in a pixel

    def question(self):
        return "tracks", (), ()

    def answered(self, found, problem):
        super().answered(found, problem)
        if self.center is None:
            newest = next((line for line in found or [] if line), None)
            self.center = self.here or (tuple(newest[-1][:2]) if newest else None)
            self.scale = 4.0

    def zoom(self, by):
        if self.scale:
            self.scale = max(.25, min(2000.0, self.scale * by))

    def shift(self, right, down):
        """Move the middle by pixels."""
        if self.center is not None:
            lat, lon = self.center
            self.center = at_pixel((lat, lon), self.scale, right, down)

    def use(self, app):
        if self.center is not None:
            app.pop()
            self.page.set_place(self.center)

    def hints(self, app):
        return [("OK", "Use this place"), ("+", "Zoom in"), ("-", "Zoom out"), ("Esc", "Back")]

    def handle(self, key, app):
        way = {"LEFT": (-60, 0), "RIGHT": (60, 0), "UP": (0, -60), "DOWN": (0, 60)}.get(key.name)
        if way:
            self.shift(*way)
        elif key == "ENTER":
            self.use(app)
        elif key.char in ("+", "=") or key == "I":
            self.zoom(.5)
        elif key.char in ("-", "_") or key == "O":
            self.zoom(2)
        else:
            return super().handle(key, app)
        return True


def at_pixel(center, scale, right, down):
    lat = max(-89.0, min(89.0, center[0] - down * scale / store.METERS))
    lon = center[1] + right * scale / (store.METERS * max(.01, math.cos(math.radians(center[0]))))
    return lat, (lon + 180) % 360 - 180


class HistoryApp:
    """Mixed into an app in front of Quartermaster's: the searchable copy of its logs, made the first time it is asked for."""
    _history = None

    @property
    def history(self):
        if self._history is None:
            self._history = Index(self)
        return self._history

    def open_history(self, *args, **options):
        self.push(History(*args, **options))

    def open_device(self, mac, kind="all", when=None):
        self.push(Device(mac, kind, when))

    def shutdown(self, *args, **options):
        if self._history is not None:
            self._history.close()
        return super().shutdown(*args, **options)

    def push(self, screen):
        if type(screen) is screens.Logs:
            screen = Logs(screen.kind)
        return super().push(screen)


class Logs(screens.Logs):
    """Quartermaster's log list, with one more key."""

    def hints(self, app):
        hints = super().hints(app)
        return hints[:-1] + [("H", "History")] + hints[-1:]

    def handle(self, key, app):
        if key == "H" or key.char == "/":
            app.open_history()
            return True
        return super().handle(key, app)


NATIVE = (History, Device, PlacePicker)
