"""The moving channel picture and the surfaces around it, without a radio or a screen."""
from types import SimpleNamespace

from PIL import ImageChops
import pytest

from qmlite import live, render
from quartermaster.ui import gfx
from quartermaster.ui.gfx import BAND_COLOR, SURFACE, Canvas


@pytest.fixture(params=sorted(gfx.THEMES))
def theme(request):
    gfx.set_theme(request.param)
    yield request.param
    gfx.set_theme("dark")


def placed(survey, now=100.0, box=(20, 20, 628, 200)):
    c = Canvas((660, 220))
    c.rect((0, 0, 660, 220), fill=SURFACE)
    part = live.Spectrum()
    part.place(c, box, survey, now)
    return c, part


def near(pixel, color, off=90):
    return sum(abs(a - b) for a, b in zip(pixel, color)) < off


def test_every_channel_of_every_band_has_a_place_of_its_own():
    _, part = placed(live.sample_survey())
    spots = [part.where[f] for band in live.BANDS for f in live.PLAN[band]]
    assert len(spots) == 11 + 25 + 59
    for (x, wide, _), (after, _, _) in zip(spots, spots[1:]):
        assert x + wide <= after
    assert spots[-1][0] + spots[-1][1] <= 608


def test_each_band_keeps_its_color(theme):
    c, part = placed(live.sample_survey())
    for freq, band in ((2437, "2.4"), (5180, "5"), (6135, "6")):
        x, wide, found = part.where[freq]
        assert found == band
        column = [c.image.getpixel((20 + x + wide // 2, y)) for y in range(20, 180)]
        ink = c.hue(BAND_COLOR[band])
        assert min(sum(abs(a - b) for a, b in zip(p, ink)) for p in column) < 200


def test_it_moves_between_pages_and_only_inside_its_own_area():
    c, part = placed(live.sample_survey())
    assert c.image.info["live"] == ((part, 20, 20),)
    first, later = part.frame(100.1), part.frame(103.0)
    assert first.size == later.size == part.size == (608, 180)
    assert ImageChops.difference(first, later).getbbox() is not None


def test_a_quiet_moment_never_fails():
    for survey in (None, {}, {"channels": [], "bands": {}, "radios": {}},
                   {"channels": [], "radios": {"wlan9": {"freqs": [9999]}}}, live.sample_survey(blocked=True)):
        _, part = placed(survey)
        assert part.frame(101.0).size == part.size
    assert live.Spectrum().frame(1.0) is None


def words_of(monkeypatch, survey):
    said, put, text = [], Canvas.put, Canvas.text
    monkeypatch.setattr(Canvas, "put", lambda self, xy, words, *a, **k: (said.append(words), put(self, xy, words, *a, **k))[1])
    monkeypatch.setattr(Canvas, "text", lambda self, xy, words, *a, **k: (said.append(words), text(self, xy, words, *a, **k))[1])
    ui = render.LiteUI()
    live.spectrum_card(ui, Canvas((720, 720)), (16, 172, 704, 386), None, survey, {"2.4": 3}, ui.CHART_FACES)
    return said


def test_switched_off_channels_are_explained(monkeypatch):
    survey = live.sample_survey(blocked=True)
    assert "Off in Linux" in words_of(monkeypatch, survey)
    survey["country"] = "00"
    assert "Off until a country is set" in words_of(monkeypatch, survey)
    survey["blocked"] = {}
    assert "No radio for it" in words_of(monkeypatch, survey)
    assert "59 channels  ·  3.4 s" in words_of(monkeypatch, live.sample_survey())


def test_the_older_scanner_still_gets_a_picture():
    heard = [SimpleNamespace(channel=6, band="2.4", last_seen=99), SimpleNamespace(channel=6, band="2.4", last_seen=10),
             SimpleNamespace(channel=37, band="6", last_seen=98), SimpleNamespace(channel=None, band=None, last_seen=99)]
    survey = live.from_devices(heard, 100)
    assert survey["estimated"] and [(r["freq"], r["heard"], r["age"]) for r in survey["channels"]] == [(2437, 1, 1), (6135, 1, 2)]
    _, part = placed(survey)
    assert len(part.where) == 95


@pytest.mark.parametrize("number, band, freq", [(1, "2.4", 2412), (14, "2.4", 2484), (36, "5", 5180), (165, "5", 5825),
                                                (1, "6", 5955), (233, "6", 7115)])
def test_channel_numbers(number, band, freq):
    assert live.frequency(number, band) == freq and live.channel(freq) == number


def test_trend_counts_a_minute_and_starts_over_with_a_new_drive():
    trend = live.Trend()
    for second in range(0, 41):
        trend.add("one", second * 2, float(second))
    assert trend.per_minute() == 120
    trend.add("two", 5, 41.0)
    assert trend.per_minute() is None and not trend.smooth()


def test_chips_say_what_each_radio_does():
    app = SimpleNamespace(cfg={"ble": True})
    state = {"adapters": [{"interface": "wlan1"}, {"interface": "wlan2", "error": "gone"}], "ble_error": None}
    survey = {"radios": {"wlan1": {"freqs": [5955, 6115]}}, "bluetooth": {"rate": 41.6}}
    assert [chip[:2] for chip in live.radio_chips(app, state, survey)] == [
        ("wlan1", "6 GHz  ch 1–33"), ("wlan2", "Needs attention"), ("Bluetooth", "42 signals/s")]


def test_a_resting_radio_does_not_say_it_is_starting():
    app, state = SimpleNamespace(cfg={"ble": False}), {"adapters": [{"interface": "wlan0"}]}

    def chip(**radio):
        return live.radio_chips(app, state, {"radios": {"wlan0": radio}})[0][1]
    assert chip(freqs=[], last=[]) == "Starting"
    assert chip(freqs=[2412, 2437], last=[2412, 2437]) == chip(freqs=[], last=[2412, 2437]) == "2.4 GHz  ch 1–6"


def test_a_notice_stops_what_it_covers():
    c, part = placed(live.sample_survey())
    render.LiteUI.clear_live(c, 210, 220)
    assert c.image.info["live"]
    render.LiteUI.clear_live(c, 190, 220)
    assert "live" not in c.image.info
