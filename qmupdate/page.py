"""The Updates page of both apps, the button that leads there, and what each app needs to open it."""

import os
import re
import threading

from quartermaster.ui.gfx import AMBER, GOLD, GREEN, MUTED, TEXT
from quartermaster.ui.screens.base import Screen
from qmupdate import client, releases

ROW = ("check_updates", "Check for updates", None,
       "Finds a newer version and installs it when you say so. Drives, settings and keys stay.")
WATCH = ("update_watch", "Look for updates", [("auto", "By itself"), ("ask", "When I ask")],
         "By itself: asks GitHub for the newest version after the start and twice a day. It never installs by itself.")
FIRST_LOOK, NEXT_LOOK, TRY_AGAIN = 20, 12 * 3600, 600      # seconds
KEEP = "It closes, updates and opens again. Drives, settings and keys stay."


def highlights(notes, most=6):
    """The first points of a release's notes as plain lines. Installing is this page's own job, so that part is left out."""
    found = []
    for line in notes.splitlines():
        heading = re.match(r"#+\s*(.*)", line)
        if heading and re.match(r"install|update|not tested|validation|checks", heading.group(1), re.I):
            break
        point = re.match(r"\s*[-*]\s+(.*)", line)
        if point and len(found) < most:
            text = re.sub(r"!?\[([^\]]*)\]\([^)]*\)", r"\1", point.group(1))
            found.append("".join(c for c in text.replace("**", "").replace("`", "") if c.isprintable()))
    return found


class Updates(Screen):
    title = "UPDATES"

    def hints(self, app):
        return [("OK", "Install" if app.release_state == "ready" else "Check again"), ("Esc", "Back")]

    def render(self, c, app):
        pass      # both apps paint it themselves

    def press(self, app):
        if app.release_state == "ready":
            app.start_update()
        else:
            app.find_update()

    def handle(self, key, app):
        if key == "ENTER":
            if not key.repeat:
                self.press(app)
            return True
        return super().handle(key, app)


def value(app, key):
    """What Settings shows beside the two rows of this page."""
    return "v" + app.release if key == ROW[0] else dict(WATCH[2])[app.cfg.get(key, "auto")]


def remember(cfg, config):
    """The core's settings file keeps this choice once it has a default. Its reader only knows its own."""
    config.DEFAULTS.setdefault(WATCH[0], "auto")
    saved = config._read(config.PATH)
    if saved is False:
        saved = config._read(config._backup(config.PATH))
    cfg[WATCH[0]] = "ask" if (saved or {}).get(WATCH[0]) == "ask" else "auto"


class UpdateApp:
    """Mixed into an app that was installed from its package."""

    package, release = None, "0"
    release_state = ""            # "", "busy", "latest", "ready", "blocked" or "failed"
    release_words = ""
    release_offer = None
    release_current = ""
    release_news = ""            # a newer version than this one, as people read it
    update_to = None             # set when the run ends to install it
    _news_told = ""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.cfg.setdefault(WATCH[0], "auto")

    def booted(self):
        super().booted()
        said = client.result()
        if said:
            self.toast(said[1], GREEN if said[0] else AMBER, 8 if said[0] else 15)
        if self.package and os.environ.get("QM_UPDATE_SOCKET"):
            threading.Thread(target=self._watch_updates, daemon=True, name="update-watch").start()

    def _watch_updates(self, wait=None):
        """Look for a newer version now and then, without a word unless there is one."""
        wait = wait or threading.Event().wait
        pause = FIRST_LOOK
        while not wait(pause):
            pause = TRY_AGAIN
            if self.cfg.get(WATCH[0], "auto") != "auto" or self.release_state == "busy" or self.wardriving or \
                    self.recon_running:
                continue
            try:
                _, offer, _ = client.look(self.package, self.release)
            except Exception:            # offline on most drives, and never worth a word
                continue
            pause = NEXT_LOOK
            self.on_screen_thread(lambda offer=offer: self.news(offer))

    def news(self, offer):
        """A look found this, or nothing newer."""
        self.release_news = offer.shown if offer else ""
        self.dirty = True
        if offer and self._news_told != offer.version and not isinstance(self.screen, Updates):
            self._news_told = offer.version
            self.toast("Version %s is ready. Tap Update to install it." % offer.shown, GOLD, 12)

    def open_updates(self):
        if not isinstance(self.screen, Updates):
            self.push(Updates())
        self.find_update()

    def find_update(self):
        if self.release_state == "busy":
            return
        self.release_state, self.release_words, self.release_offer = "busy", "Asking GitHub…", None
        self.dirty = True

        def work():
            current, offer = self.release, None
            try:
                current, offer, why = client.look(self.package, self.release)
                state, words = ("blocked", why) if why else ("ready", KEEP) if offer else \
                    ("latest", "You have the newest version.")
            except releases.ReleaseError as exc:
                state, words = "failed", str(exc)
            except Exception as exc:          # nothing here may stop the app
                state, words = "failed", "Could not check: %s." % type(exc).__name__

            def finished():
                self.release_state, self.release_words, self.release_offer = state, words, offer
                self.release_current = current
                if state != "failed":
                    self.release_news = offer.shown if offer else ""
                self.dirty = True
            self.on_screen_thread(finished)
        threading.Thread(target=work, daemon=True, name="update-check").start()

    def update_waits(self):
        """What has to end before the app may close for an update, or ""."""
        for busy, what in ((self.wardriving, "Stop and save your wardrive first."),
                           (self.recon_running, "Stop Recon first."), (self.fox_running, "Stop the fox hunt first."),
                           (self.flashing(), "Wait for the firmware to finish."),
                           (self.biscuit.running or self.jcmk.running, "Stop the node mode first."),
                           (getattr(self.sticks, "holder", ""), "Stop what uses the USB stick first.")):
            if busy:
                return what
        return ""

    def start_update(self):
        waits = self.update_waits()
        if waits:
            self.toast(waits, AMBER, 5)
        elif self.release_state == "ready" and self.release_offer is not None:
            self.update_to = self.release_offer.version
            self.running = False


def hand_over(app, arguments):
    """For __main__, after everything is closed: continue as the update window when one was asked for."""
    if getattr(app, "update_to", None):
        client.hand_over(app.package, releases.shown(app.release_current or app.release), app.update_to, arguments)


def words(app, short=False):
    """What the button says: (words, whether a newer version waits)."""
    if app.release_news:
        return ("Update to " if not short else "Get ") + app.release_news, True
    return "Updates" if short else "Check for updates", False


def arrow(c, x, y, size, color):
    """Something comes down and stays: the picture on every update button. x, y is its middle."""
    half, wide = size / 2, max(2, round(size / 9))
    c.line((x, y - half, x, y + half * .35), fill=color, width=wide)
    c.line((x - half * .55, y - half * .2, x, y + half * .38, x + half * .55, y - half * .2), fill=color, width=wide)
    c.line((x - half * .9, y + half * .85, x + half * .9, y + half * .85), fill=color, width=wide)


def button(ui, c, app, box, face, short=False, version=True):
    """The way to the Updates page that stands on the screen itself. Gold when a newer version waits."""
    from qmlite import live
    x0, y0, x1, y1 = box
    label, waits = words(app, short)
    ink, middle = GOLD if waits else TEXT, (y0 + y1) / 2
    live.card(c, box, GOLD if waits else None, waits, radius=12)
    installed = "v" + releases.shown(app.release) if version and not waits else ""
    own = c.text_width(installed, ui.tiny) + 12 if installed else 0
    label = c.fit(label, x1 - x0 - 58 - own, face)
    whole = 30 + c.text_width(label, face) + own
    left = (x0 + x1 - whole) / 2
    arrow(c, left + 10, middle, 20, GOLD)
    c.put((left + 30, middle), label, face, ink, "lm")
    if installed:
        c.put((left + whole, middle), installed, ui.tiny, MUTED, "rm")
    if waits:
        live.dot(c, x1 - 12, y0 + 12, GOLD, 8, True)
    ui.callback(box, app.open_updates)


def paint(ui, c, app, screen, box):
    """The page inside `box`. `ui` is either app's renderer."""
    from qmlite import controls, live
    left, top, right, bottom = box
    offer, state = app.release_offer, app.release_state
    color = {"latest": GREEN, "ready": GOLD, "blocked": AMBER, "failed": AMBER}.get(state, MUTED)
    middle = (left + right) // 2
    for x0, x1, name, version, ink in ((left, middle - 8, "Installed", releases.shown(app.release_current or app.release), TEXT),
                                       (middle + 8, right, "Newest", offer.shown if offer else
                                        releases.shown(app.release_current) if state == "latest" else "–", color)):
        live.card(c, (x0, top, x1, top + 104), color if name == "Newest" and offer else None, radius=12)
        c.text((x0 + 22, top + 16), name, ui.tiny, MUTED)
        c.text((x0 + 22, top + 42), version, ui.title, ink)
    y = top + 122
    waits = app.update_waits() if state == "ready" else ""
    words = waits or app.release_words
    for line in c.wrap(words, right - left - 16, ui.small)[:3]:
        c.text((left + 8, y), line, ui.small, AMBER if waits else color if state != "ready" else TEXT)
        y += ui.small.size + 9
    ends = bottom - 78
    if offer:
        y += 10
        c.text((left + 8, y), "New in %s" % offer.shown, ui.small, GOLD)
        about = "%s · %.1f MB" % (offer.published, offer.size / 1e6)
        c.text((right - 8, y), about, ui.tiny, MUTED, anchor="ra")
        y += ui.small.size + 14
        for point in highlights(offer.notes):
            lines = c.wrap(point, right - left - 44, ui.tiny)[:3]
            step = ui.tiny.size + 6
            if y + len(lines) * step > ends - 8:
                break
            live.dot(c, left + 16, y + ui.tiny.size // 2 + 2, GOLD, 6)
            for line in lines:
                c.text((left + 34, y), line, ui.tiny, TEXT)
                y += step
            y += 7
    label = {"busy": "Checking…", "ready": "Install %s" % offer.shown if offer else ""}.get(state, "Check again")
    controls.button(ui, c, (left, bottom - 62, right, bottom), label, lambda: controls.send(screen, app, "ENTER"),
                    MUTED if state == "busy" or waits else GOLD)
