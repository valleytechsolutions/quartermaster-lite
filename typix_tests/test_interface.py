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
    assert quartermaster.__version__ == "1.5.11"
    assert "Quartermaster-Typix" in quartermaster.__file__
    assert not app.cardputer and not app.waveshare and app.square is None
    assert app.cfg["ble_source"] == "auto"
    assert app.player.cardputer is False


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
