"""Updating from inside the app: which release counts, what the root service accepts, and what the person is told."""
import hashlib
import io
import json
import socket
import threading
import types
import urllib.error

import pytest

from qmupdate import client, page, releases, service, window

TYPIX, DESKTOP = releases.PACKAGES
BODY = b"a package" * 9000


def release(tag, name, body=BODY, **changes):
    asset = {"name": name, "size": len(body), "digest": "sha256:" + hashlib.sha256(body).hexdigest(), "state": "uploaded",
             "browser_download_url": "https://github.com/%s/releases/download/%s/%s" % (releases.REPOSITORY, tag, name)}
    asset.update(changes)
    return {"tag_name": tag, "draft": False, "prerelease": True, "published_at": "2027-01-02T10:00:00Z",
            "body": "## New\n- **Faster** [scans](https://example.org)\n## Install\n- Run this", "assets": [asset]}


def typix(version, **changes):
    return release("v%s-typix-preview.1" % version, "%s_%s.preview1_all.deb" % (TYPIX, version), **changes)


def desktop(version, **changes):
    return release("v%s-desktop-preview.1" % version, "%s_%s_all.deb" % (DESKTOP, version), **changes)


def github(*listing, body=BODY):
    return lambda url, accept: io.BytesIO(json.dumps(listing).encode() if url == releases.LISTING else body)


def test_versions_sort_as_the_package_manager_sorts_them():
    order = ["0.1.6~preview1", "0.1.6.preview2", "0.1.6", "0.1.7~preview1", "0.1.10", "1.0.0"]
    assert sorted(order, key=releases.version_key) == order
    assert releases.version_key("0.1.7~preview1") == releases.version_key("0.1.7.preview1")
    assert [releases.version_key(bad) for bad in ("", "1.2", "v1.2.3", "1.2.3; reboot", "01.2.3", None, 3)] == [None] * 7


def test_each_app_finds_its_own_newest_release_among_both():
    listing = [desktop("0.1.9"), typix("0.1.8"), typix("0.1.7"), desktop("0.1.5")]
    assert releases.newest(TYPIX, "0.1.7~preview1", github(*listing)).version == "0.1.8~preview1"
    assert releases.newest(DESKTOP, "0.1.7", github(*listing)).version == "0.1.9"
    assert releases.newest(TYPIX, "0.1.8~preview1", github(*listing)) is None
    assert releases.newest(DESKTOP, "0.2.0", github(*listing)) is None


@pytest.mark.parametrize("bad", [
    {"digest": None}, {"digest": "sha256:12"}, {"size": 0}, {"size": releases.MAX_PACKAGE + 1}, {"size": True},
    {"state": "starter"}, {"browser_download_url": "https://github.com/someone/else/releases/download/x/y.deb"}])
def test_a_release_that_cannot_be_checked_is_not_offered(bad):
    assert releases.newest(TYPIX, "0.1.6", github(typix("0.1.8", **bad), typix("0.1.7"))).shown == "0.1.7"


def test_drafts_and_odd_answers_are_left_out():
    draft = dict(typix("0.1.9"), draft=True)
    assert releases.newest(TYPIX, "0.1.6", github(draft, None, {"draft": False}, dict(typix("0.2.0"), assets=None))) is None
    for answer in (b"<html>", b'{"message": "Not Found"}'):
        with pytest.raises(releases.ReleaseError, match="could not be read"):
            releases.newest(TYPIX, "0.1.6", lambda url, accept: io.BytesIO(answer))


def test_a_download_that_differs_from_the_release_is_refused():
    offer = releases.newest(TYPIX, "0.1.6", github(typix("0.1.8")))
    sink = io.BytesIO()
    releases.download(offer, sink, opener=github())
    assert sink.getvalue() == BODY
    for body in (BODY[:-1], b"X" + BODY[1:], BODY + b"more"):
        with pytest.raises(releases.ReleaseError, match="Nothing was installed"):
            releases.download(offer, io.BytesIO(), opener=github(body=body))


def test_only_github_over_https_is_followed():
    for good in ("https://github.com/a", "https://release-assets.githubusercontent.com/x?sig=1"):
        assert releases.safe(good) == good
    for bad in ("http://github.com/a", "https://github.com.evil.example/a", "https://github.com@evil.example/",
                "https://github.com:8443/a", "file:///etc/passwd", "https://evil.example/", "https://github.com/\n"):
        with pytest.raises(releases.ReleaseError):
            releases.safe(bad)


@pytest.mark.parametrize("error, words", [
    (urllib.error.URLError("no route"), "Is Wi-Fi connected"), (TimeoutError(), "Is Wi-Fi connected"),
    (urllib.error.HTTPError("u", 403, "limit", {}, None), "limiting"),
    (urllib.error.HTTPError("u", 502, "bad", {}, None), "error 502")])
def test_network_trouble_has_words(error, words):
    def opener(url, accept):
        raise error
    with pytest.raises(releases.ReleaseError, match=words):
        releases.newest(TYPIX, "0.1.6", opener)


class Linux:
    """dpkg, apt and pgrep as the service sees them."""

    def __init__(self, version="0.1.7~preview1", open_for=0, apt=0, says="E: no space left", names=None):
        self.version, self.open_for, self.result, self.says = version, open_for, apt, says
        self.names = names or {"Package": TYPIX, "Version": "0.1.8~preview1", "Architecture": "all"}
        self.ran, self.installed = [], None

    def __call__(self, *command, **extra):
        self.ran.append(command)
        answer = lambda code=0, text="": types.SimpleNamespace(returncode=code, stdout=text)
        if command[0] == "dpkg-query":
            return answer(0, "installed " + self.version) if self.version else answer(1)
        if command[0] == "pgrep":
            self.open_for -= 1
            return answer(0 if self.open_for >= 0 else 1)
        if command[0] == "dpkg-deb":
            return answer(0, self.names[command[3]] + "\n")
        assert command[0] == "apt-get"
        if self.result == 0:
            with open(command[-1], "rb") as package:
                self.installed = package.read()
            self.version = self.names["Version"]
        return answer(self.result, "Reading package lists...\n" + self.says)


def ask(tmp_path, linux, request, listing=None, body=BODY, **extra):
    """One exchange with the service over a real socket."""
    here, there = socket.socketpair()
    options = dict(run=linux, opener=github(*(listing or [typix("0.1.8")]), body=body), folder=tmp_path, etc=tmp_path,
                   sleep=lambda s: None, **extra)
    worker = threading.Thread(target=service.serve, args=(there, TYPIX), kwargs=options)
    worker.start()
    with here:
        here.sendall(json.dumps(request).encode() + b"\n")
        said = []
        with here.makefile("rb") as lines:
            for line in lines:
                said.append(json.loads(line))
                if "ok" in said[-1]:
                    break
    worker.join(5)
    there.close()
    assert not worker.is_alive()
    return said


def test_an_update_is_fetched_checked_and_installed_after_the_app_closed(tmp_path):
    linux = Linux(open_for=3)
    said = ask(tmp_path, linux, {"cmd": "install", "version": "0.1.8~preview1"})
    steps = [line["step"] for line in said if "step" in line]
    assert [s for i, s in enumerate(steps) if i == 0 or steps[i - 1] != s] == ["check", "download", "verify", "close", "install"]
    assert said[-1] == {"ok": True, "version": "0.1.8~preview1"}
    assert linux.installed == BODY
    apt = linux.ran.index(next(c for c in linux.ran if c[0] == "apt-get"))
    assert sum(c[0] == "pgrep" for c in linux.ran[:apt]) == 4
    assert "DPkg::Lock::Timeout=300" in linux.ran[apt]
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("request_, words", [
    ({"cmd": "install", "version": "0.1.9"}, "came out meanwhile"), ({"cmd": "install", "version": "x; reboot"}, "understand"),
    ({"cmd": "install", "version": ["0.1.8"]}, "understand"), ({"cmd": "run", "version": "0.1.8"}, "understand"),
    ([], "understand"), (None, "understand")])
def test_nothing_else_can_be_asked_of_it(tmp_path, request_, words):
    linux = Linux()
    assert words in ask(tmp_path, linux, request_)[-1]["text"]
    assert not any(command[0] == "apt-get" for command in linux.ran)


def test_it_never_goes_back_to_an_older_version(tmp_path):
    for version in ("0.1.8~preview1", "0.1.8", "0.2.0"):
        linux = Linux(version)
        assert "already have" in ask(tmp_path, linux, {"cmd": "install", "version": "0.1.8~preview1"})[-1]["text"]
        assert linux.installed is None


def test_what_stops_an_update_is_said_and_nothing_is_installed(tmp_path):
    wanted = {"cmd": "install", "version": "0.1.8~preview1"}
    cases = [(Linux(None), {}, "not installed from the package"), (Linux(), {"body": b"Z" * len(BODY)}, "not the file"),
             (Linux(names={"Package": "other", "Version": "0.1.8~preview1", "Architecture": "all"}), {}, "wrong package"),
             (Linux(apt=100), {}, "E: no space left")]
    for linux, extra, words in cases:
        assert words in ask(tmp_path, linux, wanted, **extra)[-1]["text"]
        assert linux.installed is None
    clock = iter(range(0, 100000, 10))
    said = ask(tmp_path, Linux(open_for=10**6), wanted, clock=lambda: next(clock))
    assert "still open" in said[-1]["text"]
    (tmp_path / TYPIX).mkdir()
    (tmp_path / TYPIX / "appliance").write_text("")
    assert "image" in ask(tmp_path, Linux(), wanted)[-1]["text"]


def test_leaving_stops_a_download_but_not_an_install(tmp_path):
    class Left:
        def __init__(self, after):
            self.after, self.said = after, []

        def settimeout(self, seconds):
            pass

        def makefile(self, mode):
            return io.BytesIO(b'{"cmd": "install", "version": "0.1.8~preview1"}\n')

        def sendall(self, data):
            self.said.append(json.loads(data))
            if self.said[-1].get("step") == self.after:
                self.sendall = self.gone

        def gone(self, data):
            raise BrokenPipeError

    for after, happens in (("check", False), ("install", True)):
        linux = Linux()
        try:
            service.serve(Left(after), TYPIX, run=linux, opener=github(typix("0.1.8")), folder=tmp_path, etc=tmp_path)
        except service.Gone:
            pass
        assert (linux.installed is not None) is happens
        assert not service.installing


def test_the_service_only_starts_under_systemd(capsys):
    assert service.main([TYPIX]) == 2 and service.main([]) == 2
    assert "systemd" in capsys.readouterr().err


def test_the_app_says_why_this_user_cannot_install(tmp_path, monkeypatch):
    assert "not running" in client.blocked(str(tmp_path / "none"))

    def refuse(*args):
        raise PermissionError
    monkeypatch.setattr(client, "connect", refuse)
    assert "Log out" in client.blocked()
    assert client.install("0.1.8", lambda said: None) == (False, client.DENIED)
    monkeypatch.undo()
    worked, words = client.install("0.1.8", lambda said: None, str(tmp_path / "none"))
    assert not worked and "Check the version" in words


def test_the_outcome_reaches_the_app_that_opens_again(monkeypatch):
    monkeypatch.delenv(client.RESULT, raising=False)
    assert client.result() is None
    ran = []
    monkeypatch.setenv(client.RESULT, "")
    client.reopen(TYPIX, ["--window"], True, "Updated to version 0.1.8.", execute=lambda *a: ran.append(a))
    assert ran == [("/usr/bin/quartermaster-typix", ["/usr/bin/quartermaster-typix", "--window"])]
    assert client.result() == (True, "Updated to version 0.1.8.")
    assert client.result() is None
    monkeypatch.setenv(client.RESULT, "[broken")
    assert client.result() is None


@pytest.fixture
def signals(monkeypatch):
    monkeypatch.setattr(window.signal, "signal", lambda *a: None)


def test_the_window_shows_each_step_and_opens_the_app_again(signals):
    shown, reopened = [], []

    class Display:
        def show(self, picture):
            shown.append(picture.size)

        def close(self):
            shown.append("closed")

    def install(version, tell):
        for said in ({"step": "download", "done": 5, "size": 10}, {"step": "verify"}, {"step": "nonsense"},
                     {"step": "install"}):
            tell(said)
        return True, "Updated to version 0.1.8."
    assert window.main([DESKTOP, "0.1.7", "0.1.8", "--", "--window"], install=install, linger=(0, 0),
                       reopen=lambda *a: reopened.append(a), screen=lambda *a: (Display(), (720, 720))) == 0
    assert reopened == [(DESKTOP, ["--window"], True, "Updated to version 0.1.8.")]
    assert shown[-1] == "closed" and set(shown[:-1]) == {(720, 720)}


def test_an_update_works_without_a_picture(capsys, signals):
    reopened = []

    def broken(*args):
        raise OSError("no screen")
    code = window.main([DESKTOP, "0.1.7", "0.1.8"], install=lambda version, tell: (False, "GitHub is away."),
                       reopen=lambda *a: reopened.append(a), screen=broken, linger=(0, 0))
    assert code == 1 and reopened == [(DESKTOP, [], False, "GitHub is away.")]


def test_the_bar_only_grows_and_never_claims_to_be_done():
    now = [0.0]
    progress = window.Progress(clock=lambda: now[0])
    seen = [progress.share]
    for said in ({"step": "download", "done": 0, "size": 100}, {"step": "download", "done": 50, "size": 100},
                 {"step": "download", "done": 100, "size": 100}, {"step": "verify"}, {"step": "close"}, {"step": "install"}):
        progress.report(said)
        seen.append(progress.share)
    for now[0] in (10, 60, 600, 6000):
        seen.append(progress.share)
    assert seen == sorted(seen) and seen[-1] < 1
    progress.finish(True, "Updated.")
    assert progress.share == 1 and progress.line == "Updated."


def test_notes_become_short_points_without_the_install_part():
    notes = ("Intro\n## New\n- **6 GHz works.** See [the guide](https://x).\n* `qmmon0` stays quiet\n- A snake_case name\n"
             "## Install or update\n- Run sudo apt\n")
    assert page.highlights(notes) == ["6 GHz works. See the guide.", "qmmon0 stays quiet", "A snake_case name"]
    assert page.highlights("") == []
