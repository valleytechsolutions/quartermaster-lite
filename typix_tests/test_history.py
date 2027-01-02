"""History on the TypixDeck's wide screen."""

from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from render_typix import build, samples  # noqa: E402
import sample_drive  # noqa: E402
from qmhistory import screens as pages  # noqa: E402
from qmlite.touch import Gestures  # noqa: E402


@pytest.fixture
def app(tmp_path):
    app = build(tmp_path)
    sample_drive.write(tmp_path, samples.NOW - 3600, networks=60, bluetooth=20)
    sample_drive.past(tmp_path, samples.NOW - 3600)
    app.stale()
    app.home()
    yield app
    app.shutdown()


def tap(app, x, y):
    gesture = Gestures(lambda: app.lite.targets, lambda: app.lite.scroll)
    gesture.feed("down", x, y, 0)
    for key in app.lite.translate(gesture.feed("up", x, y, .1), app):
        app.screen.handle(key, app)
    app.compose()


def test_both_searches_by_touch(app):
    app.open("Logs")
    app.compose()
    tap(app, 600, 116)
    page = app.screen
    assert isinstance(page, pages.History) and app.lite.section(app) == "Logs"
    sample_drive.settle(app)
    page.choose(text="airpods")
    sample_drive.settle(app)
    tap(app, 500, 320)
    sample_drive.settle(app)
    assert isinstance(app.screen, pages.Device) and len(app.screen.rows()) == 4
    tap(app, 400, 715)
    sample_drive.settle(app)
    assert app.screen.tab == pages.TABS[1] and len(app.screen.rows()) > 1
    tap(app, 940, 210)
    assert app.screen.radius == 250


def test_everything_to_tap_is_inside_the_page(app):
    def inside():
        for box, _ in app.lite.targets:
            assert 0 <= box[0] < box[2] <= 1024 and 0 <= box[1] < box[3] <= 768, box
    seen = []
    sample_drive.history_tour(app, app.root, samples.NOW - 3600 - 9 * 93_600, lambda name: (app.compose(), inside(), seen.append(name)))
    assert len(seen) == 9
