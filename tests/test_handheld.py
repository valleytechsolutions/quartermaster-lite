"""Handheld-only UI and battery regressions. All input and data here are synthetic."""
import time
from types import SimpleNamespace

import pytest

import qmlite
from qmlite import appliance, display, touch, utilities
from qmlite.app import LiteApp
from quartermaster.ui import screens
from quartermaster.ui.keys import Key
from quartermaster.ui.screens.dialogs import Confirm, Picker, TextInput


@pytest.fixture
def panel(tmp_path, monkeypatch):
    monkeypatch.syspath_prepend(str(qmlite.VENDOR / "tools"))
    import render_screens as qm
    from quartermaster.alerts import tones
    monkeypatch.setattr(tones, "find_player", lambda: None)
    monkeypatch.setattr(qm, "App", LiteApp)
    monkeypatch.setattr(utilities, "enabled", lambda: True)
    qm.old_logs(tmp_path)
    app = qm.build(tmp_path)
    try:
        yield app
    finally:
        app.shutdown()


def tap(app, x, y):
    app.compose()
    gesture = touch.Gestures(lambda: app.lite.targets)
    gesture.feed("down", x, y, 1)
    keys = gesture.feed("up", x, y, 1.1)
    for key in app.lite.translate(keys, app):
        app.screen.handle(key, app)


def test_direct_tiles_back_and_dialog(panel):
    app = panel
    assert app.compose().size == (720, 720)
    assert {name for _, name in app.lite.targets if not name.startswith("ACTION_")} == set("WRLAHSTN")
    tap(app, 250, 616)
    assert isinstance(app.screen, appliance.HandheldSettings)
    tap(app, 40, 30)
    assert isinstance(app.screen, screens.Home)
    app.push(Picker("Check", [(1, "Alpha", ""), (2, "Beta", "")], on_select=lambda v: chosen.append(v)))
    chosen = []
    tap(app, 202, 173)
    assert chosen == [2] and isinstance(app.screen, screens.Home)
    app.push(Confirm("Exit", "close", "OK", lambda: chosen.append(3), default=1))
    tap(app, 51, 27)
    assert chosen == [2] and isinstance(app.screen, screens.Home)


def test_settings_rows_do_not_start_the_wrong_program(panel, monkeypatch):
    seen = []
    monkeypatch.setattr(panel.utilities, "launch", lambda name, app: seen.append(name))
    panel.open("Settings")
    tap(panel, 440, 206)
    tap(panel, 266, 154)
    assert seen == ["cm5_browser", "cm5_terminal"]
    panel.screen.handle(Key("ENTER", repeat=True), panel)
    tap(panel, 36, 24)
    assert len(seen) == 2 and isinstance(panel.screen, screens.Home)


def test_utility_isolation_and_failure(tmp_path, monkeypatch):
    marker = tmp_path / "marker"
    monkeypatch.setattr(utilities, "PROFILE", marker)
    monkeypatch.setenv("QMLITE_SESSION", "hackberry")
    assert not utilities.enabled()
    marker.touch()
    monkeypatch.delenv("QMLITE_SESSION")
    assert not utilities.enabled()
    monkeypatch.setenv("QMLITE_SESSION", "hackberry")
    assert utilities.enabled()
    monkeypatch.setattr(utilities.os, "geteuid", lambda: 1000, raising=False)
    notes = []
    fake = SimpleNamespace(toast=notes.append)
    launched = []
    child = SimpleNamespace(poll=lambda: None)
    def start(args, **opts):
        assert "QMLITE_SESSION" not in opts["env"]
        assert "shell" not in opts
        launched.append(args[0])
        return child
    monkeypatch.setattr(utilities.subprocess, "Popen", start)
    tools = utilities.Utilities()
    tools.launch("cm5_terminal", fake)
    tools.launch("cm5_terminal", fake)
    assert launched == ["/usr/bin/lxterminal"]
    child.poll = lambda: 1
    tools.reap(fake)
    assert not tools.children and "exited" in notes[-1]


def test_q20_letters_and_symbols_stay_text(panel):
    text = TextInput("Test", lambda _: None)
    panel.push(text)
    sample = "fXzC0123456789@!#?-_"
    for key in panel.lite.translate([Key(c.upper(), c) for c in sample], panel):
        panel.screen.handle(key, panel)
    assert text.value == sample
    panel.pop()
    assert [k.char for k in panel.lite.translate([Key("C", "c")], panel)] == [""]


def test_unmarked_touch_click_goes_back_not_enter_and_motion_does_not_skip():
    pygame = pytest.importorskip("pygame")
    device = display.open_display("sdl")
    try:
        reader = touch.open_input(device, touch.Gestures(lambda: [((0, 0, 121, 63), "ESC")]))
        def post(kind, **kwargs):
            pygame.event.post(pygame.event.Event(kind, **kwargs))
        # Fullscreen SDL can be wider than the square canvas. Target the rendered Back control.
        width, height = pygame.display.get_surface().get_size()
        left, top, side = display.viewport((width, height))
        point = (left + 35 * side / 720, top + 20 * side / 720)
        for _ in range(5):
            post(pygame.MOUSEMOTION, pos=(35, 20), rel=(120, 70), buttons=(0, 0, 0))
        post(pygame.MOUSEBUTTONDOWN, button=1, pos=point)
        post(pygame.MOUSEBUTTONUP, button=1, pos=point)
        post(pygame.FINGERDOWN, finger_id=1, x=point[0] / width, y=point[1] / height)
        post(pygame.MOUSEBUTTONDOWN, button=1, pos=(35, 20), touch=True)
        post(pygame.MOUSEBUTTONUP, button=1, pos=(36, 20), touch=True)
        post(pygame.FINGERUP, finger_id=1, x=point[0] / width, y=point[1] / height)
        post(pygame.WINDOWFOCUSLOST)
        post(pygame.KEYDOWN, key=pygame.K_RETURN, unicode="\r")
        post(pygame.WINDOWFOCUSGAINED)
        post(pygame.KEYDOWN, key=pygame.K_a, unicode="A")
        seen, end = [], time.monotonic() + 4
        while len(seen) < 3 and time.monotonic() < end:
            seen.extend(reader.poll(.05))
        assert [(k.name, k.char) for k in seen] == [("ESC", ""), ("ESC", ""), ("A", "A")]
        assert reader.poll(.03) == []
        reader.close()
    finally:
        device.close()


def test_drag_between_targets_or_focus_loss_cannot_confirm():
    g = touch.Gestures(lambda: [((0, 0, 30, 30), "ESC"), ((31, 0, 60, 30), "ENTER")])
    g.feed("down", 25, 10, 1)
    assert not g.feed("up", 35, 10, 1.1)
    g.feed("down", 50, 10, 2)
    g.feed("focus", 0, 0, 2.1)
    assert not g.feed("up", 50, 10, 2.2)
    assert not g.held(4)


def test_home_live_session_survives_lost_fix_and_opens_same_session(panel):
    import render_screens as qm
    qm.press(panel, "W")
    qm.heard(panel)
    qm.press(panel, "ESC")
    drive = panel.drive
    assert panel.wardriving and not drive.waiting
    panel.gps.fix = {"valid": False, "source": "test", "satellites": 0}
    assert panel.compose().size == (720, 720)
    assert not {"idle_dial", "idle_symbols"}.intersection(panel.compose().info)
    assert ((20, 78, 699, 277), "W") in panel.lite.targets
    tap(panel, 220, 101)
    assert isinstance(panel.screen, screens.Wardrive) and panel.drive is drive


def test_low_battery_finalizes_once_and_stops(panel, monkeypatch):
    import render_screens as qm
    qm.press(panel, "W")
    drive = panel.drive
    assert panel.wardriving
    record = []
    original = drive.stop
    def stop(*args, **kwargs):
        record.append(True)
        return original(*args, **kwargs)
    monkeypatch.setattr(drive, "stop", stop)
    panel.hw.battery = {"percent": 5, "charging": False}
    panel.watch_low(5, False, 100)
    panel.watch_low(5, False, 114)
    assert panel.wardriving and not record
    panel.watch_low(5, False, 115)
    panel.watch_low(5, False, 120)
    assert not panel.wardriving and record == [True]
    assert drive.log_path and drive.log_path.stat().st_size > 0, (drive.error, drive.failed, panel.toast_text)
    assert "saved and stopped" in panel.toast_text


def test_low_charging_does_not_stop_and_recovery_resets_timer(panel):
    import render_screens as qm
    qm.press(panel, "W")
    panel.hw.battery = {"percent": 5, "charging": True}
    panel.watch_low(5, True, 100)
    panel.watch_low(5, True, 117)
    panel.hw.battery = {"percent": 6, "charging": False}
    panel.watch_low(6, False, 120)
    panel.hw.battery = {"percent": 5, "charging": False}
    panel.watch_low(5, False, 121)
    assert panel.wardriving and not panel.drive.low_battery



def test_idle_compass_keeps_logo_fixed_and_pauses_for_messages(panel):
    from PIL import ImageChops
    from qmlite import compass

    frame = panel.compose()
    x, y, ink = frame.info["idle_dial"]
    size = 2 * compass.HALF + 1
    base = frame.crop((x, y, x + size, y + size))
    pixels = base.tobytes()
    first = compass.glint(base, ink, 0)
    next_frame = compass.glint(base, ink, compass.PERIOD / 4)
    changed = ImageChops.difference(first, next_frame)
    assert changed.getbbox() is not None
    assert changed.crop((36, 36, 155, 155)).getbbox() is None
    assert first.tobytes() == compass.glint(base, ink, compass.PERIOD).tobytes()
    assert base.tobytes() == pixels
    # The center contains the gold and white spyglass rather than the old pin.
    center = base.crop((73, 73, 117, 117))
    assert sum(n for n, (r, g, _) in center.getcolors(44 * 44) if r > 160 and g > 100) > 100

    panel.toast("Settings saved")
    assert not {"idle_dial", "idle_symbols"}.intersection(panel.compose().info)
    hit = touch.Gestures(lambda: panel.lite.targets).hit
    assert hit(45, 87) == "NOTICE"
    assert hit(45, 155) is None
    panel.toast_until = 0
    assert "idle_dial" in panel.compose().info
    panel.open("Settings")
    assert not {"idle_dial", "idle_symbols"}.intersection(panel.compose().info)


def test_partial_dial_updates_stop_on_focus_loss_or_screen_change(panel, monkeypatch):
    pygame = pytest.importorskip("pygame")
    partial = []
    original = pygame.display.update

    def update(rects):
        partial.append(tuple(tuple(rect) for rect in rects))
        return original(rects)

    def wait_for(predicate):
        end = time.monotonic() + 4
        while time.monotonic() < end:
            if predicate():
                return
            time.sleep(.02)
        raise AssertionError("SDL did not process the requested change")

    monkeypatch.setattr(pygame.display, "update", update)
    device = display.SdlDisplay(window=True)
    try:
        frame = panel.compose()
        device.show(frame)
        wait_for(lambda: len(partial) >= 2)
        size = pygame.display.get_surface().get_size()
        assert {batch[0] for batch in partial} == {display.physical_rect((473, 83, 191, 191), size)}
        areas = {display.physical_rect((s.x, s.y, 124, 72), size) for s in frame.info["idle_symbols"]}
        assert len(areas) == 8
        assert all(rect in areas for batch in partial for rect in batch[1:])
        assert any(len(batch) > 1 for batch in partial)
        pygame.event.post(pygame.event.Event(pygame.WINDOWFOCUSLOST))
        wait_for(lambda: any(e[0] == "focus" for e in device.pointer.take()))
        count = len(partial)
        time.sleep(.28)
        assert len(partial) == count
        pygame.event.post(pygame.event.Event(pygame.WINDOWFOCUSGAINED))
        wait_for(lambda: len(partial) > count)
        panel.open("Settings")
        device.show(panel.compose())
        wait_for(lambda: device._frame is None)
        count = len(partial)
        time.sleep(.28)
        assert len(partial) == count
    finally:
        device.close()


def test_the_package_shows_its_update_button_and_other_copies_do_not(panel):
    app = panel

    def buttons():
        assert app.compose().size == (720, 720)
        return [box for box, name in app.lite.targets if app.lite.callbacks.get(name) == app.open_updates]
    for package, count in (("quartermaster-lite-desktop", 1), (None, 0)):
        app.package = package
        app.home()
        assert len(buttons()) == count
        tiles = [box for box, name in app.lite.targets if len(name) == 1 and name.isalpha()]
        assert all(y1 < top for _, _, _, y1 in tiles for _, top, _, _ in buttons()), "no tile under the button"
        app.open("Settings")
        assert len(buttons()) == count
        assert all(x1 - x0 >= 250 and y1 - y0 >= 38 for x0, y0, x1, y1 in buttons())
        app.home()


def test_the_package_updates_itself_and_other_copies_only_ask(panel, monkeypatch):
    from qmupdate.page import Updates
    from quartermaster.ui.screens.about import Updates as Asks
    app = panel
    asked = []
    monkeypatch.setattr(app, "find_update", lambda: asked.append("install"))
    monkeypatch.setattr(app, "check_updates", lambda: asked.append("ask"))
    for package, page in (("quartermaster-lite-desktop", Updates), (None, Asks)):
        app.package, app.updates = package, lambda: ("latest", None, "")
        app.open("Settings")
        rows = [i for i, item in enumerate(app.screen.items) if item[0] == "check_updates"]
        assert len(rows) == 1
        app.screen.index = rows[0]
        app.compose()
        app.screen.handle(Key("ENTER"), app)
        assert type(app.screen) is page
        app.compose()
    assert asked == ["install", "ask"]
