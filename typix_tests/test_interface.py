from pathlib import Path
import sys

import pytest
from quartermaster.ui.keys import Key
from quartermaster.ui.screens.dialogs import Confirm, Picker, TextInput
from quartermaster.ui.screens.radio_assignments import RadioAssignments
from qmlite.touch import Gestures
from qtypix.render import Standby
from qtypix.settings import TypixSettings, ShortcutSettings

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from render_typix import build


@pytest.fixture
def app(tmp_path):
    app = build(tmp_path)
    yield app
    app.shutdown()


def tap(app, box):
    x, y = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2
    gesture = Gestures(lambda: app.lite.targets, lambda: app.lite.scroll)
    gesture.feed("down", x, y, 0)
    for key in app.lite.translate(gesture.feed("up", x, y, 0.1), app):
        app.screen.handle(key, app)


def test_typix_pin_and_platform_are_independent(app):
    import quartermaster
    assert quartermaster.__version__ == "1.5.12"
    assert "Quartermaster-Typix" in quartermaster.__file__
    assert not app.cardputer and not app.waveshare and app.square is None
    assert app.cfg["ble_source"] == "auto"
    assert app.player.cardputer is False


@pytest.mark.parametrize("letter,name", [("W", "Wardrive"), ("R", "Recon"), ("L", "Logs"), ("A", "Radio"),
                                         ("H", "Hardware"), ("S", "Settings"), ("T", "Stats"), ("N", "Node")])
def test_home_tiles_open_the_displayed_workspace(app, letter, name):
    app.home()
    image = app.compose()
    box = next(box for box, key in app.lite.targets if key == letter)
    assert box in image.info["control_regions"]
    tap(app, box)
    assert app.lite.section(app) == name


def test_home_keyboard_grid_matches_four_columns(app):
    app.home()
    app.compose()
    for name, index in (("RIGHT", 1), ("DOWN", 5), ("LEFT", 4), ("UP", 0), ("RIGHT", 1)):
        for key in app.lite.translate([Key(name)], app):
            app.screen.handle(key, app)
        assert app.screen.index == index
    for key in app.lite.translate([Key("ENTER")], app):
        app.screen.handle(key, app)
    assert app.lite.section(app) == "Recon"


def test_idle_home_animations_stop_under_notices_and_collection(app, monkeypatch):
    app.home()
    frame = app.compose()
    assert "idle_dial" in frame.info
    assert len(frame.info["idle_symbols"]) == 8
    app.toast("Saved settings")
    assert "idle_dial" not in app.compose().info
    app.toast_until = 0
    app.cfg.update(ble=False, adsb=False, lora=False, power_guard=False)
    app.start_wardrive(ask=False)
    app.home()
    frame = app.compose()
    assert "idle_dial" not in frame.info and "idle_symbols" not in frame.info
    # The entire live session panel returns to the running wardrive, not a new drive.
    drive = app.drive
    tap(app, (20, 94, 1004, 310))
    assert app.lite.section(app) == "Wardrive" and app.drive is drive
    app.stop_wardrive()
    app.home()
    monkeypatch.setattr(type(app), "recon_running", property(lambda app: True))
    assert "idle_dial" not in app.compose().info
    monkeypatch.setattr(type(app), "recon_running", property(lambda app: False))
    monkeypatch.setattr(app, "flashing", lambda: True)
    assert "idle_dial" not in app.compose().info


def test_idle_animation_absent_on_settings_and_dialogs(app):
    app.navigate("Settings")
    assert "idle_dial" not in app.compose().info
    app.home()
    app.push(Confirm("Test", "Confirm this action", "Apply", lambda: None))
    assert "idle_dial" not in app.compose().info


@pytest.mark.parametrize("place", ["top", "bottom"])
def test_hover_cannot_overpaint_a_home_notice(app, place):
    app.home()
    app.cfg["alert_place"] = place
    app.toast("Settings saved")
    frame = app.compose()
    notice = tuple(next(box for box, key in app.lite.targets if key == "NOTICE"))
    assert notice in frame.info["control_regions"]
    for box in frame.info["control_regions"]:
        if box != notice:
            assert box[2] < notice[0] or box[0] > notice[2] or box[3] < notice[1] or box[1] > notice[3]


def test_keyboard_focus_cannot_overpaint_a_home_notice(app):
    app.home()
    app.cfg["alert_place"] = "bottom"
    app.toast("Settings saved")
    before = app.compose()
    notice = tuple(next(box for box, key in app.lite.targets if key == "NOTICE"))
    app.lite.focus.index = next(i for i, (_, key) in enumerate(app.lite.targets) if key == "S")
    after = app.compose()
    assert before.crop(notice).tobytes() == after.crop(notice).tobytes()


def test_shortcut_opens_wardrive_without_starting_it(app):
    assert list(app.lite.translate([Key("F1")], app)) == []
    assert isinstance(app.screen, Standby)
    assert app.drive is None
    assert list(app.lite.translate([Key("F4")], app)) == []
    assert isinstance(app.screen, TypixSettings)


def test_settings_hides_gpio_but_preserves_latest_radio_controls(app):
    app.navigate("Settings")
    names = {item[0] for item in app.screen.items}
    assert {"radio_assignments", "wifi_channel_priority", "lora", "typix_shortcuts"} <= names
    assert not names & {"scout_status", "scout_scan_band", "gps_power", "top_port", "top_usb", "top_board", "pi_hat"}


def test_confirmation_tap_calls_only_its_action(app):
    called = []
    screen = Confirm("Test", "Confirm this action", "Apply", lambda: called.append("apply"))
    app.push(screen)
    app.compose()
    # The right-hand native confirmation button, after the form's exact transform.
    choices = [box for box, key in app.lite.targets if box[1] > 550 and box[0] > 600]
    assert len(choices) == 1
    tap(app, choices[0])
    assert called == ["apply"]
    assert app.screen is not screen


def test_typing_keeps_letters_and_editing_keys(app):
    field = TextInput("Input", lambda value: None, initial="abc")
    app.push(field)
    for key in app.lite.translate([Key("F", "f"), Key("LEFT"), Key("DELETE"), Key("X", "x")], app):
        field.handle(key, app)
    assert field.value == "abcx"
    list(app.lite.translate([Key("F4")], app))
    assert app.screen is field


def test_touch_settings_shortcuts_and_assignment(app):
    app.navigate("Settings")
    app.compose()
    target = next(box for box, name in app.lite.targets
                  if name in app.lite.bindings and app.lite.bindings[name][1] == 1)
    tap(app, target)
    assert isinstance(app.screen, ShortcutSettings)
    app.compose()
    target = next(box for box, name in app.lite.targets if box[0] == 218 and box[1] == 180)
    tap(app, target)
    assert isinstance(app.screen, Picker)
    app.screen.index = next(i for i, option in enumerate(app.screen.options) if option[0] == "Stats")
    app.screen.handle(Key("ENTER"), app)
    assert app.shortcuts.bindings["F13"] == "Stats"


def test_radio_assignment_uses_core_lock_during_collection(app):
    app.hw.adapters[0] = dict(app.hw.adapters[0], radio_id="wifi:" + "1" * 32)
    app.navigate("Hardware")
    app.compose()
    target = next(box for box, name in app.lite.targets if box[0] == 218 and box[1] == 176)
    tap(app, target)
    assert isinstance(app.screen, Picker)
    assert any(choice[0] == "auto" for choice in app.screen.options)
    app.home()
    app.start_wardrive(ask=False)
    app.navigate("Hardware")
    app.compose()
    target = next(box for box, name in app.lite.targets if box[0] == 218 and box[1] == 176)
    before = dict(app.cfg.get("radio_assignments", {}))
    tap(app, target)
    assert not isinstance(app.screen, Picker)
    assert "Stop scanning" in app.toast_text
    assert app.cfg.get("radio_assignments", {}) == before


def test_radio_assignments_have_direct_touch_rows(app):
    app.push(RadioAssignments())
    frame = app.compose()
    assert frame.size == (1024, 768)
    assert any(name in app.lite.bindings for _, name in app.lite.targets)


def test_touch_scroll_does_not_activate_settings(app):
    app.navigate("Settings")
    app.compose()
    before = dict(app.cfg)
    gestures = Gestures(lambda: app.lite.targets, lambda: app.lite.scroll)
    gestures.feed("down", 400, 500, 0)
    keys = gestures.feed("move", 400, 200, 0.2) + gestures.feed("up", 400, 200, 0.3)
    for key in app.lite.translate(keys, app):
        app.screen.handle(key, app)
    assert app.screen.top > 0
    assert app.cfg == before


def test_stale_touch_callback_cannot_act_on_successor(app):
    app.navigate("Settings")
    app.compose()
    old = next(name for _, name in app.lite.targets if name.startswith("TAP_"))
    app.push(Confirm("New page", "Test", "Apply", lambda: pytest.fail("stale input")))
    assert list(app.lite.translate([Key(old)], app)) == []


def test_usb_node_rows_are_touchable(app, tmp_path):
    from render_typix import samples
    from quartermaster.ui.screens.nodes import Nodes
    samples.plug_in_nodes(app, tmp_path)
    app.home()
    app.push(Nodes())
    app.compose()
    assert any(name in app.lite.bindings for _, name in app.lite.targets)
    assert len(app.lite.bindings) == min(len(app.screen.rows(app)), app.screen.VISIBLE)


def test_sidebar_keeps_the_parent_section_on_nested_pages(app):
    from PIL import ImageColor
    from quartermaster.ui.gfx import GOLD
    from quartermaster.ui.screens.nodes import Nodes
    from qtypix.render import NAV
    for name in ("Node", "Settings", "Hardware", "Logs", "Stats", "Radio", "Recon", "Wardrive"):
        app.navigate(name)
        if name == "Node":
            app.push(Nodes())
        elif name == "Settings":
            app.push(ShortcutSettings())
        elif name == "Hardware":
            app.push(RadioAssignments())
        image = app.compose()
        expected = ImageColor.getrgb(GOLD) if isinstance(GOLD, str) else GOLD
        assert image.getpixel((100, 97 + NAV.index(name) * 62))[:3] == expected
    app.home()
    assert app.lite.section(app) == "Home"


def test_device_health_preview_reaches_player(app, monkeypatch):
    from qtypix.settings import DeviceHealth
    previews = []
    monkeypatch.setattr(app, "preview", previews.append)
    screen = DeviceHealth()
    app.push(screen)
    app.compose()
    assert screen.handle(Key("P"), app)
    assert len(previews) == 1


@pytest.fixture
def drawn(monkeypatch):
    from quartermaster.ui.gfx import Canvas
    rows, original = [], Canvas.put

    def record(canvas, xy, text, face, fill=None, anchor="la", **kwargs):
        rows.append((str(text), fill, xy))
        return original(canvas, xy, text, face, fill, anchor, **kwargs)
    monkeypatch.setattr(Canvas, "put", record)
    return rows


@pytest.mark.parametrize("fix,source,fragment", [
    ({"valid": False, "source": "none"}, "auto", "No GPS found"),
    ({"valid": False, "source": "none"}, "off", "GPS is off in Settings"),
    ({"valid": False, "source": "/dev/ttyUSB0", "satellites": 4}, "auto", "4 satellites in view"),
    ({"valid": True, "source": "/dev/ttyUSB0", "hdop": 9.0}, "auto", "fix too weak"),
    ({"valid": True, "source": "/dev/ttyUSB0", "age_seconds": 60.0}, "auto", "fix too old"),
])
def test_waiting_screen_explains_zero_rows_without_bypassing_gps(app, drawn, fix, source, fragment):
    from tests.fakes import FIX
    app.cfg.update(ble=False, adsb=False, lora=False, power_guard=False, log_without_fix="off",
                   gps_max_hdop=5.0, gps_source=source)
    app.hw.gps_ports = []
    app.gps.fix = dict(FIX, **fix)
    assert app.start_wardrive(ask=False)
    app.compose()
    text = "\n".join(row[0] for row in drawn)
    assert fragment in text
    assert "RECORDING WAITS FOR GPS" in text
    status = app.drive.status()
    assert status["waiting_for_fix"] and status["rows"] == status["wifi"] == 0
    assert app.drive.log_path is None


def test_typix_start_fix_loss_recovery_and_saved_three_band_rows(app, drawn):
    import csv
    from tests.fakes import FIX, networks
    app.cfg.update(ble=False, adsb=False, lora=False, power_guard=False, log_without_fix="off", log_rows="track")
    app.gps.fix = {"valid": False, "source": "/dev/ttyUSB0"}
    app.navigate("Wardrive")
    app.compose()
    # Use the real touch Start action, then feed the real core collection sink.
    tap(app, (242, 503, 980, 577))
    assert app.wardriving and app.drive.status()["rows"] == 0
    app.gps.fix = dict(FIX)
    seen = networks(3)
    for net, frequency, channel, band in zip(seen, (2412, 5180, 5975), (1, 36, 5), ("2.4", "5", "6")):
        net.update(frequency=frequency, channel=channel, band=band, rssi=-45)
    app.drive._wifi_sink(seen, app.drive.adapters[0])
    state = app.drive.status()
    assert not state["waiting_for_fix"] and state["rows"] == 3
    assert state["bands"] == {"2.4": 1, "5": 1, "6": 1}
    app.compose()
    from quartermaster.ui.gfx import BAND_COLOR
    for band, color in BAND_COLOR.items():
        assert any(text == band and ink == color and xy[1] >= 480 for text, ink, xy in drawn)
    app.gps.fix = {"valid": False, "source": "/dev/ttyUSB0"}
    app.drive._wifi_sink([dict(seen[0], bssid="02:00:00:00:ff:01")], app.drive.adapters[0])
    drawn.clear()
    app.compose()
    assert app.drive.status()["rows"] == 3
    assert "GPS PAUSED" in [row[0] for row in drawn]
    app.gps.fix = dict(FIX)
    app.drive._wifi_sink([dict(seen[0], bssid="02:00:00:00:ff:02")], app.drive.adapters[0])
    assert app.drive.status()["rows"] == 4
    drive = app.drive
    app.stop_wardrive()
    with drive.log_path.open(newline="", encoding="utf-8") as file:
        file.readline()
        saved = list(csv.DictReader(file))
    assert len(saved) == 4
    assert {row["MAC"] for row in saved} == {net["bssid"].lower() for net in seen} | {"02:00:00:00:ff:02"}


def test_wardrive_page_can_render_after_collection_stops(app):
    app.cfg.update(ble=False, adsb=False, lora=False)
    assert app.start_wardrive(ask=False)
    app.drive.stop()
    assert not app.wardriving
    assert app.compose().size == (1024, 768)
    app.drive = None
    assert app.compose().size == (1024, 768)
