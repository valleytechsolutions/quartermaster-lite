"""History: one device in every log, and every device of one time and place."""

from pathlib import Path
import sqlite3
import sys
import threading
import time

import pytest

ROOT = Path(__file__).resolve().parents[1]
import qmlite  # noqa: E402

sys.path[:0] = [str(qmlite.VENDOR / "tools"), str(ROOT / "tools")]
import render_screens as samples  # noqa: E402
import sample_drive  # noqa: E402
from qmhistory import screens as pages, store  # noqa: E402
from qmlite.app import LiteApp  # noqa: E402
from qmlite.touch import Gestures  # noqa: E402
from qmreport import screens as reports  # noqa: E402
from quartermaster.alerts import tones  # noqa: E402
from quartermaster.logbook import wigle  # noqa: E402
from quartermaster.ui.keys import Key  # noqa: E402
from quartermaster.ui.screens.dialogs import Picker, TextInput  # noqa: E402

START = samples.NOW - 3600
MAC = "C0:11:22:33:44:01"


def write(root, epoch, rows):
    """A log of (seconds in, kind, mac, name, rssi, lat, lon)."""
    (root / "logs").mkdir(parents=True, exist_ok=True)
    path = wigle.new_log_path(root / "logs", epoch)
    writer = wigle.WigleWriter(path, "13")
    for second, kind, mac, name, rssi, lat, lon in rows:
        writer.write(kind, {"mac": mac, "name": name, "channel": 6, "frequency": 2437, "capabilities": "[WPA2-PSK-CCMP][ESS]"}, rssi,
                     {"valid": True, "latitude": lat, "longitude": lon, "altitude": 1.0, "hdop": .8, "age_seconds": 0}, epoch + second)
    writer.close()
    return path


@pytest.fixture
def kept(tmp_path):
    """Two days at the same corner, and one far away."""
    day = 86400
    paths = [write(tmp_path, START - 2 * day, [(0, "BLE", MAC, "AirPods Pro", -60, 40.0, -75.0), (20, "BLE", MAC, "AirPods Pro", -50, 40.0001, -75.0),
                                               (40, "WIFI", "B8:27:EB:00:00:02", "100% Cafe_1", -70, 40.0, -75.0),
                                               (2000, "BLE", MAC, "", -80, 40.02, -75.0)]),
             write(tmp_path, START - day, [(0, "BLE", MAC, "Kitchen pods", -65, 40.0, -75.0), (10, "BT", "C0:00:00:00:00:09", "Car", -71, 40.0, -75.0)]),
             write(tmp_path, START, [(0, "WIFI", "B8:27:EB:00:00:02", "100% Cafe_1", -66, 10.0, 179.9999)])]
    it = store.Store(tmp_path)
    assert it.refresh(paths) == []
    return it, paths


def macs(answer):
    return sorted(row["mac"] for row in answer["rows"])


def test_a_device_is_found_by_any_of_its_names_and_by_its_address(kept):
    it, _ = kept
    for text in ("airpods", "pro air", "kitchen", "c0:11:22", "C011-2233", MAC.lower()):
        assert macs(it.ask("find", text)) == [MAC], text
    assert macs(it.ask("find", "100%")) == macs(it.ask("find", "cafe_")) == ["B8:27:EB:00:00:02"]
    assert it.ask("find", "airpods kitchen")["rows"][0]["logs"] == 2
    assert it.ask("find", "nothing like it")["total"] == 0 and it.ask("find", "100_")["total"] == 0
    assert macs(it.ask("find", "", "wifi")) == ["B8:27:EB:00:00:02"] and it.ask("find", "", "bluetooth")["total"] == 2
    for sort in pages.SORTS:
        assert it.ask("find", "", "all", sort)["total"] == 3


def test_every_visit_says_when_where_and_which_log(kept):
    it, paths = kept
    found = it.ask("history", MAC.lower(), "bluetooth")
    visits = found["visits"]
    assert [visit["path"] for visit in visits] == [str(paths[1]), str(paths[0]), str(paths[0])]
    assert found["device"]["logs"] == 2 and found["device"]["times"] == 4 and found["device"]["rssi"] == -50
    near = visits[2]
    assert (near["first"], near["last"], near["rssi"], near["lat"]) == (START - 2 * 86400, START - 2 * 86400 + 20, -50, 40.0001)
    assert it.ask("history", "00:00:00:00:00:00") is None and it.ask("history", MAC, "wifi") is None


def test_a_time_and_place_lists_only_what_was_heard_then_and_there(kept):
    it, paths = kept
    day = START - 2 * 86400
    here = (40.0, -75.0, 100)
    answer = it.ask("around", day - 300, day + 300, here)
    assert macs(answer) == ["B8:27:EB:00:00:02", MAC] and answer["logs"] == 1
    assert all(row["log"]["path"] == str(paths[0]) for row in answer["rows"])
    assert macs(it.ask("around", day - 300, day + 300, here, "bluetooth")) == [MAC]
    # Either half may be left out, and the edges count.
    assert macs(it.ask("around", None, None, here)) == ["B8:27:EB:00:00:02", "C0:00:00:00:00:09", MAC]
    assert macs(it.ask("around", day + 2000, day + 2000)) == [MAC]
    assert it.ask("around", day + 21, day + 39, here)["total"] == 0
    # Across the date line.
    assert it.ask("around", None, None, (10.0, -179.9999, 100))["total"] == 1
    assert it.ask("around", None, None, (89.9999, 0.0, 100))["total"] == 0


def test_an_empty_time_points_to_the_closest_one_there(kept):
    it, _ = kept
    day = START - 86400
    assert it.ask("around", day - 4000, day - 3000, (40.0, -75.0, 100))["nearest"] == day
    assert it.ask("around", day - 4000, day - 3000)["nearest"] == day
    assert it.ask("around", day - 4000, day - 3000, (0.5, 0.5, 100))["nearest"] is None
    stays = it.ask("stays", (40.0, -75.0, 100))
    assert [(stay["first"], stay["devices"]) for stay in stays] == [(day, 2), (START - 2 * 86400, 2)]


def test_only_changed_logs_are_read_and_deleted_ones_are_forgotten(kept, monkeypatch):
    it, paths = kept
    read, before = [], store.rows
    monkeypatch.setattr(store, "rows", lambda path: read.append(path) or before(path))
    it.refresh(paths)
    assert read == []
    paths[1].unlink()
    it.refresh([paths[0], paths[2]])
    assert read == [] and it.ask("find", "car")["total"] == 0
    assert it.ask("history", MAC)["device"]["logs"] == 1
    with open(paths[0], "a") as out:
        out.write(before.__doc__ and "damaged,row\n")
    it.refresh([paths[0], paths[2]])
    assert read == [paths[0]] and it.ask("history", MAC)["device"]["times"] == 3


def test_the_closest_time_holds_the_chosen_kind(kept):
    it, _ = kept
    day = START - 86400
    assert it.ask("around", day - 4000, day - 3000, kind="all")["nearest"] == day
    assert it.ask("around", START - 4000, START - 3000, kind="wifi")["nearest"] == START
    assert it.ask("around", day - 4000, day - 3000, kind="wifi")["nearest"] == START - 2 * 86400 + 40
    assert it.ask("around", START + 3000, START + 4000, kind="bluetooth")["nearest"] == day + 10


def test_a_deleted_log_leaves_no_devices_behind_when_reading_is_stopped(kept):
    it, paths = kept
    paths.append(write(paths[0].parents[1], START + 9000, [(0, "BLE", "C0:00:00:00:00:10", "New", -60, 40.0, -75.0)]))
    with pytest.raises(store.Canceled):
        it.refresh([paths[0], *paths[2:]], lambda: True)
    assert it.ask("find", "")["total"] == it.ask("totals")["devices"] == 2
    assert it.ask("find", "car")["rows"] == []


def test_one_unreadable_log_does_not_keep_the_others_out(tmp_path, monkeypatch):
    paths, before = sample_drive.past(tmp_path, START, 3), store.rows

    def rows(path):
        if path == paths[0]:
            raise store.csv.Error("field larger than field limit (131072)")
        return before(path)
    monkeypatch.setattr(store, "rows", rows)
    it = store.Store(tmp_path)
    assert [name for name, _ in it.refresh(paths)] == [paths[0].name]
    assert it.ask("totals")["logs"] == 2


def test_an_answer_is_of_one_moment_while_a_log_is_taken_out(kept, monkeypatch):
    it, paths = kept
    inside = it._inside

    def and_then_it_is_deleted(*args):
        yield from list(inside(*args))
        it.refresh(paths[2:])
    monkeypatch.setattr(it, "_inside", and_then_it_is_deleted)
    day = START - 86400
    assert macs(it.ask("around", day, day + 60)) == ["C0:00:00:00:00:09", MAC]


def test_a_stopped_read_leaves_whole_logs_and_goes_on_later(tmp_path):
    paths = sample_drive.past(tmp_path, START)
    it, asked = store.Store(tmp_path), []
    with pytest.raises(store.Canceled):
        it.refresh(paths, lambda: asked.append(1) or len(asked) > 2)
    assert it.ask("totals")["logs"] == 2
    it.refresh(paths)
    assert it.ask("totals")["logs"] == 5


def test_a_damaged_copy_is_made_again(kept):
    it, paths = kept
    for end in ("-wal", "-shm"):
        Path(str(it.path) + end).unlink(missing_ok=True)
    it.path.write_bytes(b"not a database at all" * 400)
    it.refresh(paths)
    assert it.ask("find", "airpods")["total"] == 1


def test_rows_without_a_position_are_found_too(tmp_path):
    path = write(tmp_path, START, [(0, "BLE", MAC, "AirPods Pro", -60, 40.0, -75.0)])
    path.with_name(path.name.replace(".wigle.csv", ".nofix.csv")).write_text(
        "MAC,SSID,AuthMode,FirstSeen,Channel,Frequency,RSSI,Type\nC0:00:00:00:00:77,Lost,,%s,0,,-70,BLE\n" %
        time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime(START + 60)))
    it = store.Store(tmp_path)
    it.refresh([path])
    assert it.ask("find", "lost")["total"] == 1 and it.ask("around", START, START + 120)["total"] == 2
    assert it.ask("around", START, START + 120, (40.0, -75.0, 500))["total"] == 1


def test_times_as_people_type_them():
    now = time.mktime((2026, 12, 31, 12, 0, 0, 0, 0, -1))

    def local(*parts):
        return int(time.mktime((*parts, 0, 0, 0, -1)))
    for text, wanted in (("2026-12-30 18:22", local(2026, 12, 30, 18, 22)), ("Dec 30 6:22 pm", local(2026, 12, 30, 18, 22)),
                         ("12/30/2026 6:22PM", local(2026, 12, 30, 18, 22)), ("30 Dec, 18:22", local(2026, 12, 30, 18, 22)),
                         ("yesterday 18:22", local(2026, 12, 30, 18, 22)), ("18:22", local(2026, 12, 30, 18, 22)),
                         ("today 9 am", local(2026, 12, 31, 9, 0)), ("2026-12-30T18:22", local(2026, 12, 30, 18, 22)),
                         ("Feb 3 08:00", local(2026, 2, 3, 8, 0)), ("soon", None), ("25:99", None), ("", None)):
        assert store.read_time(text, now) == wanted, text
    january = time.mktime((2027, 1, 2, 12, 0, 0, 0, 0, -1))
    assert store.read_time("Dec 30 18:22", january) == local(2026, 12, 30, 18, 22)


def test_places_as_people_paste_them():
    for text, wanted in (("40.7128, -74.0060", (40.7128, -74.006)), ("40.7128 N 74.0060 W", (40.7128, -74.006)),
                         ("https://maps.example/@40.7128,-74.0060,15z", (40.7128, -74.006)), ("95, 10", None), ("here", None)):
        assert store.read_place(text) == wanted, text


# --- the pages ------------------------------------------------------------------------------------------------------

@pytest.fixture
def app(tmp_path, monkeypatch):
    monkeypatch.setattr(tones, "find_player", lambda: None)
    monkeypatch.setattr(samples, "App", LiteApp)
    reports._kept.clear()
    app = samples.build(tmp_path)
    app.scan_country, app.scan_problem = "US", ""
    app.apply_country = lambda say=False: None
    app.drive_log = sample_drive.write(tmp_path, START, networks=60, bluetooth=20)
    sample_drive.past(tmp_path, START)
    app.stale()
    app.home()
    yield app
    app.shutdown()


def press(app, *names):
    for name in names:
        for key in app.lite.translate([Key(name, name if len(name) == 1 else "")], app):
            app.screen.handle(key, app)
    app.compose()


def tap(app, x, y):
    gesture = Gestures(lambda: app.lite.targets, lambda: app.lite.scroll)
    gesture.feed("down", x, y, 0)
    for key in app.lite.translate(gesture.feed("up", x, y, .1), app):
        app.screen.handle(key, app)
    app.compose()


def type_in(app, text):
    assert isinstance(app.screen, TextInput)
    app.screen.value, app.screen.cursor, app.screen.anchor = "", 0, 0
    for letter in text:
        app.screen.handle(Key(letter.upper(), letter), app)
    press(app, "ENTER")


def test_from_logs_to_a_device_to_who_else_was_there(app):
    app.open("Logs")
    app.compose()
    tap(app, 300, 98)                       # the search field over the list
    page = app.screen
    assert isinstance(page, pages.History)
    sample_drive.settle(app)
    assert page.found["total"] == 92
    press(app, "S")
    type_in(app, "airpods")
    sample_drive.settle(app)
    assert [row["name"] for row in page.rows()] == ["Sample AirPods Pro"]
    press(app, "ENTER")
    sample_drive.settle(app)
    device = app.screen
    assert isinstance(device, pages.Device) and len(device.rows()) == 4
    tap(app, 200, 480)                      # a visit: it is chosen, and the page stays
    assert app.screen is device and device.index == 1
    wanted = device.visit()
    press(app, "ENTER")
    sample_drive.settle(app)
    others = app.screen
    assert isinstance(others, pages.History) and others.tab == pages.TABS[1]
    assert MAC in [row["mac"] for row in others.rows()] and len(others.rows()) > 1
    assert {row["log"]["path"] for row in others.rows()} == {wanted["path"]}
    press(app, "ESC", "L")
    assert isinstance(app.screen, reports.LogReport) and str(app.screen.entry["path"]) == wanted["path"]


def test_it_starts_at_the_end_of_the_last_drive(app):
    app.open_history(pages.TABS[1])
    sample_drive.settle(app)
    page = app.screen
    last = app.history.store.ask("totals")["last"]
    assert page.at == last // 60 * 60 and page.rows()
    at = page.at
    press(app, ",")
    assert page.at == at - 600
    press(app, "W")
    assert page.window == 15


def test_typed_times_and_places(app):
    app.open_history(pages.TABS[1])
    sample_drive.settle(app)
    page = app.screen
    page.type_time(app)
    type_in(app, "not a time")
    assert isinstance(app.screen, TextInput) and app.screen.value == "not a time"
    type_in(app, "2026-11-01 10:00")
    page.type_place(app)
    type_in(app, "40.02, -75.06")
    sample_drive.settle(app)
    assert page.found["total"] == 0
    page.choose(radius=5000)
    sample_drive.settle(app)
    assert page.found["nearest"] is not None
    press(app, "ENTER")                     # goes to the closest
    sample_drive.settle(app)
    assert page.rows()
    press(app, "P")
    assert isinstance(app.screen, Picker)
    press(app, "ENTER")                     # on the map
    sample_drive.settle(app)
    spot = app.screen
    assert isinstance(spot, pages.PlacePicker) and spot.found
    before = spot.center
    tap(app, 460, 300)
    assert spot.center[1] > before[1] and spot.center[0] > before[0]
    press(app, "ENTER")
    assert app.screen is page and page.place == spot.center


def test_the_times_i_was_here_lead_to_their_devices(app):
    there = sample_drive.spot(90, 1500)
    app.open_history(pages.TABS[1], place=(there["latitude"], there["longitude"]))
    sample_drive.settle(app)
    page = app.screen
    page.choose(view="Times")
    sample_drive.settle(app)
    assert len(page.rows()) == 6 and all(row["devices"] for row in page.rows())
    press(app, "DOWN", "ENTER")
    sample_drive.settle(app)
    assert page.view == "Devices" and page.log and page.rows()


def test_a_report_leads_to_history(app):
    entry = next(entry for entry in app.log_files() if entry["path"] == app.drive_log)
    app.push(reports.LogReport(entry))
    sample_drive.read(app)
    report = app.screen
    report.choose(tab="Networks", view="Bluetooth")
    app.compose()
    tap(app, 300, 210)
    sample_drive.settle(app)
    assert isinstance(app.screen, pages.Device) and app.screen.found["device"]["mac"] == report.devices()[0][0].upper()
    press(app, "ESC")
    report.choose(tab="Drive")
    app.compose()
    picture = next(picture for picture in report.pictures.values())
    (lat, lon), scale = picture.info["view"]
    point = report.report["more"]["route"][0][0]
    x = 360 + (point[1] - lon) * store.METERS * .766 / scale
    area = next(box for box, name in app.lite.targets if name.startswith("SPOT_"))
    tap(app, x, (area[1] + area[3]) / 2 - 8 - (point[0] - lat) * store.METERS / scale)
    sample_drive.settle(app)
    page = app.screen
    assert isinstance(page, pages.History) and page.log == (report.report["started"], report.report["ended"])
    assert abs(page.place[0] - point[0]) < .002 and abs(page.place[1] - point[1]) < .002


def test_a_scan_comes_first(app, monkeypatch):
    monkeypatch.setattr(type(app), "recon_running", True, raising=False)
    app.open_history()
    app.compose()
    assert app.history.reader is None
    monkeypatch.undo()
    sample_drive.settle(app)
    assert app.screen.found["total"] == 92


def test_a_full_card_is_said_plainly(app, monkeypatch):
    def full(*_, **__):
        raise sqlite3.OperationalError("database or disk is full")
    monkeypatch.setattr(app.history.store, "refresh", full)
    app.open_history()
    sample_drive.settle(app)
    assert app.history.problem and pages.History.rows(app.screen) == []


def test_no_logs_and_an_unknown_device(tmp_path, monkeypatch):
    monkeypatch.setattr(tones, "find_player", lambda: None)
    monkeypatch.setattr(samples, "App", LiteApp)
    app = samples.build(tmp_path)
    try:
        for tab in pages.TABS:
            app.open_history(tab)
            sample_drive.settle(app)
            assert app.screen.rows() == []
        app.open_device(MAC)
        sample_drive.settle(app)
        assert app.screen.found is None
        press(app, "ENTER", "L", "DOWN")
    finally:
        app.shutdown()


def test_a_late_answer_is_not_shown_for_another_question(app, monkeypatch):
    """The answer of the first tab, given after the change to the second, stopped the page."""
    app.open_history()
    sample_drive.settle(app)
    page, real, wait = app.screen, app.history.store.ask, threading.Event()
    monkeypatch.setattr(app.history.store, "ask", lambda question, *args, **options:
                        (question == "around" and wait.wait(10), real(question, *args, **options))[1])
    page.choose(tab=pages.TABS[0], text="a")
    app.compose()
    until = time.monotonic() + 10
    while not app.history.idle() and time.monotonic() < until:
        time.sleep(.005)
    page.choose(tab=pages.TABS[1])          # answered, but not given yet
    app.compose()
    app.step(0)
    assert page.found is None
    app.compose()
    wait.set()
    sample_drive.settle(app)
    assert "logs" in page.found


def test_the_same_search_is_done_again_after_a_page_without_a_question(app):
    app.open_history()
    sample_drive.settle(app)
    page = app.screen
    page.choose(tab=pages.TABS[0])
    sample_drive.settle(app)
    total = page.found["total"]
    page.choose(tab=pages.TABS[1], at=None, place=None, log=None)
    sample_drive.settle(app)
    page.choose(tab=pages.TABS[0])
    sample_drive.settle(app)
    assert page.found["total"] == total
