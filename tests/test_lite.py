import os
import subprocess
import sys
import time

from PIL import Image
import pytest

import qmlite
from qmlite import battery, boot, display, render, touch


def test_pinned_quartermaster_is_the_one_imported():
    import quartermaster
    assert str(qmlite.VENDOR) in quartermaster.__file__
    assert quartermaster.__version__ == "1.5.19"


def test_fit_keeps_proportions():
    picture = display.fit(Image.new("RGB", (320, 170), (255, 0, 0)))
    assert picture.size == (720, 720)
    assert picture.getpixel((360, 360)) == (255, 0, 0)
    assert picture.getpixel((360, 5)) == (0, 0, 0)


def test_memory_display_takes_any_size():
    screen = display.MemoryDisplay()
    screen.show(Image.new("RGB", (100, 100)))
    assert screen.frame.size == (720, 720) and screen.frames == 1


def test_sdl_display_opens_and_reads_clicks():
    pygame = pytest.importorskip("pygame")
    screen = display.SdlDisplay(window=True)
    try:
        screen.show(Image.new("RGB", (720, 720), (1, 2, 3)))
        pygame.event.post(pygame.event.Event(pygame.MOUSEBUTTONDOWN, pos=(10, 20), button=1))
        pygame.event.post(pygame.event.Event(pygame.MOUSEBUTTONUP, pos=(10, 20), button=1))
        deadline = time.monotonic() + 2
        events = []
        while len(events) < 2 and time.monotonic() < deadline:
            events += screen.pointer.take()
            time.sleep(0.02)
        assert [e[0] for e in events] == ["mouse_down", "mouse_up"]
    finally:
        screen.close()


def taps(gestures, *events):
    keys = []
    for event in events:
        keys += gestures.feed(*event)
    return [k.name for k in keys]


def test_tap_presses_the_target_under_it():
    g = touch.Gestures(lambda: [((0, 0, 100, 100), "W"), ((0, 600, 720, 720), "ENTER")])
    assert taps(g, ("down", 50, 50, 0.0), ("up", 52, 51, 0.1)) == ["W"]
    assert taps(g, ("down", 300, 650, 0.0), ("up", 300, 650, 0.1)) == ["ENTER"]
    assert taps(g, ("down", 300, 300, 0.0), ("up", 300, 300, 0.1)) == []


def test_drag_scrolls_a_row_at_a_time_and_swipe_goes_back():
    g = touch.Gestures()
    assert taps(g, ("down", 300, 400, 0.0), ("move", 300, 400 - 2 * touch.ROW_STEP - 5, 0.2),
                ("up", 300, 400 - 2 * touch.ROW_STEP - 5, 0.3)) == ["DOWN", "DOWN"]
    assert taps(g, ("down", 300, 100, 0.0), ("move", 300, 100 + touch.ROW_STEP + 1, 0.2),
                ("up", 300, 100 + touch.ROW_STEP + 1, 0.3)) == ["UP"]
    assert taps(g, ("down", 50, 300, 0.0), ("up", 50 + touch.SWIPE_BACK + 10, 320, 0.3)) == ["ESC"]


def test_long_press_opens_actions():
    g = touch.Gestures(lambda: [((0, 0, 720, 720), "ENTER")])
    g.feed("down", 100, 100, 0.0)
    assert [k.name for k in g.held(touch.LONG_PRESS + 0.01)] == ["CONTEXT"]
    assert g.feed("up", 100, 100, 1.0) == []


def test_gauge_reading():
    assert battery.from_registers(80 * 256, 3.9, 50) == {"percent": 80, "charging": True}
    assert battery.from_registers(15 * 256, 3.5, 0xFFF0) == {"percent": 15, "charging": False}
    assert battery.from_registers(0, 0.0) is None
    words = {battery.REG_SOC: 50 * 256, battery.REG_VCELL: int(3.8 / 78.125e-6), battery.REG_CRATE: 0}
    assert battery.read_gauge(word=words.__getitem__) == {"percent": 50, "charging": False}


def test_gauge_only_stands_in_when_the_system_has_no_battery(monkeypatch):
    class Power:
        battery = staticmethod(lambda: {"percent": 70, "charging": False})
    battery.install(Power)
    assert Power.battery() == {"percent": 70, "charging": False}
    monkeypatch.setattr(battery, "read_gauge", lambda: {"percent": 33, "charging": True})

    class NoBattery:
        battery = staticmethod(lambda: None)
    battery.install(NoBattery)
    assert NoBattery.battery() == {"percent": 33, "charging": True}


def test_boot_frames_are_full_size_and_fast_enough():
    boot.warm()
    start = time.perf_counter()
    for t in (0.0, 0.3, 0.6, 0.8, 1.0):
        assert boot.frame(t).size == (720, 720)
    assert (time.perf_counter() - start) / 5 < 0.2


def test_hint_keys_map_to_cardputer_keys():
    from quartermaster.ui import screens

    class App:
        wardriving = False
    ui = render.LiteUI()
    names = [name for _, _, name in ui.hint_targets(App(), screens.Home())]
    assert names == ["ENTER", "SPACE", "ESC"]

    class Some(screens.Screen):
        def hints(self, app):
            return [("F/X", "Scroll"), ("U", "Upload")]
    assert [name for _, _, name in ui.hint_targets(App(), Some())] == ["UP", "DOWN", "U", "ESC"]


def test_every_sample_screen_renders(tmp_path):
    """Quartermaster's whole sample tour, drawn by Lite, with a picture for each screen."""
    tool = os.path.join(os.path.dirname(__file__), "..", "tools", "render_lite.py")
    result = subprocess.run([sys.executable, tool, "--out", str(tmp_path)], capture_output=True, text=True,
                            timeout=600)
    assert result.returncode == 0, result.stderr[-3000:]
    shots = list(tmp_path.glob("*.png"))
    assert len(shots) > 60
    assert all(Image.open(p).size == (720, 720) for p in shots)


def test_scaled_canvas_keeps_quartermaster_coordinates():
    from qmlite import hidpi
    from quartermaster.ui import gfx
    c = hidpi.ScaledCanvas((320, 100))
    assert c.image.size == (720, 225)
    c.rect((10, 10, 19, 19), fill=(255, 0, 0))
    assert c.image.getpixel((round(10 * hidpi.K) + 1, round(10 * hidpi.K) + 1))[0] > 200
    face = gfx.font("ui", 10)
    assert c.text_width("Wardrive", face) == gfx.Canvas().text_width("Wardrive", face)
    c.text((5, 50), "Wardrive", face, gfx.TEXT)
    box = c.image.crop((0, 100, 720, 160)).getbbox()
    assert box is not None and box[2] - box[0] > 50


def test_quartermaster_lays_out_on_the_tall_canvas():
    from qmlite import hidpi
    from quartermaster.ui import gfx
    from quartermaster.ui.screens import settings
    added = hidpi.stretch()
    assert gfx.H == hidpi.TALL_H and gfx.CONTENT_BOTTOM == hidpi.TALL_H - gfx.FOOTER_H - 1
    assert settings.Settings.VISIBLE > 7 and added


def test_frames_are_quick(tmp_path):
    """A frame of a busy screen takes a few milliseconds here; a CM5 is about three times slower."""
    import time as clock
    sys.path.insert(0, str(qmlite.VENDOR / "tools"))
    import render_screens as qm
    from qmlite.app import LiteApp
    from quartermaster.alerts import tones
    tones.find_player = lambda: None
    qm.App = LiteApp
    qm.old_logs(tmp_path)
    app = qm.build(tmp_path)
    try:
        for keys in (("S",), ("ESC", "L"), ("ESC", "W")):
            qm.press(app, *keys)
            app.compose()
            start = clock.perf_counter()
            for _ in range(5):
                picture = app.compose()
            assert picture.size == (720, 720)
            assert (clock.perf_counter() - start) / 5 < 0.05
    finally:
        app.shutdown()


# --- HackberryPi CM5 tuning ---------------------------------------------------------------------------------------

def wait_for(pointer, count, seconds=2):
    deadline = time.monotonic() + seconds
    events = []
    while len(events) < count and time.monotonic() < deadline:
        events += pointer.take()
        time.sleep(0.02)
    return events


def test_full_screen_reads_fingers_and_the_trackpad():
    pygame = pytest.importorskip("pygame")
    screen = display.SdlDisplay(window=False)
    try:
        post = pygame.event.post
        post(pygame.event.Event(pygame.FINGERDOWN, finger_id=7, touch_id=1, x=0.5, y=0.25, dx=0, dy=0, pressure=1))
        # The same touch as a mouse event, and a second finger: both left out.
        post(pygame.event.Event(pygame.MOUSEBUTTONDOWN, pos=(360, 180), button=1, touch=True))
        post(pygame.event.Event(pygame.FINGERDOWN, finger_id=8, touch_id=1, x=0.9, y=0.9, dx=0, dy=0, pressure=1))
        post(pygame.event.Event(pygame.FINGERUP, finger_id=7, touch_id=1, x=0.5, y=0.25, dx=0, dy=0, pressure=0))
        # The trackpad: slid down, then clicked.
        post(pygame.event.Event(pygame.MOUSEMOTION, pos=(0, 0), rel=(1, 45), buttons=(0, 0, 0), touch=False))
        post(pygame.event.Event(pygame.MOUSEBUTTONDOWN, pos=(0, 0), button=1, touch=False))
        events = wait_for(screen.pointer, 4)
        assert [e[0] for e in events] == ["down", "up", "nav", "press"]
        assert events[0][1:3] == (360, 180)
        assert events[2][1:3] == (1, 45)
    finally:
        screen.close()


def test_trackpad_moves_the_selection_and_clicks_it():
    g = touch.Gestures()
    assert taps(g, ("nav", 2, touch.NAV_STEP - 1, 0.0)) == []
    assert taps(g, ("nav", 0, 2, 0.05)) == ["DOWN"]
    assert taps(g, ("nav", 0, -2 * touch.NAV_STEP - 1, 0.1)) == ["UP", "UP"]
    assert taps(g, ("nav", touch.NAV_STEP + 3, 4, 0.15)) == ["RIGHT"]
    # A half step is forgotten once the trackpad rests.
    assert taps(g, ("nav", 0, touch.NAV_STEP - 1, 0.2), ("nav", 0, 2, 0.2 + touch.NAV_IDLE + 0.1)) == []
    assert taps(g, ("press", 0, 0, 1.0)) == ["ENTER"]


def test_a_touch_wakes_the_input_loop_at_once():
    class Keyboard:
        devices = {}

        def poll(self, timeout):
            return []

    pointer = display.Pointer()
    try:
        reader = touch.LiteInput(Keyboard(), pointer, touch.Gestures(lambda: [((0, 0, 720, 720), "ENTER")]))
        pointer.put("down", 10, 10, time.monotonic())
        pointer.put("up", 10, 10, time.monotonic())
        start = time.perf_counter()
        assert [k.name for k in reader.poll(5)] == ["ENTER"]
        assert time.perf_counter() - start < 0.5
        start = time.perf_counter()
        assert reader.poll(0.1) == []
        assert 0.05 < time.perf_counter() - start < 1
    finally:
        pointer.close()


def test_the_same_picture_is_not_sent_twice():
    pytest.importorskip("pygame")
    screen = display.SdlDisplay(window=True)
    try:
        picture = Image.new("RGB", (720, 720), (4, 5, 6))
        screen.show(picture)
        first = screen._shown
        screen.show(picture.copy())
        assert screen._shown is first
        screen.show(Image.new("RGB", (720, 720), (7, 8, 9)))
        assert screen._shown is not first
    finally:
        screen.close()


def test_boot_frames_fit_the_cm5():
    boot.warm()
    for t in (0.1, 0.5, 0.95):
        boot.frame(t)
    start = time.perf_counter()
    for i in range(30):
        boot.frame(i / 30)
    # About 5 ms a frame here; a CM5 core is two to three times slower, still well inside a 33 ms frame.
    assert (time.perf_counter() - start) / 30 < 0.015


def test_memory_settles_after_start():
    import gc
    from qmlite import __main__ as entry
    before = gc.get_threshold()
    try:
        entry.settle()
        assert gc.get_threshold() == entry.GC_THRESHOLD
        assert gc.get_freeze_count() > 0
    finally:
        gc.unfreeze()
        gc.set_threshold(*before)


def test_a_newer_install_restarts_as_lite(monkeypatch):
    from qmlite import __main__ as entry
    seen = {}
    monkeypatch.setattr(os, "chdir", lambda path: seen.setdefault("dir", path))
    monkeypatch.setattr(os, "execv", lambda exe, args: seen.setdefault("args", args))
    entry.restart(["--no-splash"])
    assert seen["args"][1:] == ["-m", "qmlite", "--no-splash"]
    assert os.path.isdir(os.path.join(seen["dir"], "qmlite"))


@pytest.mark.parametrize("code", ["ar", "fa", "hi", "bn", "zh-Hans-CN"])
def test_a_core_screen_is_drawn_in_every_script(monkeypatch, code):
    """Arabic and Persian stopped every screen that Lite takes from the core, and the others had no letters there."""
    from PIL import features
    from quartermaster.system import language
    from quartermaster.ui import gfx
    from qmlite import hidpi
    if not features.check_feature("raqm"):
        pytest.skip("this Pillow cannot shape text, so Settings does not offer the language")
    drawn, stamp = [], hidpi._stamp
    monkeypatch.setattr(hidpi, "_stamp", lambda face, text, *args: (drawn.append((face.path, args[-2])), stamp(face, text, *args))[1])
    language.set_language(code)
    try:
        canvas = hidpi.ScaledCanvas()
        canvas.text((10, 10), language.message("Settings"), gfx.font("bold", 11))
    finally:
        language.set_language("en")
    assert "QuartermasterUI" in str(drawn[0][0])                # the font that has the letters
    assert drawn[0][1] == ("rtl" if code in ("ar", "fa") else None)
    assert canvas.image.getbbox() and len(canvas.image.getcolors(9999)) > 2
