"""Regressions for touchscreen lists and handheld radio controls."""
from types import SimpleNamespace

from test_handheld import panel, tap
from qmlite import appliance, touch
from quartermaster.ui import radio_screens
from quartermaster.ui.screens import homewifi
from quartermaster.ui.keys import Key
from qmlite import region
import threading


def dispatch(app, events):
    for key in app.lite.translate(events, app):
        app.screen.handle(key, app)


def gesture(app):
    app.compose()
    return touch.Gestures(lambda: app.lite.targets, lambda: app.lite.scroll)


def test_touch_swipe_scrolls_viewport_without_changing_settings(panel):
    panel.open("Settings")
    before = dict(panel.cfg)
    g = gesture(panel)
    g.feed("down", 280, 470, 1)
    dispatch(panel, g.feed("move", 280, 262, 1.2))
    assert panel.screen.top == 4
    assert not g.feed("up", 280, 262, 1.3)
    assert panel.cfg == before
    assert not g.held(5)


def test_scrollbar_drag_reaches_both_ends_without_wrap(panel):
    panel.open("Settings")
    g = gesture(panel)
    dispatch(panel, g.feed("down", 702, 90, 1))
    dispatch(panel, g.feed("move", 702, 900, 1.1))
    assert panel.screen.top == len(panel.screen.items) - panel.screen.VISIBLE
    g.feed("up", 702, 900, 1.2)
    g = gesture(panel)
    dispatch(panel, g.feed("wheel", 0, -20, 2))
    assert panel.screen.top == len(panel.screen.items) - panel.screen.VISIBLE
    dispatch(panel, g.feed("wheel", 0, 1000, 3))
    assert panel.screen.top == 0
    assert panel.screen.items[panel.screen.index][0] is not None


def test_drag_out_and_back_never_opens_a_row(panel):
    panel.open("Settings")
    g = gesture(panel)
    screen = panel.screen
    g.feed("down", 270, 155, 1)
    dispatch(panel, g.feed("move", 270, 400, 1.1))
    assert not g.feed("up", 270, 155, 1.2)
    assert screen is panel.screen


def test_old_scroll_cannot_move_successor(panel):
    panel.open("Settings")
    gesture(panel)
    panel.pop()
    dispatch(panel, [Key("LIST_TOP", "30")])
    assert panel.screen.index == 0


def test_handheld_settings_keep_usb_lora_and_remove_cardputer_pins():
    screen = appliance.HandheldSettings(utilities=False)
    items = {key: (choices, help_line) for key, _, choices, help_line in screen.items if key}
    assert "lora" in items
    assert not {"top_usb", "top_port", "gps_power", "top_board", "top_board_status",
                "top_module", "usb_warn_ma", "system_clock"} & items.keys()
    keys = [key for key, _, _, _ in screen.items if key]
    assert len(keys) == len(set(keys))
    assert "/dev/ttyS0" not in dict(items["gps_source"][0])
    assert "Cap" not in items["gps_source"][1]
    assert "USB" in items["lora"][1]


def test_radio_rows_have_direct_touch_actions(panel, monkeypatch):
    panel.push(radio_screens.RadioMenu())
    chosen = []
    monkeypatch.setattr(radio_screens, "open_entry", lambda app, name: chosen.append(name))
    shown = radio_screens.entries(panel)
    for i, entry in enumerate(shown):
        panel.screen.index = i
        panel.compose()
        tap(panel, 360, 110 + 128 * (i - panel.screen.top))
        assert chosen[-1] == entry[0]
    assert panel.screen.top == len(shown) - 4
    assert panel.lite.scroll is not None


def test_wifi_list_can_open_password_without_tab(panel, monkeypatch):
    service = SimpleNamespace(view={"networks": [{"ssid": "Test access point", "signal": 80, "security": "psk"}],
                                    "saved": [], "status": {"state": "disconnected", "ssid": "", "address": ""}},
                              busy="", refresh=lambda: None, take_result=lambda: None)
    monkeypatch.setattr(panel, "home_wifi", lambda: service)
    screen = homewifi.HomeWifi()
    panel.push(screen)
    seen = []
    monkeypatch.setattr(screen, "handle", lambda key, app: seen.append((screen.index, key.name)))
    tap(panel, 350, 148)
    assert seen == [(0, "ENTER")]


def test_country_apply_does_not_block_ui_and_runs_only_fixed_command(monkeypatch):
    called, callbacks = [], []
    entered, release = threading.Event(), threading.Event()
    def run(command, **kwargs):
        called.append((command, kwargs))
        entered.set()
        assert release.wait(2)
        return SimpleNamespace(returncode=0)
    monkeypatch.setattr(region.subprocess, 'run', run)
    app = SimpleNamespace(wardriving=False, recon_running=False, toast=lambda *a, **k: None,
                          on_screen_thread=callbacks.append)
    region.apply(app, 'GB')
    assert entered.wait(1) and app._region_busy
    assert called[0][0] == ['sudo', '-n', str(region.HELPER), 'GB']
    assert 'shell' not in called[0][1]
    release.set()
    import time
    until = time.monotonic() + 2
    while not callbacks and time.monotonic() < until:
        time.sleep(.01)
    assert len(callbacks) == 1
    callbacks[0]()
    assert not app._region_busy


def test_country_never_applies_during_collection_or_for_invalid_input(monkeypatch):
    monkeypatch.setattr(region.subprocess, 'run', lambda *a, **k: (_ for _ in ()).throw(AssertionError('executed')))
    app = SimpleNamespace(wardriving=True, recon_running=False, toast=lambda *a, **k: None)
    region.apply(app, 'US')
    app.wardriving = False
    for code in ('01', 'us', 'US;id', 'US\n', '', 'USA'):
        region.apply(app, code)
    assert not getattr(app, '_region_busy', False)


def test_hardware_screen_scrolls_without_selecting_a_card(panel):
    panel.open('Hardware')
    g = gesture(panel)
    before = panel.screen.top
    if panel.lite.scroll:
        dispatch(panel, g.feed('wheel', 0, -1, 1))
        assert panel.screen.top == before + 1
    assert not hasattr(panel.screen, 'index')


def test_first_boot_country_picker_names_the_action_and_accepts_touch(panel, monkeypatch):
    from quartermaster.ui.screens.dialogs import Picker
    from quartermaster.system.config import COUNTRIES
    monkeypatch.setattr(region, 'HELPER', SimpleNamespace(is_file=lambda: True))
    panel.cfg['country_set'] = False
    panel._region_offered = False
    chosen, headers = [], []
    monkeypatch.setattr(panel, 'change', lambda key, value: chosen.append((key, value)))
    original = panel.lite.header
    def header(c, app, title, **kwargs):
        headers.append(title)
        return original(c, app, title, **kwargs)
    monkeypatch.setattr(panel.lite, 'header', header)
    panel.compose()
    assert isinstance(panel.screen, Picker)
    assert headers[-1] == 'Your radio country'
    assert '01' not in [option[0] for option in panel.screen.options]
    tap(panel, 250, 140)
    assert chosen == [('country', COUNTRIES[0][0])]


def test_saved_wifi_forget_is_a_distinct_touch_action(panel, monkeypatch):
    screen = homewifi.HomeWifi()
    panel.push(screen)
    seen = []
    monkeypatch.setattr(screen, 'handle', lambda key, app: seen.append((screen.index, key.name)))
    tap(panel, 620, 148)
    assert seen == [(0, 'D')]
