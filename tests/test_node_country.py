"""The Biscuit and JCMK node modes keep the Wi-Fi country, and their list of cores can be tapped."""

import os
from pathlib import Path
import subprocess
import sys
import threading
import time

import pytest

from qmradio import country, node
from qmradio.client import Unavailable

US = {"country": "US", "country_set": True}


class Linux:
    """Stands in for the scan service and for the kernel."""

    def __init__(self, now):
        self.now, self.asked, self.opened, self.closed = now, [], 0, 0

    def __call__(self):
        self.opened += 1
        return self

    def request(self, command, code):
        self.asked.append((command, code))
        self.now = code

    def close(self):
        self.closed += 1


class Link:
    def __init__(self, order=None):
        self.running, self.order = True, order if order is not None else []
        self.connect = self.helper

    def helper(self):
        self.order.append("helper")
        return "client", "ready", ""


@pytest.fixture
def linux(monkeypatch):
    made = Linux("CN")
    monkeypatch.setattr(country.nl80211, "country", lambda link: link.now)
    return made


def until(check, seconds=3):
    end = time.monotonic() + seconds
    while not check() and time.monotonic() < end:
        time.sleep(.005)
    return check()


def attached(linux, link, cfg=US, every=.01):
    made = node.NodeCountry(cfg, connect=linux, netlink=linux)
    made.EVERY = every
    made.attach(link)
    return made


def test_the_country_is_there_before_the_node_looks_for_an_adapter(linux):
    link = Link()
    link.helper, seen = None, []
    link.connect = lambda: seen.append(linux.now) or ("client", "ready", "")
    attached(linux, link)
    assert link.connect() == ("client", "ready", "")
    assert seen == ["US"]
    link.running = False


def test_linux_changing_it_while_a_node_runs_is_put_right(linux):
    link = Link()
    attached(linux, link)
    link.connect()
    linux.now = "CN"
    assert until(lambda: linux.now == "US" and len(linux.asked) == 2)
    link.running = False
    assert until(lambda: not [t for t in threading.enumerate() if t.name == "node-country"])
    linux.now = "CN"
    time.sleep(.05)
    assert linux.now == "CN" and linux.opened == linux.closed


def test_a_new_run_ends_the_watch_of_the_one_before(linux):
    link = Link()
    attached(linux, link)
    for _ in range(3):
        link.connect()
    assert until(lambda: len([t for t in threading.enumerate() if t.name == "node-country"]) == 1)
    link.running = False


def test_a_node_starts_without_the_scan_service(linux):
    def missing():
        raise Unavailable(2, "The scan service is not installed.")
    link = Link()
    made = node.NodeCountry(US, connect=missing, netlink=linux)
    made.attach(link)
    assert link.connect()[1] == "ready"
    link.running = False
    made.run.set()


APPS = """
import sys
from pathlib import Path
from quartermaster.nodes import biscuit, jcmk
from quartermaster.ui import jcmk_screen
from quartermaster.ui.jcmk_screen import JcmkNode
from quartermaster.ui.keys import Key
from qmlite.touch import Gestures

def check(app):
    said = []
    app.toast = lambda text, *a, **k: said.append(text)
    for link in (app.biscuit, app.jcmk):
        assert link.connect.__qualname__.startswith("NodeCountry.attach"), link.connect
    cores = ["24:0a:c4:00:00:%02x" % n for n in range(16)]
    shown = jcmk_screen.VISIBLE
    app.push(JcmkNode())
    app.jcmk.state, app.jcmk.live = jcmk.PAIRING, {"cores": [[a, -50 - i] for i, a in enumerate(cores)]}
    paired = []
    app.jcmk.pair = lambda core: paired.append(core) or True

    def rows():
        app.compose()
        app.compose()
        return [(b, app.lite.bindings[n][1]) for b, n in app.lite.targets
                if n in app.lite.bindings and app.lite.bindings[n][0] == "chosen"]

    def tap(box):
        x, y = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2
        g = Gestures(lambda: app.lite.targets, lambda: app.lite.scroll)
        g.feed("down", x, y, 0)
        for key in app.lite.translate(g.feed("up", x, y, .1), app):
            app.screen.handle(key, app)

    assert [a for _, a in rows()] == cores[:shown]
    tap(rows()[2][0])
    assert paired == [cores[2]] and app.cfg["jcmk_core"] == cores[2], paired
    app.screen.chosen = cores[15]
    assert [a for _, a in rows()] == cores[-shown:]
    app.jcmk.live = {"cores": []}
    assert rows() == []
    before = app.cfg.get("country")
    app.change("country", "DE")
    assert app.cfg.get("country") == before and "6 GHz node" in said[-1], said
    app.start_wardrive()
    assert not app.wardriving
    words = app.lite.state_words(app, app.drive.status() if app.drive else {}) if hasattr(app.lite, "state_words") else app.lite.state_pill(app)
    assert "NODE" in words[0]
    app.jcmk.state = biscuit.OFF
    app.shutdown()
"""
LITE = """
import qmlite; qmlite.use_vendored()
sys.path.insert(0, str(qmlite.VENDOR / "tools"))
import render_screens as qm
from qmlite.app import LiteApp
from quartermaster.alerts import tones
tones.find_player = lambda: None
qm.App = LiteApp
check(qm.build(Path(ROOM)))
"""
TYPIX = """
sys.path.insert(0, "tools")
from render_typix import build
check(build(Path(ROOM)))
"""


@pytest.mark.parametrize("start", [LITE, TYPIX], ids=["lite", "typix"])
def test_a_core_is_picked_by_touch_and_the_country_waits_for_the_node(start, tmp_path):
    """Each app in a process of its own: both of them fit the same core to their screen."""
    first = "import qmlite; qmlite.use_vendored()\n" if start is LITE else "import qtypix; qtypix.use_vendored()\n"
    done = subprocess.run([sys.executable, "-c", first + APPS + start.replace("ROOM", repr(str(tmp_path)))],
                          cwd=Path(__file__).resolve().parents[1], capture_output=True, text=True, timeout=120,
                          env=dict(os.environ, SDL_VIDEODRIVER="dummy", SDL_AUDIODRIVER="dummy", PYTHONPATH="."))
    assert done.returncode == 0, done.stderr[-3000:]
