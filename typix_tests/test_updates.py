"""Settings, Check for updates: from the row to the moment the app closes for the install."""
import pytest

from qmupdate import client, page, releases
from quartermaster.ui.keys import Key
from tools.render_typix import build

OFFER = releases.Offer("quartermaster-typix", "0.1.8~preview1", "file", "url", 5_400_000, "0" * 64, "2027-01-02",
                       "## New\n- Faster scans\n")


@pytest.fixture
def app(tmp_path, monkeypatch):
    app = build(tmp_path)
    answers = {"look": lambda *a: ("0.1.7~preview1", OFFER, "")}
    monkeypatch.setattr(client, "look", lambda *a: answers["look"](*a))
    app.answers = answers
    yield app
    app.shutdown()


def settle(app):
    import time
    until = time.monotonic() + 5
    while app.release_state == "busy" and time.monotonic() < until:
        for call in list(app._calls):
            app._calls.remove(call)
            call()
        time.sleep(0.01)
    assert app.release_state != "busy"


def open_page(app):
    app.open("Settings")
    row = next(i for i, item in enumerate(app.screen.items) if item[0] == "check_updates")
    assert app.screen.value(app, "check_updates") == "v" + app.release
    app.screen.index = row
    app.screen.handle(Key("ENTER"), app)
    assert isinstance(app.screen, page.Updates)
    app.compose()
    settle(app)
    app.compose()


def test_settings_offer_the_update_and_the_app_closes_for_it(app):
    open_page(app)
    assert app.release_state == "ready"
    app.running = True
    app.screen.handle(Key("ENTER"), app)
    assert not app.running and app.update_to == "0.1.8~preview1"
    ran = []
    real, client.hand_over = client.hand_over, lambda *a: ran.append(a)
    try:
        page.hand_over(app, ["--window"])
    finally:
        client.hand_over = real
    assert ran == [("quartermaster-typix", "0.1.7", "0.1.8~preview1", ["--window"])]


def test_an_update_waits_for_a_running_drive(app):
    app.start_wardrive(ask=False)
    try:
        open_page(app)
        app.running = True
        app.screen.handle(Key("ENTER"), app)
        assert app.running and app.update_to is None
        assert "Stop and save" in app.toast_text
    finally:
        app.stop_wardrive()


@pytest.mark.parametrize("answer, state", [
    (lambda *a: ("0.1.8", None, ""), "latest"), (lambda *a: ("0.1.7", OFFER, "Log out first."), "blocked"),
    (lambda *a: 1 / 0, "failed")])
def test_other_answers_never_close_the_app(app, answer, state):
    app.answers["look"] = answer
    open_page(app)
    assert app.release_state == state
    app.running = True
    app.screen.handle(Key("ENTER"), app)
    assert app.running and app.update_to is None
    settle(app)
    app.compose()


def test_being_offline_is_said(app):
    def offline(*a):
        raise releases.Offline("Could not reach GitHub. Is Wi-Fi connected?")
    app.answers["look"] = offline
    open_page(app)
    assert app.release_state == "failed" and "Wi-Fi" in app.release_words


def test_without_an_update_nothing_is_handed_over(app):
    page.hand_over(app, [])


def test_the_app_tells_how_the_update_went(app, monkeypatch):
    monkeypatch.setenv(client.RESULT, '{"ok": true, "text": "Updated to version 0.1.8."}')
    app.booted()
    assert app.toast_text == "Updated to version 0.1.8."


def buttons(app):
    """The places on the screen that lead to the Updates page."""
    image = app.compose()
    assert image.size == (1024, 768)
    return [box for box, name in app.lite.targets if app.lite.callbacks.get(name) == app.open_updates]


def test_every_page_has_a_way_to_update(app):
    assert len(buttons(app)) == 1, "Home"
    for name in ("Wardrive", "Recon", "Radio", "Hardware", "Logs", "Stats", "Node", "Settings"):
        app.navigate(name)
        found = buttons(app)
        assert len(found) == (2 if name == "Settings" else 1), name
        assert all(x1 - x0 >= 170 and y1 - y0 >= 40 for x0, y0, x1, y1 in found), "large enough for a finger"
        app.home()
    assert page.words(app) == ("Check for updates", False)
    app.open("Settings")
    app.open_updates()
    settle(app)
    depth = len(app.stack)
    app.open_updates()
    settle(app)
    assert len(app.stack) == depth, "a second tap asks again on the same page"
    assert page.words(app) == ("Update to 0.1.8", True) and page.words(app, True) == ("Get 0.1.8", True)


def test_the_more_menu_leads_there_too(app):
    from qmlite import controls
    controls.actions(app.lite, app, app.screen)
    key, label, _ = app.screen.options[-1]
    assert label == "Check for updates"
    app.screen.index = len(app.screen.options) - 1
    app.screen.handle(Key("ENTER"), app)
    assert isinstance(app.screen, page.Updates)
    settle(app)


def looks(app, count):
    """Runs the watch for a number of rounds. Returns how long it waited before each."""
    waited = []

    def wait(seconds):
        waited.append(seconds)
        for call in list(app._calls):
            app._calls.remove(call)
            call()
        return len(waited) > count
    app._watch_updates(wait)
    return waited


def test_a_newer_version_is_told_once_and_then_stays_on_the_button(app):
    assert looks(app, 2) == [page.FIRST_LOOK, page.NEXT_LOOK, page.NEXT_LOOK]
    assert app.release_news == "0.1.8" and "0.1.8" in app.toast_text
    app.toast_text = ""
    looks(app, 1)
    assert app.toast_text == "" and app.release_news == "0.1.8"
    app.answers["look"] = lambda *a: ("0.1.8", None, "")
    looks(app, 1)
    assert app.release_news == ""


def test_the_watch_is_silent_offline_and_while_recording(app, monkeypatch):
    def offline(*a):
        raise releases.Offline("no")
    asked, good = [], app.answers["look"]
    app.answers["look"] = offline
    assert looks(app, 2)[1:] == [page.TRY_AGAIN] * 2
    app.answers["look"] = lambda *a: asked.append(1) or good(*a)
    app.cfg["update_watch"] = "ask"
    looks(app, 2)
    app.cfg["update_watch"] = "auto"
    app.start_wardrive(ask=False)
    try:
        looks(app, 2)
    finally:
        app.stop_wardrive()
    assert asked == [] and app.release_news == ""


def test_the_choice_is_kept(app, tmp_path, monkeypatch):
    from quartermaster.system import config
    monkeypatch.setattr(config, "PATH", tmp_path / "kept.json")
    monkeypatch.setattr(config, "DEFAULTS", dict(config.DEFAULTS))
    page.remember(app.cfg, config)
    app.open("Settings")
    row = next(i for i, item in enumerate(app.screen.items) if item[0] == "update_watch")
    assert app.screen.value(app, "update_watch") == "By itself"
    app.screen.index = row
    app.screen.handle(Key("RIGHT"), app)
    assert app.cfg["update_watch"] == "ask" and app.screen.value(app, "update_watch") == "When I ask"
    config.save(app.cfg, config.PATH)
    cfg = config.load(config.PATH)
    page.remember(cfg, config)
    assert cfg["update_watch"] == "ask"
    monkeypatch.setattr(config, "PATH", tmp_path / "none.json")
    page.remember(cfg, config)
    assert cfg["update_watch"] == "auto"


def test_every_step_of_the_update_window_fits_both_screens():
    from qmupdate import window
    for size in ((1024, 768), (720, 720)):
        for step in ("check", "download", "verify", "close", "install"):
            progress = window.Progress()
            progress.report({"step": step, "done": 5, "size": 10})
            assert window.picture(progress, "0.1.7", "0.1.8", size, 3.0).size == size
        for worked in (True, False):
            progress = window.Progress()
            progress.finish(worked, "A long reason. " * 20)
            assert window.picture(progress, "0.1.7", "0.1.8", size).size == size
