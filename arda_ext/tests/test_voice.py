"""Run with: uv run --no-sync --with pytest --with-requirements arda_ext/requirements.txt
python -m pytest arda_ext/tests

The spoken-phrase test uses a Windows SAPI voice, so no recording is stored.
"""

import subprocess
import sys
import wave
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "voice"))

import listen  # noqa: E402

pytest.importorskip("openwakeword")


@pytest.fixture(scope="module")
def wake():
    return listen.WakeWord("hey_jarvis", 0.5)


def best_score(wake, samples):
    wake.reset()
    size = listen.FRAME
    return max(
        wake.score(samples[i : i + size]) for i in range(0, len(samples) - size, size)
    )


def speak(text, path):
    script = (
        "Add-Type -AssemblyName System.Speech;"
        "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer;"
        "$s.SelectVoice('Microsoft Zira Desktop');"
        "$f = New-Object System.Speech.AudioFormat.SpeechAudioFormatInfo("
        "16000, [System.Speech.AudioFormat.AudioBitsPerSample]::Sixteen,"
        "[System.Speech.AudioFormat.AudioChannel]::Mono);"
        f"$s.SetOutputToWaveFile('{path}', $f); $s.Speak('{text}'); $s.Dispose()"
    )
    subprocess.run(["powershell", "-NoProfile", "-Command", script], check=True)
    with wave.open(str(path)) as wav:
        speech = np.frombuffer(wav.readframes(wav.getnframes()), dtype=np.int16)
    pad = np.zeros(listen.SAMPLE_RATE, dtype=np.int16)
    return np.concatenate([pad, speech, pad])


def test_silence_and_noise_do_not_wake(wake):
    silence = np.zeros(listen.SAMPLE_RATE * 3, dtype=np.int16)
    noise = np.random.default_rng(0).integers(-3000, 3000, len(silence), np.int16)
    assert best_score(wake, silence) < 0.5
    assert best_score(wake, noise) < 0.5


@pytest.mark.skipif(sys.platform != "win32", reason="needs Windows SAPI")
def test_phrase_wakes_and_other_speech_does_not(wake, tmp_path):
    assert best_score(wake, speak("Hey Jarvis", tmp_path / "a.wav")) >= 0.5
    other = speak("The weather is nice today", tmp_path / "b.wav")
    assert best_score(wake, other) < 0.5


def test_find_mic():
    devices = [
        {"name": "Speakers", "max_input_channels": 0},
        {"name": "Microphone (Razer)", "max_input_channels": 1},
    ]
    assert listen.find_mic(devices, "") is None
    assert listen.find_mic(devices, "razer") == 1
    with pytest.raises(SystemExit):
        listen.find_mic(devices, "speakers")


def speech_share(samples):
    detector = listen.SpeechDetector(0.6, 500)
    size = listen.FRAME
    hits = [detector(samples[i : i + size]) for i in range(0, len(samples) - size, size)]
    return sum(hits), len(hits)


def test_noise_is_not_speech(wake):
    noise = np.random.default_rng(1).normal(0, 2500, listen.SAMPLE_RATE * 2)
    assert speech_share(noise.astype(np.int16))[0] < 5


@pytest.mark.skipif(sys.platform != "win32", reason="needs Windows SAPI")
def test_a_sentence_is_speech(wake, tmp_path):
    samples = speak("Please stop talking and listen to me now", tmp_path / "s.wav")
    assert speech_share(samples)[0] >= 10
