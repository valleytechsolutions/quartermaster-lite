import io
import json
import wave

import numpy as np
import pytest

from qmlite import alert_tones
from quartermaster.alerts import drive_watch, tones
from quartermaster.system import config


@pytest.fixture(autouse=True)
def installed(monkeypatch):
    for name in ("ORDER", "render"):
        monkeypatch.setattr(tones, name, getattr(tones, name))
    monkeypatch.setattr(tones, "TONES", dict(tones.TONES))
    alert_tones.install()


def test_rangers_can_be_picked_and_silent_stays_last():
    alert_tones.install()
    assert tones.ORDER.count("rangers") == 1 and tones.ORDER[-2:] == ("rangers", "silent")
    assert "rangers" in tones.choices() and tones.known("rangers") and tones.name("rangers") == "Rangers"


@pytest.mark.parametrize("levels", [{}, {"plain": True}, {"cardputer": True}])
def test_rangers_follows_the_volume_and_never_clips(levels):
    peaks = []
    for volume in ("low", "medium", "high"):
        with wave.open(io.BytesIO(tones.wav_bytes("rangers", volume, **levels))) as sound:
            assert (sound.getframerate(), sound.getnchannels(), sound.getsampwidth()) == (tones.RATE, 1, 2)
            assert 1.4 < sound.getnframes() / tones.RATE < 1.7
            peaks.append(int(np.abs(np.frombuffer(sound.readframes(sound.getnframes()), "<i2").astype(int)).max()))
    assert 0 < peaks[0] < peaks[1] < peaks[2] < 32767


def test_the_core_tones_are_unchanged():
    for tone in ("siren", "blip", "gps_lost"):
        np.testing.assert_array_equal(tones.render(tone, "medium"), alert_tones._core_render(tone, "medium"))


def test_a_saved_rangers_choice_is_used(tmp_path):
    saved = tmp_path / "config.json"
    saved.write_text(json.dumps({"drive_alert_sounds": {"flock": "rangers"}}))
    assert drive_watch.tone_for(config.load(saved), "flock") == "rangers"
    assert tones.Player(tmp_path).path("rangers", "high").is_file()
