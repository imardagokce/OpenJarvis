import io
import sys
import wave
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "voice"))

import conversation as c  # noqa: E402

QUIET = np.zeros(c.FRAME, np.int16)
LOUD = np.full(c.FRAME, 5000, np.int16)


def reader(frames):
    it = iter(frames)
    return lambda: next(it, QUIET)


def seconds(wav):
    with wave.open(io.BytesIO(wav)) as f:
        return f.getnframes() / f.getframerate()


def turn(frames, **kwargs):
    options = dict(threshold=500, silence_seconds=0.4, max_seconds=10, start_seconds=1)
    return c.record_turn(reader(frames), **{**options, **kwargs})


def test_no_speech_gives_none():
    assert turn([]) is None


def test_turn_keeps_preroll_and_ends_on_silence():
    wav = turn([QUIET] * 8 + [LOUD] * 10)
    # the second loud frame starts the turn, so the first one is in the preroll
    expected = (c.PREROLL_FRAMES + 9 + 5) * c.FRAME_SECONDS  # 5 quiet = 0.4 s
    assert abs(seconds(wav) - expected) < 0.01


def test_a_single_noisy_frame_does_not_start_a_turn():
    assert turn([QUIET, LOUD, QUIET, QUIET, LOUD]) is None


def test_long_speech_stops_at_the_limit():
    assert abs(seconds(turn([LOUD] * 500, max_seconds=2)) - 2) < 0.1


class Player:
    def __init__(self, frames_per_chunk=10):
        self.left, self.length = 0, frames_per_chunk
        self.started, self.stopped = 0, False

    def start(self, wav):
        self.started += 1
        self.left = self.length

    def busy(self):
        self.left -= 1
        return self.left >= 0

    def stop(self):
        self.stopped = True


def speak(frames, player):
    return c.speak_interruptible(
        [b"a", b"b", b"c"],
        player,
        reader(frames),
        is_speech=lambda f: c.level(f) > 500,
        needed=5,
        window=7,
    )


def test_playback_finishes_when_user_is_silent():
    player = Player()
    assert speak([], player) is None
    assert player.started == 3 and not player.stopped


def test_user_speech_stops_playback_and_drops_the_rest():
    player = Player()
    heard = speak([QUIET] * 4 + [LOUD] * 5, player)
    assert player.stopped and player.started == 1
    assert sum(c.level(f) > 500 for f in heard) == 5


def test_short_bursts_do_not_interrupt():
    player = Player()
    assert speak(([LOUD] * 3 + [QUIET] * 8) * 2, player) is None
    assert not player.stopped


def test_name_and_command_in_one_breath():
    assert c.command_after_name("Jarvis, hava nasıl?") == "hava nasıl"
    assert c.command_after_name("Hey Carvis bugün ne var") == "bugün ne var"
    assert c.command_after_name("Ne yapıyorsun Cervis?") == "Ne yapıyorsun"


def test_only_the_name():
    for text in ("Jarvis.", "Hey Jarvis", "Çarvis!", "Javis"):
        assert c.command_after_name(text) == ""


def test_talk_that_is_not_a_call():
    for text in ("Bugün hava güzel", "Servis geldi mi", "dün akşam film Jarvis adlı bir şeydi"):
        assert c.command_after_name(text) is None


def test_prefetch_keeps_order():
    assert list(c.prefetched(["a", "b", "c"], str.encode)) == [b"a", b"b", b"c"]
    assert list(c.prefetched([], str.encode)) == []
