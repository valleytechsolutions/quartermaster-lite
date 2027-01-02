"""The report a tap on a log opens: what it counts, and every way through its pages."""

import json
from pathlib import Path
import sys
import time

import pytest

ROOT = Path(__file__).resolve().parents[1]
import qmlite  # noqa: E402

sys.path[:0] = [str(qmlite.VENDOR / "tools"), str(ROOT / "tools")]
import render_screens as samples  # noqa: E402
import sample_drive  # noqa: E402
from qmlite.app import LiteApp  # noqa: E402
from qmlite.touch import Gestures  # noqa: E402
from qmreport import reading, screens as pages  # noqa: E402
from quartermaster.aircraft import adsb  # noqa: E402
from quartermaster.alerts import tones  # noqa: E402
from quartermaster.lora import mesh  # noqa: E402
from quartermaster.modes import report  # noqa: E402
from quartermaster.ui import screens  # noqa: E402
from quartermaster.ui.keys import Key  # noqa: E402

START = samples.NOW - 3600


@pytest.fixture
def app(tmp_path, monkeypatch):
    monkeypatch.setattr(tones, "find_player", lambda: None)
    monkeypatch.setattr(samples, "App", LiteApp)
    pages._kept.clear()
    app = samples.build(tmp_path)
    app.scan_country, app.scan_problem = "US", ""
    app.apply_country = lambda say=False: None
    app.drive_log = sample_drive.write(tmp_path, START)
    app.stale()
    app.home()
    yield app
    app.shutdown()


def press(app, *names):
    for name in names:
        for key in app.lite.translate([Key(name)], app):
            app.screen.handle(key, app)
    app.compose()


def tap(app, box):
    x, y = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2
    gesture = Gestures(lambda: app.lite.targets, lambda: app.lite.scroll)
    gesture.feed("down", x, y, 0)
    for key in app.lite.translate(gesture.feed("up", x, y, .1), app):
        app.screen.handle(key, app)
    app.compose()


def targets(app, top, bottom):
    """What can be tapped between two heights, left to right."""
    return sorted((box for box, _ in app.lite.targets if top <= box[1] and box[3] <= bottom), key=lambda box: (box[1], box[0]))


def open_log(app, path):
    """Open one log the way a person does: Logs, then its row."""
    app.home()
    app.open("Logs")
    app.compose()
    app.screen.index = next(i for i, entry in enumerate(app.log_files()) if str(entry["path"]) == str(path))
    press(app, "ENTER")
    sample_drive.read(app)
    app.compose()
    return app.screen


def test_the_report_keeps_quartermasters_numbers(tmp_path):
    path = sample_drive.write(tmp_path, START)
    found, core = reading.drive([path], tmp_path / "recon"), report.analyze([path])
    more = found.pop("more")
    assert found == core
    assert len(more["wifi"]) == core["wifi"] == 640 and len(more["bluetooth"]) == core["bluetooth"] == 210
    for band in report.BANDS:
        assert sum(more["channels"][band].values()) == core["bands"][band]
    assert sum(sum(pair) for pair in more["minutes"].values()) == 850
    assert sum(spot[2] for line in more["route"] for spot in line) == 850
    length = sum(reading.distance_m(a[:2], b[:2]) for line in more["route"] for a, b in zip(line, line[1:]))
    assert length == pytest.approx(core["distance_m"], rel=.01)
    assert more["names"][0][1] == max(count for _, count in more["names"])
    assert more["companions"]["aircraft"][1] == 6 and more["companions"]["mesh"][1] == 5


def test_alerts_come_from_this_drive_only(tmp_path):
    path = sample_drive.write(tmp_path, START)
    source = next((tmp_path / "recon").glob("drive_*.jsonl"))
    first = json.loads(source.read_text().splitlines()[0])
    with open(source, "a") as out:
        out.write("not json\n[]\n")
        out.write(json.dumps(dict(first, rssi_dbm=-41, time=first["time"] + 5)) + "\n")         # again, nearer
        out.write(json.dumps(dict(first, address="AA", time=first["time"] + 90000)) + "\n")     # another day
        out.write(json.dumps(dict(first, address="BB", ignored=True)) + "\n")
    found = reading.drive([path], tmp_path / "recon")["more"]["alerts"]
    assert [item["alert"] for item in found] == [True, True, True, False]
    assert next(item for item in found if item["category"] == "flock")["rssi"] == -41
    assert reading.drive([path], tmp_path / "nowhere")["more"]["alerts"] == []


def test_damaged_rows_do_not_stop_it(tmp_path):
    path = sample_drive.write(tmp_path, START, networks=40, bluetooth=0)
    with open(path, "a", encoding="utf-8") as out:
        out.write("half a ro\nB8:27:EB:00:00:01,x,[ESS],nonsense,1,2412,strong,a,b,c,d,,,WIFI\n")
    found = reading.drive([path])
    assert found["wifi"] == len(found["more"]["wifi"]) == 40 and found["skipped"] >= 1


def test_no_position_and_an_empty_log(tmp_path):
    path = sample_drive.write(tmp_path, START, networks=0, bluetooth=0)
    found = reading.drive([path], tmp_path / "recon")
    assert found["more"]["wifi"] == [] and found["more"]["route"] == []


def test_a_tap_on_a_log_opens_its_report(app):
    app.open("Logs")
    app.compose()
    rows = [box for box, name in app.lite.targets if name.startswith("TAP_")]
    tap(app, rows[0])
    assert isinstance(app.screen, pages.LogReport) and app.screen.tab == "Overview"
    sample_drive.read(app)
    assert app.screen.report["wifi"] == 640


def test_every_page_by_touch_and_by_keys(app):
    screen = open_log(app, app.drive_log)
    for i, tab in enumerate(pages.DRIVE_TABS):
        bar = targets(app, 70, 130)[:len(pages.DRIVE_TABS)]
        tap(app, bar[i])
        assert screen.tab == tab
    press(app, "RIGHT")
    assert screen.tab == "Overview"
    press(app, "LEFT")
    assert screen.tab == "Log"
    press(app, "ESC")
    assert isinstance(app.screen, screens.Logs)


def test_networks_scroll_to_their_end_and_sort(app):
    screen = open_log(app, app.drive_log)
    screen.choose(tab="Networks")
    press(app, "DOWN")
    assert screen.top == 1
    for _ in range(200):
        press(app, "PAGEDOWN")
    assert screen.top == screen.scrollable == 640 - screen.VISIBLE
    press(app, "S")
    assert screen.sort == "Weakest security" and screen.top == 0
    assert screen.devices()[0][reading.SECURITY] == "OPEN"
    press(app, "V")
    assert screen.view == "Bluetooth" and screen.sort == "Strongest" and len(screen.devices()) == 210
    levels = [device[reading.RSSI] for device in screen.devices()]
    assert levels == sorted(levels, reverse=True)
    press(app, "V")
    assert screen.view == "Names" and screen.devices() == screen.report["more"]["names"]


@pytest.mark.parametrize("module,title,count", [(adsb, "Aircraft report", 6), (mesh, "Mesh report", 5)])
def test_aircraft_and_mesh_logs_have_a_report(app, module, title, count):
    screen = open_log(app, module.file_for(app.drive_log))
    assert screen.title == title and len(screen.report["items"]) == count
    for tab in pages.LIST_TABS:
        screen.choose(tab=tab)
        app.compose()


def test_a_drive_leads_to_what_else_it_saved(app):
    screen = open_log(app, app.drive_log)
    screen.open_companion(app, "aircraft")
    sample_drive.read(app)
    assert app.screen.title == "Aircraft report" and len(app.screen.report["items"]) == 6
    press(app, "ESC")
    assert app.screen is screen


def test_it_waits_for_a_running_scan(app, monkeypatch):
    entry = next(entry for entry in app.log_files() if str(entry["path"]) == str(app.drive_log))
    monkeypatch.setattr(type(app), "wardriving", property(lambda self: True))
    screen = pages.LogReport(entry)
    assert screen.notice(app)[0] in ("The scan comes first", "Still recording") and screen.reader is None
    monkeypatch.undo()


def test_a_missing_file_is_said_and_not_raised(app):
    entry = next(entry for entry in app.log_files() if str(entry["path"]) == str(app.drive_log))
    Path(app.drive_log).unlink()
    app.push(pages.LogReport(dict(entry)))
    app.compose()
    assert app.screen.notice(app)[0] == "This log could not be read"


def test_only_two_reports_stay_in_memory(app):
    for number in range(3):
        open_log(app, sample_drive.write(app.root, START - 86400 * (number + 1), networks=20, bluetooth=5, seed=number))
        app.stale()
    assert len(pages._kept) == pages.KEEP


def test_the_end_of_a_drive_offers_the_report(app):
    app.start_wardrive(ask=False)
    app.step(0)
    app.stop_wardrive()
    app.compose()
    assert isinstance(app.screen, pages.Saved)
    if app.screen.saved:
        press(app, "R")
        assert isinstance(app.screen, pages.LogReport)


def test_uploading_and_deleting_still_work_from_the_log_page(app):
    screen = open_log(app, app.drive_log)
    screen.choose(tab="Log")
    app.compose()
    assert {"U", "D"} <= {hint[0] for hint in screen.hints(app)}
    press(app, "D")
    assert app.screen is not screen                 # it asks first
    assert Path(app.drive_log).exists()


def test_a_page_is_drawn_quickly(app):
    screen = open_log(app, app.drive_log)
    for tab in pages.DRIVE_TABS:
        screen.choose(tab=tab)
        app.compose()
        start = time.perf_counter()
        for _ in range(3):
            app.dirty = True
            app.compose()
        assert (time.perf_counter() - start) / 3 < .25, tab


def test_a_map_with_only_alerts_can_be_tapped(app):
    page = open_log(app, app.drive_log)
    page.report = dict(page.report, more=dict(page.report["more"], route=[]))
    page.choose(tab="Drive")
    app.compose()
    area, name = next((box, name) for box, name in app.lite.targets if name.startswith("SPOT_"))
    app.lite.callbacks[name]((area[0] + area[2]) // 2, (area[1] + area[3]) // 2)
    assert app.screen is page and "no place" in app.toast_text


def test_logs_leads_to_the_system_clock(tmp_path, monkeypatch):
    from quartermaster.ui.screens.system_clock import SystemClock
    monkeypatch.setattr(tones, "find_player", lambda: None)
    monkeypatch.setattr(samples, "App", LiteApp)
    display = samples.Display()
    display.profile = "lite"                # as the real display says, unlike the samples' own
    app = samples.build(tmp_path, display)
    app.open("Logs")
    press(app, "I")
    assert isinstance(app.screen, SystemClock)
    app.shutdown()
