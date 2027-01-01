"""Which country is asked for, and when Linux is left alone."""

import pytest

from qmradio import country, nl80211
from test_scan_nl80211 import attr, dumped

TAB = "# comment\n\nDE\t+5230+01322\tEurope/Berlin\tmost of Germany\nUS\t+404251-0740023\tAmerica/New_York\nxx\t+0\tBad/Zone\n"


@pytest.fixture
def tab(tmp_path):
    found = tmp_path / "zone.tab"
    found.write_text(TAB)
    return found


class Linux:
    """Applies what it is asked for, after `slow` looks."""

    def __init__(self, now, slow=0, obeys=True):
        self.now, self.slow, self.obeys, self.asked, self.next = now, slow, obeys, [], None

    def request(self, command, code):
        assert command == "country"
        self.asked.append(code)
        self.next = code

    def dump(self, command):
        if self.next and self.obeys:
            self.slow -= 1
            if self.slow < 0:
                self.now = self.next
        yield dumped(attr(nl80211.A_ALPHA2, self.now.encode() + b"\0"))


def apply(linux, **cfg):
    return country.apply(linux, linux, cfg, settle=lambda seconds: None)


@pytest.mark.parametrize("zone, code", [("Europe/Berlin", "DE"), ("America/New_York", "US"), ("UTC", ""), ("", ""), ("Bad/Zone", "")])
def test_zone_to_country(tab, zone, code):
    assert country.from_zone(zone, tab) == code


def test_without_a_table_there_is_no_guess(tmp_path):
    assert country.from_zone("Europe/Berlin", tmp_path / "none") == ""


def test_where_the_zone_comes_from(tmp_path):
    place = tmp_path / "zoneinfo" / "Europe" / "Berlin"
    place.parent.mkdir(parents=True)
    place.touch()
    link, text = tmp_path / "localtime", tmp_path / "timezone"
    link.symlink_to(place)
    text.write_text("America/New_York\n")
    assert country.zone(link, text, {"TZ": ":Asia/Tokyo"}) == "Asia/Tokyo"
    assert country.zone(link, text, {"TZ": "UTC"}) == "Europe/Berlin"
    assert country.zone(text, text, {}) == "America/New_York"
    assert country.zone(text, tmp_path / "none", {}) == ""


def test_an_explicit_choice_beats_the_guess(monkeypatch):
    monkeypatch.setattr(country, "from_zone", lambda: "DE")
    assert country.wanted({}) == ("DE", True)
    assert country.wanted({"country": "US"}) == ("DE", True), "a default nobody chose is not a choice"
    assert country.wanted({"country": "US", "country_set": True}) == ("US", False)
    assert country.wanted({"country": "us", "country_set": True}) == ("", False)


def test_a_guess_never_replaces_a_country_linux_has(monkeypatch):
    monkeypatch.setattr(country, "from_zone", lambda: "DE")
    linux = Linux("FR")
    assert apply(linux) == "FR" and linux.asked == []
    for unset in ("00", ""):
        linux = Linux(unset)
        assert apply(linux) == "DE" and linux.asked == ["DE"]


def test_a_choice_replaces_it_and_is_waited_for():
    linux = Linux("FR", slow=3)
    assert apply(linux, country="US", country_set=True) == "US" and linux.asked == ["US"]
    assert apply(linux, country="US", country_set=True) == "US" and linux.asked == ["US"], "asked once is enough"


def test_what_linux_applies_is_told_not_what_was_asked():
    linux = Linux("FR", obeys=False)
    assert apply(linux, country="US", country_set=True) == "FR"


def test_no_guess_no_question(monkeypatch):
    monkeypatch.setattr(country, "from_zone", lambda: "")
    linux = Linux("00")
    assert apply(linux) == "00" and linux.asked == []


@pytest.mark.parametrize("now, cfg, title, words", [
    ("US", {"country": "US", "country_set": True}, "Channels for country US", "one list"),
    ("00", {"country": "US", "country_set": True}, "Linux did not take country US", "wireless-regdb"),
    ("00", {"country": "", "country_set": True}, "Wi-Fi country not set", "Choose your country")])
def test_hardware_tells_an_unset_country_from_a_refused_one(now, cfg, title, words):
    from types import SimpleNamespace
    from qmradio.app import ScanApp
    card, = ScanApp.scan_cards(SimpleNamespace(scan_problem="", scan_country=now, cfg=cfg), [])
    assert card["title"] == title and words in card["detail"]


def test_settings_offer_only_what_works_with_the_scanner():
    from types import SimpleNamespace
    from qmradio.app import SPARE, ScanApp
    items = [(None, "DEEP SCAN", None, ""), ("deep_scan", "USB monitor mode", [(False, "Off")], "old"),
             ("deep_scan_all", "All adapters listen", [], ""), ("radio_tuning", "Radio tuning", [], "")]
    assert ScanApp.scan_items(SimpleNamespace(scan_problem=""), items) == [
        items[0], ("deep_scan", "USB monitor mode", [(False, "Off")], SPARE)]
    assert ScanApp.scan_items(SimpleNamespace(scan_problem="gone"), items) == items


def keeper(linux, clock=lambda: 0.0, **cfg):
    found = country.Keeper(cfg, clock=clock)
    found.start(linux, linux)
    return found


@pytest.fixture(autouse=True)
def quick(monkeypatch):
    monkeypatch.setattr(country.time, "sleep", lambda seconds: None)


def test_a_country_that_linux_drops_during_a_drive_is_put_back():
    """A TypixDeck starts as CN and is US only while its router says so. Losing the router took 6 GHz away."""
    linux = Linux("US")
    kept = keeper(linux, country="US", country_set=True)
    assert linux.asked == [] and not kept.hold(linux, linux)
    for times in (1, 2, 3):
        linux.now, linux.next = "CN", None
        assert kept.hold(linux, linux) and linux.now == "US" and linux.asked == ["US"] * times
    assert not kept.hold(linux, linux) and kept.restored == 3


def test_a_country_that_linux_refuses_is_not_asked_for_all_the_time():
    now = [0.0]
    linux = Linux("CN", obeys=False)
    kept = keeper(linux, lambda: now[0], country="US", country_set=True)
    linux.asked.clear()
    for now[0] in range(0, 60):
        assert not kept.hold(linux, linux)
    assert linux.asked == ["US", "US"]


def test_without_a_choice_the_country_of_the_start_is_kept(monkeypatch):
    monkeypatch.setattr(country, "from_zone", lambda: "US")
    linux = Linux("DE")
    kept = keeper(linux)
    linux.now, linux.next = "CN", None
    assert kept.hold(linux, linux) and linux.now == "DE"
    linux = Linux("00")
    kept = keeper(linux)
    linux.now, linux.next = "00", None
    assert kept.hold(linux, linux) and linux.now == "US"
    monkeypatch.setattr(country, "from_zone", lambda: "")
    assert not keeper(Linux("00")).hold(linux, linux)
