import json
from pathlib import Path
from types import SimpleNamespace

import pytest
from qtypix import profile, shortcuts, audio
from qtypix.display import logical_position, physical_rect, viewport
from quartermaster.ui.keys import Key


def test_debian_desktop_path_finds_installed_radio_tools(monkeypatch):
    import os
    import shutil
    monkeypatch.setenv('PATH', '/usr/local/bin:/usr/bin:/bin')
    assert shutil.which('iw') is None
    profile.configure()
    assert os.environ['PATH'].startswith('/usr/local/bin:/usr/bin:/bin:')
    assert shutil.which('iw') in ('/usr/sbin/iw', '/sbin/iw')
    before = os.environ['PATH']
    profile.configure()
    assert os.environ['PATH'] == before


@pytest.mark.parametrize("size", [(1024, 768), (800, 600), (1920, 1080), (720, 720), (400, 900)])
def test_letterbox_hit_testing_matches_rendered_pixels(size):
    for point in ((0, 0), (512, 384), (1024, 768), (823, 447)):
        x, y, _, _ = physical_rect((*point, 1, 1), size)
        actual = logical_position((x, y), size)
        assert abs(actual[0] - point[0]) <= 2
        assert abs(actual[1] - point[1]) <= 2
    x, y, width, height = viewport(size)
    assert x >= 0 and y >= 0
    assert x + width <= size[0] and y + height <= size[1]


def test_shortcuts_roundtrip_and_preserve_unknown_config(tmp_path):
    path = tmp_path / "shortcuts.json"
    prefs = shortcuts.Shortcuts(path)
    prefs.bindings["F13"] = "Stats"
    prefs.save()
    assert shortcuts.Shortcuts(path).action(Key("F1")) == "Stats"
    assert shortcuts.Shortcuts(path).action(Key("F13")) == "Stats"
    assert not path.with_name("config.json").exists()
    assert json.loads(path.read_text())["bindings"]["F13"] == "Stats"


@pytest.mark.parametrize("text,modal,repeat", [(True, False, False), (False, True, False), (False, False, True)])
def test_shortcuts_do_not_escape_edits_confirmations_or_repeat(tmp_path, text, modal, repeat):
    keys = shortcuts.Shortcuts(tmp_path / "keys.json")
    assert keys.action(Key("F13", repeat=repeat), text_mode=text, modal=modal) is None


def test_invalid_shortcut_does_not_execute_arbitrary_action(tmp_path):
    path = tmp_path / "keys.json"
    path.write_text('{"bindings":{"F13":"shell command", "F2":"Logs"}}')
    keys = shortcuts.Shortcuts(path)
    assert keys.bindings == shortcuts.DEFAULTS
    path.write_text("broken")
    assert shortcuts.Shortcuts(path).bindings == shortcuts.DEFAULTS


def test_internal_management_exclusion_is_precise_and_refreshes(monkeypatch):
    devices = {"ttyACM0": "303a:80c3", "ttyACM1": "303a:1001", "ttyUSB0": "10c4:ea60"}
    hw = SimpleNamespace(SYS_TTY=Path("/unavailable"), usb_serial_names=lambda root: list(devices),
                         usb_id_of=lambda name, root: devices[name])
    monkeypatch.setattr(profile, "MANAGEMENT_LINK", Path("/unavailable"))
    profile.install_serial_filter(hw)
    assert hw.usb_serial_names() == ["ttyACM1", "ttyUSB0"]
    devices.clear()
    devices.update(ttyACM0="303a:1001", ttyACM7="303a:80c3")
    assert hw.usb_serial_names() == ["ttyACM0"]


def test_battery_absent_invalid_and_charging(tmp_path):
    assert profile.battery(tmp_path) is None
    supply = tmp_path / "stc3117-battery"
    supply.mkdir()
    for key, value in {"type": "Battery", "present": "1", "capacity": "5", "status": "Charging"}.items():
        (supply / key).write_text(value)
    assert profile.battery(tmp_path) == {"percent": 5, "charging": True}
    (supply / "capacity").write_text("unknown")
    assert profile.battery(tmp_path) is None


def test_audio_preserves_unity_gain_and_retry_policy(monkeypatch):
    monkeypatch.setattr(audio.shutil, "which", lambda name: "/usr/bin/pw-play")
    player = SimpleNamespace(_pipewire=True, _pipewire_off=None, _route_at=None, clock=lambda: 1000)
    assert audio.route(player) == ("/usr/bin/pw-play", 1.0)
    player._pipewire, player._pipewire_off = False, 999
    assert audio.route(player) is None

    player._pipewire_off = 0
    assert audio.route(player, alert=True) == ("/usr/bin/pw-play", 1.0)
    monkeypatch.setattr(audio.shutil, "which", lambda name: None)
    assert audio.route(player) is None


def test_sdl_delivers_function_keys_touch_and_clean_shutdown(monkeypatch):
    import time
    import threading
    import pygame
    from PIL import Image
    from qtypix.alert_view import Pulse
    from qtypix.display import SdlDisplay
    display = SdlDisplay(window=True)
    try:
        pygame.event.post(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_F13, unicode="", mod=0))
        pygame.event.post(pygame.event.Event(pygame.FINGERDOWN, finger_id=1, x=0.5, y=0.5))
        pygame.event.post(pygame.event.Event(pygame.FINGERUP, finger_id=1, x=0.5, y=0.5))
        deadline = time.monotonic() + 2
        events = []
        while time.monotonic() < deadline:
            events.extend(display.pointer.take())
            if any(item[0] == "up" for item in events):
                break
            time.sleep(0.01)
        assert any(event[0] == "key" and event[1] == "F13" for event in events)
        point = next(event for event in events if event[0] == "up")
        assert point[1:3] == pytest.approx((512, 384))
        # Exercise actual SDL frame delivery, not just the pure animation helper.
        paints = []
        original = Pulse.draw

        def painted(pulse, pose):
            paints.append((threading.current_thread(), pose))
            return original(pulse, pose)
        monkeypatch.setattr(Pulse, "draw", painted)
        frame = Image.new("RGB", (1024, 768))
        frame.info["alert_pulse"] = Pulse(234, 636, (235, 90, 80), (40, 16, 19), time.monotonic())
        display.show(frame)
        deadline = time.monotonic() + 2
        while len(paints) < 2 and time.monotonic() < deadline:
            time.sleep(0.01)
        assert len({pose for _, pose in paints}) >= 2
        assert all(thread is display._thread for thread, _ in paints)
        display.show(Image.new("RGB", (1024, 768), (10, 10, 10)))
        time.sleep(0.1)
        count = len(paints)
        time.sleep(0.3)
        assert len(paints) == count and display._thread.is_alive()
    finally:
        display.close()
    assert not display._thread.is_alive()
