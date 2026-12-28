"""Clicks, touch, notification defaults and speaker setup; no physical-radio claims."""
import json
import threading
from types import SimpleNamespace

from test_handheld import panel, tap
from test_hackberry_revision import dispatch, gesture
from qmlite import audio, preferences, touch
from quartermaster.alerts import drive_watch, recon
from quartermaster.ui.keys import Key
from quartermaster.ui.recon_screens import AlertTypes, Categories
from quartermaster.ui.screens.dialogs import Confirm, Picker, TextInput


def test_confirm_clicked_action_runs_once_and_cancel_never_runs(panel):
    calls = []
    panel.push(Confirm("Confirm", "Do this once", "OK", lambda: calls.append(1)))
    tap(panel, 500, 540)
    assert calls == [1] and not isinstance(panel.screen, Confirm)
    panel.push(Confirm("Confirm", "Do not do this", "OK", lambda: calls.append(2)))
    tap(panel, 150, 540)
    assert calls == [1] and not isinstance(panel.screen, Confirm)


def test_text_submit_and_symbols_are_direct_controls(panel):
    values = []
    screen = TextInput("Name", values.append, initial="Test", ok="Save")
    panel.push(screen)
    tap(panel, 110, 370)
    assert screen.picking
    tap(panel, 50, 366)
    assert screen.value == "Test-" and not screen.picking
    tap(panel, 550, 570)
    assert values == ["Test-"]


def test_each_alert_switch_changes_only_the_clicked_category(panel):
    panel.push(AlertTypes())
    panel.cfg["drive_alert_types"] = []
    panel.cfg["drive_alert_sounds"] = {"flock": "caw", "axon": "siren"}
    sounds = dict(panel.cfg["drive_alert_sounds"])
    for row, name in enumerate(drive_watch.TYPES[:4]):
        before = set(panel.cfg["drive_alert_types"])
        tap(panel, 610, 170 + row * 119)
        assert set(panel.cfg["drive_alert_types"]) == before | {name}
    assert panel.cfg["drive_alert_sounds"] == sounds
    tap(panel, 580, 100)
    assert set(panel.cfg["drive_alert_types"]) == set(drive_watch.TYPES)
    assert panel.cfg["drive_alert_sounds"] == sounds


def test_tone_picker_and_preview_use_the_clicked_category(panel, monkeypatch):
    heard = []
    monkeypatch.setattr(panel, "preview", heard.append)
    panel.push(AlertTypes())
    tap(panel, 590, 226)
    assert heard == ["caw"]
    tap(panel, 140, 345)  # second category's tone selector
    assert isinstance(panel.screen, Picker)
    chosen = panel.screen.options[0][0]
    tap(panel, 200, 140)
    assert panel.cfg["drive_alert_sounds"]["axon"] == chosen
    assert heard[-1] == chosen


def test_recon_category_switch_and_enable_all(panel):
    panel.push(Categories())
    panel.cfg["recon_categories"] = []
    tap(panel, 610, 170)
    assert panel.cfg["recon_categories"]
    tap(panel, 580, 100)
    assert set(panel.cfg["recon_categories"]) == set(recon.CATEGORIES)


def test_mouse_hold_is_not_a_long_press_or_swipe():
    g = touch.Gestures(lambda: [((0, 0, 100, 100), "ENTER")])
    g.feed("mouse_down", 20, 20, 1)
    assert not g.held(10)
    assert [k.name for k in g.feed("mouse_up", 22, 23, 11)] == ["ENTER"]
    g.feed("mouse_down", 20, 20, 12)
    assert not g.feed("mouse_move", 600, 20, 13)
    assert not g.feed("mouse_up", 600, 20, 14)
    assert not g.feed("wheel", 0, 8, 15)


def test_pointer_drag_scrollbar_scrolls_without_activating(panel):
    panel.open("Settings")
    g = gesture(panel)
    before = dict(panel.cfg)
    dispatch(panel, g.feed("mouse_down", 703, 90, 1))
    dispatch(panel, g.feed("mouse_move", 703, 610, 2))
    dispatch(panel, g.feed("mouse_up", 703, 610, 3))
    assert panel.screen.top > 0 and panel.cfg == before


def test_unknown_battery_is_not_drawn_and_valid_battery_remains(panel, monkeypatch):
    drawn = []
    monkeypatch.setattr(panel.lite, "_battery", lambda *args: drawn.append(args))
    panel.hw.battery = None
    panel.compose()
    assert not drawn
    panel.hw.battery = {"percent": 80, "charging": False}
    panel.compose()
    assert len(drawn) == 1


def test_defaults_do_not_overwrite_saved_categories_tones_or_mutes(tmp_path):
    path = tmp_path / "config.json"
    fresh = preferences.load(path)
    assert set(fresh["drive_alert_types"]) == set(drive_watch.TYPES)
    assert set(fresh["recon_categories"]) == set(recon.CATEGORIES)
    from quartermaster.system import config
    saved = dict(types_version=config.TYPES_VERSION, drive_alert_types=[], recon_categories=["flock"], drive_alert_mute=["axon"],
                 drive_alert_sounds={"flock": "caw"}, wifi_pause=None)
    path.write_text(json.dumps(saved))
    loaded = preferences.load(path)
    assert loaded["drive_alert_types"] == [] and loaded["recon_categories"] == ["flock"]
    assert loaded["drive_alert_mute"] == ["axon"] and loaded["drive_alert_sounds"]["flock"] == "caw"
    path.with_suffix(".json.bak").write_text(json.dumps(saved))
    path.write_text("bad JSON")
    assert preferences.load(path)["drive_alert_types"] == []
    saved.pop("types_version")
    path.write_text(json.dumps(saved))
    assert preferences.load(path)["drive_alert_types"] == config.load(path)["drive_alert_types"]


def test_only_notification_lists_differ_from_core_fresh_defaults(tmp_path):
    from quartermaster.system import config
    path = tmp_path / "config.json"
    core, lite = config.load(path), preferences.load(path)
    assert {key for key in lite if lite[key] != core.get(key)} == {"drive_alert_types", "recon_categories"}


def test_recovering_output_preserves_queued_tones_and_volume():
    pending = {"example": ("caw", "low")}
    player = SimpleNamespace(_lock=threading.Lock(), _wake=threading.Event(), failures=3, retry_at=50,
                             queue=SimpleNamespace(pending=pending))
    audio.recover_player(player)
    assert player.failures == 0 and player.retry_at == 0 and player._wake.is_set()
    assert player.queue.pending is pending and pending["example"] == ("caw", "low")


def test_speaker_screen_draws_controls_without_starting_radio_work(panel, monkeypatch):
    monkeypatch.setattr(panel.audio, "refresh", lambda app: None)
    panel.push(audio.Speakers())
    panel.compose()
    assert not panel.audio.busy
    tap(panel, 120, 515)
    assert isinstance(panel.screen, Picker) and panel.screen.title == "Alert volume"


def test_stale_callback_cannot_activate_on_another_screen(panel):
    called = []
    panel.push(Confirm("Question", "detail", "OK", lambda: called.append(True)))
    panel.compose()
    name = touch.Gestures(lambda: panel.lite.targets).hit(500, 540)
    panel.pop()
    dispatch(panel, [Key(name)])
    assert not called


def test_pointer_release_cannot_confirm_a_replacement_dialog(panel):
    called = []
    panel.push(Confirm("First", "detail", "OK", lambda: called.append(1)))
    panel.compose()
    original = panel.screen
    g = touch.Gestures(lambda: panel.lite.targets)
    g.feed("mouse_down", 500, 540, 1)
    panel.pop()
    panel.push(Confirm("Second", "different operation", "OK", lambda: called.append(2)))
    assert panel.screen is not original
    panel.compose()
    dispatch(panel, g.feed("mouse_up", 500, 540, 2))
    assert not called and isinstance(panel.screen, Confirm)


def test_audio_inventory_only_offers_audio_sinks_and_module():
    def entry(name, uuid=()):
        return {"org.bluez.Device1": dict(Name=name, Address="01:02:03:04:05:06", UUIDs=uuid)}
    tree = {"/speaker": entry(audio.MODULE_NAME), "/phone": entry("Phone"),
            "/other": entry("Audio sink", [audio.SINK_UUID])}
    assert [d["name"] for d in audio.devices(tree)] == [audio.MODULE_NAME, "Audio sink"]


def test_speaker_setup_refuses_collection_and_runs_off_ui_thread():
    entered, release = threading.Event(), threading.Event()
    backend = SimpleNamespace(discover=lambda stop: (entered.set(), release.wait(2), [])[2])
    service = audio.Audio(backend)
    callbacks, notes = [], []
    app = SimpleNamespace(wardriving=True, recon_running=False, toast=notes.append,
                          on_screen_thread=callbacks.append, dirty=False)
    service.search(app)
    assert not service.busy and notes and not entered.is_set()
    app.wardriving = False
    service.search(app)
    assert entered.wait(1) and service.busy and app._audio_busy
    release.set()
    service.thread.join(2)
    assert len(callbacks) == 1
    callbacks[0]()
    assert not service.busy and not app._audio_busy


def test_closed_audio_worker_cannot_update_ui():
    entered, release = threading.Event(), threading.Event()
    service = audio.Audio(SimpleNamespace(status=lambda: (entered.set(), release.wait(2), "ready")[2]))
    callbacks = []
    app = SimpleNamespace(on_screen_thread=callbacks.append, dirty=False)
    service.refresh(app)
    assert entered.wait(1)
    service.close()
    release.set()
    service.thread.join(2)
    assert not callbacks


def test_output_selection_matches_only_selected_speaker(monkeypatch):
    backend = audio.Backend()
    monkeypatch.setattr(backend, "sinks", lambda: [
        {"name": "unrelated", "properties": {"api.bluez5.address": "00:00:00:00:00:00"}},
        {"name": "chosen", "properties": {"api.bluez5.address": "01:02:03:04:05:06"}}])
    commands = []
    monkeypatch.setattr(audio, "run", lambda command: (commands.append(command), SimpleNamespace(returncode=0))[1])
    backend.select_output("01:02:03:04:05:06", threading.Event())
    assert commands == [["pactl", "set-default-sink", "chosen"]]


def test_discovery_stops_only_its_own_connection_even_on_failure(monkeypatch):
    import sys
    import pytest
    calls = []
    bus = SimpleNamespace(get_object=lambda service, path: path, close=lambda: calls.append("close"))
    manager = SimpleNamespace(GetManagedObjects=lambda **_: {"/org/bluez/hci0": {"org.bluez.Adapter1": {}}})
    adapter = SimpleNamespace(SetDiscoveryFilter=lambda *a, **k: calls.append("filter"),
                              StartDiscovery=lambda **k: calls.append("start"),
                              StopDiscovery=lambda **k: calls.append("stop"))
    props = SimpleNamespace(Set=lambda *a, **k: calls.append("power"))
    dbus = SimpleNamespace(SystemBus=lambda **k: (calls.append(k), bus)[1],
                           Interface=lambda obj, interface: manager if "ObjectManager" in interface else props if "Properties" in interface else adapter,
                           Dictionary=lambda value, **k: value, String=str, Boolean=bool, DBusException=RuntimeError)
    monkeypatch.setitem(sys.modules, "dbus", dbus)
    stop = SimpleNamespace(wait=lambda seconds: setattr(manager, "GetManagedObjects", lambda **k: (_ for _ in ()).throw(RuntimeError("lost service"))))
    with pytest.raises(RuntimeError, match="lost service"):
        audio.Backend().discover(stop)
    assert calls == [{"private": True}, "power", "filter", "start", "stop", "close"]


def test_output_volume_is_explicit_and_bounded(monkeypatch):
    import pytest
    backend, calls = audio.Backend(), []
    monkeypatch.setattr(audio, "run", lambda args: (calls.append(args), SimpleNamespace(returncode=0))[1])
    monkeypatch.setattr(backend, "status", lambda: "ready")
    for value in (-1, 101, True, "100"):
        with pytest.raises(ValueError):
            backend.set_volume(value)
    assert not calls
    backend.set_volume(80)
    assert calls == [["pactl", "set-sink-volume", "@DEFAULT_SINK@", "80%"]]
