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
    assert quartermaster.__version__ == "1.5.1"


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
        assert [e[0] for e in events] == ["down", "up"]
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
    assert [k.name for k in g.held(touch.LONG_PRESS + 0.01)] == ["TAB"]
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
    assert names == ["ENTER", "SPACE"]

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
