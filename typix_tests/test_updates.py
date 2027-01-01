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
