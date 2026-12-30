"""Regression coverage for the Q20/desktop input path; no radio or physical input claims."""
import importlib.util
from pathlib import Path
import time

import pytest
from test_handheld import panel, tap
from qmlite import desktop, display, keyboard, touch
from quartermaster.ui.app import App
from quartermaster.ui.keys import Key
from quartermaster.ui.screens.dialogs import Confirm, TextInput


def send(app, name, char="", repeat=False):
    for key in app.lite.translate([Key(name, char, repeat)], app):
        app.screen.handle(key, app)


def test_keyboard_insert_selection_delete_and_secret_peek(panel):
    saved = []
    screen = TextInput("Password", saved.append, initial="abcd", secret=True, peek=True, strip=False, limit=6)
    panel.push(screen)
    send(panel, "LEFT")
    send(panel, "X", "X")
    assert screen.value == "abcXd" and screen.cursor == 4
    assert screen.display_value() == "•••X•"
    send(panel, "DELETE")
    assert screen.value == "abcX"
    send(panel, "SHIFT+HOME")
    send(panel, "Z", "long-string")
    assert screen.value == "long-s" and screen.cursor == 6
    send(panel, "CTRL+A")
    send(panel, "BACKSPACE")
    assert screen.value == ""
    send(panel, "A", " a ")
    send(panel, "ENTER")
    assert saved == [" a "]


def test_symbol_grid_arrows_match_touch_columns_and_middle_insert(panel):
    screen = TextInput("Name", lambda _: None, initial="AB")
    panel.push(screen)
    send(panel, "LEFT")
    send(panel, "TAB")
    send(panel, "DOWN")
    assert screen.cell == 12
    send(panel, "ENTER")
    assert screen.value == "A" + screen.SYMBOLS[12] + "B"
    send(panel, "TAB")
    send(panel, "BACKSPACE")
    assert screen.value == "AB" and screen.cursor == 1


def test_pointer_places_cursor_and_new_dialog_resets_focus(panel):
    panel.push(TextInput("Name", lambda _: None, initial="abcd"))
    tap(panel, 42, 190)
    send(panel, "Z", "Z")
    assert panel.screen.value == "Zabcd"
    panel.pop()
    panel.compose()
    send(panel, "TAB")
    assert panel.lite.focus.selected(panel.lite)
    panel.push(Confirm("Careful", "Cancel by default", "Proceed", lambda: pytest.fail("Unexpected confirmation")))
    panel.compose()
    assert panel.lite.focus.selected(panel.lite) is None
    send(panel, "ENTER")


def test_tab_focus_activates_visible_audio_control_and_arrows_still_work(panel, monkeypatch):
    from qmlite.audio import Speakers
    calls = []
    monkeypatch.setattr(panel.audio, "search", lambda app: calls.append("search"))
    panel.push(Speakers())
    panel.compose()
    # Back, Actions, Search speakers in visible target order.
    for _ in range(3):
        send(panel, "TAB")
    send(panel, "ENTER", repeat=True)
    assert calls == []
    send(panel, "ENTER")
    assert calls == ["search"]
    panel.home()
    panel.compose()
    send(panel, "RIGHT")
    assert panel.screen.index == 1


def test_q20_guide_is_reachable_without_a_tab_key(panel):
    send(panel, "F1")
    assert isinstance(panel.screen, keyboard.Controls)
    assert panel.compose().size == (720, 720)
    tap(panel, 40, 30)
    assert not isinstance(panel.screen, keyboard.Controls)


def test_focus_is_cancelled_when_background_work_changes_controls(panel):
    from qmlite.audio import Speakers
    panel.push(Speakers())
    panel.compose()
    for _ in range(3):
        send(panel, "TAB")
    assert panel.lite.focus.selected(panel.lite)
    panel.audio.busy = True
    panel.compose()
    assert panel.lite.focus.selected(panel.lite) is None


def test_motion_flood_keeps_press_release_and_excursions():
    pointer = display.Pointer()
    try:
        pointer.put("mouse_down", 10, 10, 0)
        for n in range(2000):
            pointer.put("mouse_move", n, 10, n / 1000)
        pointer.put("mouse_move", 10, 10, 3)
        pointer.put("mouse_up", 10, 10, 4)
        events = pointer.take()
        assert len(events) < 10 and events[0][0] == "mouse_down" and events[-1][0] == "mouse_up"
        gestures = touch.Gestures(lambda: [((0, 0, 100, 100), "ENTER")])
        assert not [key for event in events for key in gestures.feed(*event)]
        for n in range(600):
            pointer.put("key", "A", "a", n)
        events = pointer.take()
        assert len(events) <= 256 and events[0][0] == "focus"
    finally:
        pointer.close()


def test_resized_window_input_matches_letterboxed_picture():
    assert display.logical_position((500, 300), (1000, 600)) == (360, 360)
    assert display.logical_position((200, 0), (1000, 600)) == (0, 0)
    assert display.logical_position((100, 100), (1000, 600))[0] < 0
    assert display.logical_position((300, 500), (600, 1000)) == (360, 360)


def test_instance_lock_blocks_duplicates_and_recovers_after_close(tmp_path):
    path = tmp_path / "profile/config.json"
    with desktop.Instance(path):
        with pytest.raises(desktop.AlreadyRunning):
            with desktop.Instance(path):
                pytest.fail("Two owners")
    with desktop.Instance(path):
        assert not path.exists()  # Taking the lock must not create or modify settings.


def test_desktop_client_uses_its_private_socket_and_leaves_appliance_alone(monkeypatch):
    monkeypatch.delenv("QM_RADIO_SOCKET", raising=False)
    from quartermaster.radio import helper_client
    original = helper_client.Client
    monkeypatch.setattr(helper_client, "Client", original)
    monkeypatch.setenv("QMLITE_DESKTOP", "0")
    desktop.configure()
    assert helper_client.Client is original
    monkeypatch.setenv("QMLITE_DESKTOP", "1")
    desktop.configure()
    assert helper_client.Client().path == desktop.SOCKET
    assert original().path == "/run/quartermaster/radio.sock"


def test_native_frames_keep_pixels_and_banner_bookkeeping(panel, monkeypatch, tmp_path):
    from quartermaster.ui import screens
    from quartermaster.ui.screens.settings import Settings
    from qmlite import audio
    monkeypatch.setattr(time, "monotonic", lambda: 50)
    for screen in (screens.Home(), Settings(), screens.Hardware(), audio.Speakers()):
        panel.home()
        panel.push(screen)
        # Historical two-stage composition is the comparison, in the same process/state.
        old = panel.lite.render(panel, App.compose(panel), panel.banners())
        new = panel.compose()
        assert old.tobytes() == new.tobytes(), type(screen).__name__
    panel.home()
    monkeypatch.setattr(panel, "banners", lambda: ("drive",))
    monkeypatch.setattr(panel.lite, "message", lambda *args: None)
    panel.compose()
    assert panel._banners == ("drive",) and panel._banners_on is panel.screen
    monkeypatch.setattr(panel, "banners", lambda: ())
    panel.compose()
    assert panel._banners_gone == 50


def test_debian_payload_preserves_core_helper_and_sandbox(tmp_path, monkeypatch):
    root = Path(__file__).resolve().parents[1]
    spec = importlib.util.spec_from_file_location("build_desktop", root / "tools/build_desktop.py")
    builder = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(builder)
    # Simulate permissive source directory modes on a Windows checkout without
    # changing the checkout itself. copytree otherwise preserves those modes.
    original = builder.shutil.copytree
    def permissive_copy(*args, **kwargs):
        result = original(*args, **kwargs)
        Path(result).chmod(0o777)
        return result
    monkeypatch.setattr(builder.shutil, "copytree", permissive_copy)
    builder.stage(tmp_path)
    assert tmp_path.stat().st_mode & 0o777 == 0o755
    assert all(path.stat().st_mode & 0o777 == 0o755 for path in tmp_path.rglob('*') if path.is_dir())
    helper = tmp_path / "usr/lib/quartermaster-lite-desktop/radiod.py"
    assert helper.read_bytes() == (root / "vendor/Quartermaster/packaging/radiod.py").read_bytes()
    service = (tmp_path / "usr/lib/systemd/system/quartermaster-lite-radio.service").read_text()
    assert "CapabilityBoundingSet=CAP_NET_ADMIN CAP_NET_RAW" in service
    assert "NoNewPrivileges=yes" in service and "ProtectHome=yes" in service
    assert "DynamicUser=yes" in service
    assert "User=quartermaster-lite-helper" in service
    assert "Group=quartermaster-lite-helper" in service
    assert "quartermaster-typix" not in service
    control = (tmp_path / "DEBIAN/control").read_text()
    depends = next(line for line in control.splitlines() if line.startswith("Depends: "))
    packages = {item.strip().split()[0] for item in depends.removeprefix("Depends: ").split(",")}
    assert {"ffmpeg", "python3-cryptography", "rtl-sdr", "usb-modeswitch",
            "iproute2", "ca-certificates", "adduser"} <= packages
    assert "/usr/lib/quartermaster-lite-desktop/radiod.py" in service
    assert not (tmp_path / "usr/lib/quartermaster").exists()
    assert not (tmp_path / "etc/NetworkManager").exists()
    assert not (tmp_path / "etc/pipewire").exists()
    assert not (tmp_path / "boot").exists()


def test_native_wardrive_reads_one_snapshot_and_keeps_notices_in_modals(panel, monkeypatch):
    import render_screens as sample
    sample.press(panel, "W")
    calls, notices = [], []
    original = panel.drive.status
    def status():
        calls.append(1)
        return original()
    monkeypatch.setattr(panel.drive, "status", status)
    monkeypatch.setattr(panel.screen, "notices", lambda app, state: notices.append(state))
    panel.compose()
    assert len(calls) == len(notices) == 1
    panel.push(Confirm("Stop", "Save first", "Save", lambda: None))
    panel.compose()
    assert len(calls) == len(notices) == 2


def test_desktop_shortcut_upgrade_hides_owned_legacy_id_and_preserves_foreign_files(tmp_path, monkeypatch):
    root = Path(__file__).resolve().parents[1]
    spec = importlib.util.spec_from_file_location("desktop_installer", root / "install-desktop.py")
    installer = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(installer)
    launcher = tmp_path / "quartermaster-lite-desktop"
    launcher.touch()
    monkeypatch.setattr(installer, "LAUNCHER", launcher)
    monkeypatch.setattr(installer, "APPLIANCE", tmp_path / "no-appliance")
    monkeypatch.setattr(installer, "desktop_dir", lambda: tmp_path / "Desktop")
    monkeypatch.setattr(installer.os, "geteuid", lambda: 1000)
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "data"))
    menu = tmp_path / "data/applications"
    menu.mkdir(parents=True)
    previous = menu / "quartermaster-lite.desktop"
    previous.write_text("[Desktop Entry]\nExec=old-copy\nX-QMLite-Desktop=true\n")
    installer.install("hackberry")
    assert "Hidden=true" in previous.read_text()
    assert f"Exec={launcher}" in (menu / "quartermaster-lite-desktop.desktop").read_text()
    shortcut = tmp_path / "Desktop/quartermaster-lite.desktop"
    shortcut.write_text("A shortcut owned by someone else\n")
    with pytest.raises(SystemExit, match="left untouched"):
        installer.install("uconsole")
    assert shortcut.read_text() == "A shortcut owned by someone else\n"
