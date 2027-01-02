"""The same report on the TypixDeck's wide screen."""

from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from render_typix import build, samples  # noqa: E402
import sample_drive  # noqa: E402
from qmlite.touch import Gestures  # noqa: E402
from qmreport import screens as pages  # noqa: E402
from quartermaster.aircraft import adsb  # noqa: E402
from quartermaster.lora import mesh  # noqa: E402


@pytest.fixture
def app(tmp_path):
    pages._kept.clear()
    app = build(tmp_path)
    app.drive_log = sample_drive.write(tmp_path, samples.NOW - 3600)
    app.stale()
    app.home()
    yield app
    app.shutdown()


def tap(app, box):
    x, y = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2
    gesture = Gestures(lambda: app.lite.targets, lambda: app.lite.scroll)
    gesture.feed("down", x, y, 0)
    for key in app.lite.translate(gesture.feed("up", x, y, .1), app):
        app.screen.handle(key, app)
    app.compose()


def test_a_tap_on_a_log_opens_its_report_and_every_page(app):
    app.open("Logs")
    app.compose()
    assert app.lite.section(app) == "Logs"
    tap(app, next(box for box, _ in app.lite.targets if box[0] > 200 and box[2] - box[0] > 500))
    screen = app.screen
    assert isinstance(screen, pages.LogReport)
    sample_drive.read(app)
    app.compose()
    assert screen.report["wifi"] == 640 and app.lite.section(app) == "Logs"
    for i, tab in enumerate(pages.DRIVE_TABS):
        bar = sorted(box for box, _ in app.lite.targets if box[0] > 200 and 80 < box[1] and box[3] < 150)
        tap(app, bar[i])
        assert screen.tab == tab


@pytest.mark.parametrize("module,count", [(adsb, 6), (mesh, 5)])
def test_aircraft_and_mesh_reports(app, module, count):
    path = module.file_for(app.drive_log)
    app.push(pages.LogReport(next(entry for entry in app.log_files() if str(entry["path"]) == str(path))))
    sample_drive.read(app)
    assert len(app.screen.report["items"]) == count
    for tab in pages.LIST_TABS:
        app.screen.choose(tab=tab)
        app.compose()
        assert app.lite.section(app) == "Logs"
