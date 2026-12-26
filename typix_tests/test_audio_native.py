import errno
from pathlib import Path
import subprocess
import threading
import wave

import numpy as np
import pytest

from qtypix import audio
from quartermaster.alerts import tones
from tests.test_drive_watch import Child


def samples(path):
    with wave.open(str(path), 'rb') as wav:
        shape = (wav.getframerate(), wav.getnchannels(), wav.getsampwidth())
        pcm = np.frombuffer(wav.readframes(wav.getnframes()), dtype='<i2').reshape(-1, shape[1])
    return shape, pcm


@pytest.mark.parametrize('tone', ['siren', 'caw', 'gps_lost'])
@pytest.mark.parametrize('volume', ['low', 'medium', 'high'])
def test_native_format_keeps_duration_channel_levels_and_source(tmp_path, tone, volume):
    source = tmp_path / (tone + '-' + volume + '.wav')
    original = tones.wav_bytes(tone, volume, plain=True)
    source.write_bytes(original)
    converted = audio.native_wav(source)
    shape, pcm = samples(converted)
    _, before = samples(source)
    assert shape == (48000, 2, 2)
    assert abs(len(pcm) / 48000 - len(before) / tones.RATE) <= 2 / 48000
    np.testing.assert_array_equal(pcm[:, 0], pcm[:, 1])
    old_rms = np.sqrt(np.mean(before.astype(float) ** 2))
    new_rms = np.sqrt(np.mean(pcm.astype(float) ** 2))
    assert new_rms / old_rms == pytest.approx(1, abs=.015)
    assert np.max(np.abs(pcm.astype(float))) < 32767
    assert source.read_bytes() == original
    assert audio.native_wav(source, run=lambda *a, **k: pytest.fail('Repeated conversion')) == converted


def test_custom_replacement_invalidates_only_the_derived_cache(tmp_path):
    source = tmp_path / 'custom.wav'
    source.write_bytes(tones.wav_bytes('caw', 'low', plain=True))
    first = audio.native_wav(source)
    source.write_bytes(tones.wav_bytes('siren', 'medium', plain=True))
    second = audio.native_wav(source)
    assert first != second and first.exists() and second.exists()
    assert samples(second)[1].shape[0] == 163200
    assert audio.native_wav(second, run=lambda *a, **k: pytest.fail('Already native')) == second


def test_conversion_timeout_keeps_no_partial_file_and_is_retryable(tmp_path):
    source = tmp_path / 'siren.wav'
    source.write_bytes(tones.wav_bytes('siren', 'medium', plain=True))

    def timeout(argv, **kwargs):
        Path(argv[-1]).write_bytes(b'partial')
        raise subprocess.TimeoutExpired(argv, kwargs['timeout'])
    with pytest.raises(OSError) as error:
        audio.native_wav(source, run=timeout)
    assert error.value.errno == errno.EAGAIN
    assert list((tmp_path / 'typix-48000-stereo-v1').iterdir()) == []


def player(tmp_path, monkeypatch):
    monkeypatch.setattr(tones, 'find_player', lambda: 'aplay')
    audio_player = tones.Player(tmp_path, Child)
    audio.install(audio_player)
    audio.install(audio_player)  # Installing twice must not stack converters.
    monkeypatch.setattr(audio_player, '_start', lambda: True)
    return audio_player


def test_failed_pipewire_retries_the_same_native_tone_and_volume(tmp_path, monkeypatch):
    from tests.fakes import Clock
    held = player(tmp_path, monkeypatch)
    clock = Clock()
    held.clock = clock
    try:
        assert held.play('caw', 'low', kind='flock', each=True)
        assert held.step() == 'flock'
        first = held._child
        assert samples(first.argv[-1])[0] == (48000, 2, 2)
        first.code = 1
        clock.now += .2
        assert held.step() == 'flock'
        assert held._child.argv[0] == 'aplay'
        assert held._child.argv[-1] == first.argv[-1]
        assert held._child_job[2] == ('caw', 'low')
    finally:
        held.stop()


def test_quiet_cancels_slow_preparation_without_blocking_new_requests(tmp_path, monkeypatch):
    held = player(tmp_path, monkeypatch)
    started, release = threading.Event(), threading.Event()
    native = audio.native_wav

    def slow(source):
        started.set()
        assert release.wait(5)
        return native(source)
    monkeypatch.setattr(audio, 'native_wav', slow)
    assert held.play('siren', 'medium', kind='bodycam', each=True)
    worker = threading.Thread(target=held.step)
    worker.start()
    try:
        assert started.wait(5)
        held.hush()
        assert held.play('caw', 'low', kind='flock', each=True)
        assert held._child is None
    finally:
        release.set()
        worker.join(5)
    assert not worker.is_alive() and held._child is None
    assert held.step() == 'flock'
    assert held._child_job[2] == ('caw', 'low')
    held.stop()
