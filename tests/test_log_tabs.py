"""Logs: aircraft and LoRa logs on their own tab, with what each holds and where it was heard."""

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
from qmreport import held, pages  # noqa: E402
from quartermaster.aircraft import adsb  # noqa: E402
from quartermaster.alerts import tones  # noqa: E402
from quartermaster.lora import mesh  # noqa: E402

START = samples.NOW - 7200


@pytest.fixture
def app(tmp_path, monkeypatch):
    monkeypatch.setattr(tones, "find_player", lambda: None)
    monkeypatch.setattr(samples, "App", LiteApp)
    held._known.clear()
    app = samples.build(tmp_path)
    app.scan_country, app.scan_problem = "US", ""
    app.apply_country = lambda say=False: None
    for path in list(app.logs_dir.glob("quartermaster_*")):
        path.unlink()
    app.drive_log = sample_drive.write(tmp_path, START)
    app.listened = sample_drive.write(tmp_path, START + 3600, networks=5, bluetooth=0)
    app.listened.unlink()               # what the Aircraft and LoRa screens save, without a wardrive
    app.stale()
    app.home()
    yield app
    app.shutdown()


def wait_for(app, entry):
    for _ in range(100):
        if held.look(app, entry) is not None:
            return held.look(app, entry)
        time.sleep(.02)
    raise AssertionError("never read")


@pytest.mark.parametrize("kind,module,count,placed", [("aircraft", adsb, 6, 5), ("mesh", mesh, 5, 3)])
def test_a_row_says_what_was_heard_and_where(app, kind, module, count, placed):
    app.open("Logs")
    app.screen.__init__(kind)
    files = app.screen.files(app)
    assert [entry["path"] for entry in files] == [Path(module.file_for(app.listened)), Path(module.file_for(app.drive_log))]
    driven = held.wardrives(app.log_files())
    app.compose()
    for entry, source in zip(files, ("Listening", "Wardrive")):
        found = wait_for(app, entry)
        assert found["count"] == count and found["placed"] == placed
        words = held.words(app, entry, driven)
        assert words.startswith("%d %s" % (count, "aircraft" if kind == "aircraft" else "nodes")) and source in words
        assert source not in held.words(app, entry, driven, full=False)
    app.compose()


def test_a_missing_table_is_not_an_error(app, tmp_path):
    assert held.read(tmp_path / "quartermaster_20270101-000000.aircraft.json.gz") == {}
    entry = next(entry for entry in app.log_files() if entry.get("mesh"))
    Path(mesh.summary_path(entry["path"])).unlink()
    assert wait_for(app, entry) == {}
    assert held.words(app, entry, set()) == "LoRa nodes  ·  Listening"


def test_drawing_never_reads_the_disk(app, monkeypatch):
    import threading
    seen = []
    read = held.read
    monkeypatch.setattr(held, "read", lambda path: seen.append(threading.current_thread().name) or read(path))
    app.open("Logs")
    app.screen.__init__("aircraft")
    app.compose()
    for entry in app.screen.files(app):
        wait_for(app, entry)
    app.compose()
    assert seen == ["log-tables"] * 2


def test_upload_all_takes_the_logs_of_the_tab(app, monkeypatch):
    asked = []
    monkeypatch.setattr(app, "upload_now", lambda names=None, **kind: asked.append(names))
    app.open("Logs")
    app.screen.__init__("aircraft")
    pages.upload_listed(app, app.screen.files(app))
    assert sorted(asked[0]) == sorted(Path(adsb.file_for(path)).name for path in (app.drive_log, app.listened))
    pages.upload_listed(app, [])
    assert len(asked) == 1


def test_an_empty_tab_says_how_to_fill_it(app):
    for path in app.logs_dir.glob("quartermaster_*"):
        path.unlink()
    app.stale()
    app.open("Logs")
    for kind in ("aircraft", "mesh"):
        app.screen.__init__(kind)
        app.compose()
    assert "Radio" in pages.EMPTY["aircraft"][1] and "Radio" in pages.EMPTY["mesh"][1]
