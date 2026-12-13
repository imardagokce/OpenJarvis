"""Turn taking on one open microphone: record a turn, speak, allow barge-in.

*read* returns the next 80 ms int16 mono frame. Nothing here opens a device,
so the logic is tested with fake frames. *is_speech* tells speech from breath
and other noise. It cannot tell your voice from Jarvis's own, so barge-in
expects a headset.
"""

from __future__ import annotations

import io
import re
import wave
from collections import deque
from collections.abc import Callable, Iterable, Iterator
from concurrent.futures import ThreadPoolExecutor

import numpy as np

SAMPLE_RATE = 16000
FRAME = 1280
FRAME_SECONDS = FRAME / SAMPLE_RATE
PREROLL_FRAMES = 5  # 0.4 s kept from before speech is detected
# How Whisper tends to write the name, Turkish pronunciation included.
NAME = re.compile(r"\b(?:[jcç][ae]r?v[iıe][sşz]|charvis)\b", re.I)
GREETING = re.compile(r"^\W*(?:hey|hay|ey|hei)?\W*$", re.I)


def command_after_name(text: str) -> str | None:
    """What to do if *text* calls Jarvis: the command, "" if only the name.

    None if it is not a call. The name counts among the first three words or
    as the last one, so merely talking about Jarvis does not trigger.
    """
    match = NAME.search(text)
    if not match:
        return None
    before, after = text[: match.start()], text[match.end() :]
    if len(before.split()) > 2 and after.strip(" .,!?"):
        return None
    before = "" if GREETING.match(before) else before
    return f"{before} {after}".strip(" .,!?:;-")


def level(frame: np.ndarray) -> float:
    return float(np.sqrt(np.mean(frame.astype(np.float32) ** 2)))


def to_wav(frames: list[np.ndarray]) -> bytes:
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(SAMPLE_RATE)
        wav.writeframes(np.concatenate(frames).astype(np.int16).tobytes())
    return buffer.getvalue()


def record_turn(
    read: Callable[[], np.ndarray],
    *,
    threshold: float,
    silence_seconds: float,
    max_seconds: float,
    start_seconds: float,
    preroll: Iterable[np.ndarray] = (),
    is_speech: Callable[[np.ndarray], bool] | None = None,
) -> bytes | None:
    """WAV bytes of one spoken turn, or None if nobody starts speaking in time.

    A non-empty *preroll* means speech has already begun. The turn starts when
    two of the last three frames are speech, and ends on silence.
    """
    starts = is_speech or (lambda frame: level(frame) > threshold)
    hits: deque = deque(maxlen=3)
    frames = list(preroll)
    speaking = bool(frames)
    before: deque = deque(maxlen=PREROLL_FRAMES)
    quiet = waited = 0.0
    while len(frames) * FRAME_SECONDS < max_seconds:
        frame = read()
        loud = level(frame) > threshold
        if not speaking:
            hits.append(starts(frame))
            if sum(hits) < 2:
                before.append(frame)
                waited += FRAME_SECONDS
                if waited >= start_seconds:
                    return None
                continue
            speaking = True
            frames.extend(before)
        frames.append(frame)
        quiet = 0.0 if loud else quiet + FRAME_SECONDS
        if quiet >= silence_seconds:
            break
    return to_wav(frames) if frames else None


def prefetched(parts: Iterable[str], make: Callable[[str], bytes]) -> Iterator[bytes]:
    """make(part) in order, preparing the next one while this one plays."""
    pool = ThreadPoolExecutor(max_workers=1)
    try:
        pending = None
        for part in parts:
            upcoming = pool.submit(make, part)
            if pending:
                yield pending.result()
            pending = upcoming
        if pending:
            yield pending.result()
    finally:
        pool.shutdown(wait=False, cancel_futures=True)


def speak_interruptible(
    chunks: Iterable[bytes],
    player,
    read: Callable[[], np.ndarray],
    *,
    is_speech: Callable[[np.ndarray], bool],
    needed: int,
    window: int,
) -> list[np.ndarray] | None:
    """Play WAV chunks while listening.

    Returns None if playback finished, or the frames heard so far if the user
    started talking: *needed* speech frames among the last *window*. Playback is
    then stopped and the rest is dropped.
    *player* has start(wav), busy() and stop().
    """
    recent: deque = deque(maxlen=PREROLL_FRAMES + window)
    hits: deque = deque(maxlen=window)
    for chunk in chunks:
        player.start(chunk)
        while player.busy():
            frame = read()
            recent.append(frame)
            hits.append(is_speech(frame))
            if sum(hits) >= needed:
                player.stop()
                return list(recent)
    return None
