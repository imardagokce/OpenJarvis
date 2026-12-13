"""One Jarvis session: say "Jarvis, ..." or type a line.

Wake word: openWakeWord, offline. Recording and speech-to-text: upstream
OpenJarvis (record_until_silence, FasterWhisperBackend). Microphone audio is
not sent anywhere; the transcript goes to the tiers in arda.toml.
Settings: the [voice] table in ~/.openjarvis/arda.toml.
"""

from __future__ import annotations

import io
import queue
import re
import sys
import threading
import time
import tomllib
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

SAMPLE_RATE = 16000
FRAME = 1280  # 80 ms, the frame size openWakeWord expects
MODEL_DIR = Path.home() / ".openjarvis" / "voices" / "wake"
DEFAULTS = {
    "wake_model": "hey_jarvis",
    "wake_threshold": 0.5,
    "mic": "",  # part of a device name; empty = Windows default
    "stt_model": "small",  # must be multilingual, never an ".en" model
    "stt_device": "cpu",  # the local LLM needs the GPU
    "language": "tr",
    "silence_threshold": 500,
    "silence_seconds": 2.0,  # pause that ends the recording
    "max_seconds": 180,  # upstream default is 30
    "tts_engine": "edge",  # eleven, edge (both online), piper (local), off
    "eleven_voice": "JBFqnCBsd6RMkjVDRZzb",  # voice ID from your ElevenLabs account
    "edge_voice": "tr-TR-AhmetNeural",  # or tr-TR-EmelNeural
    "tts_voice": "tr_TR-dfki-medium",  # Piper voice, also the offline fallback
    "city": "",  # your city, for "what is the weather"
    "tools": [],  # empty = core.DEFAULT_TOOLS
    "follow_up_seconds": 8,  # keep listening after a reply, no wake word
    "vad_threshold": 0.6,  # how sure the speech detector must be, 0..1
    "barge_in_frames": 5,  # 80 ms speech frames needed to cut Jarvis off...
    "barge_in_window": 7,  # ...among this many; a breath is shorter
}
BENCH_MODELS = ("small", "medium", "large-v3-turbo")


def load_settings() -> dict:
    path = Path.home() / ".openjarvis" / "arda.toml"
    user = {}
    if path.exists():
        user = tomllib.loads(path.read_text(encoding="utf-8-sig")).get("voice", {})
    return {**DEFAULTS, **user}


def find_mic(devices: list[dict], wanted: str) -> int | None:
    """Index of the first input device whose name contains *wanted*."""
    if not wanted:
        return None
    for index, device in enumerate(devices):
        if device["max_input_channels"] > 0 and wanted.lower() in device["name"].lower():
            return index
    raise SystemExit(f"Mikrofon bulunamadı: {wanted!r}")


class WakeWord:
    def __init__(self, name: str, threshold: float):
        from openwakeword.model import Model
        from openwakeword.utils import download_models

        MODEL_DIR.mkdir(parents=True, exist_ok=True)
        if not list(MODEL_DIR.glob(f"{name}*.onnx")):
            download_models(model_names=[name], target_directory=str(MODEL_DIR))
        self.model = Model(
            wakeword_models=[str(next(MODEL_DIR.glob(f"{name}*.onnx")))],
            inference_framework="onnx",
            melspec_model_path=str(MODEL_DIR / "melspectrogram.onnx"),
            embedding_model_path=str(MODEL_DIR / "embedding_model.onnx"),
        )
        self.threshold = threshold

    def score(self, frame: np.ndarray) -> float:
        return max(self.model.predict(frame).values())

    def heard(self, frame: np.ndarray) -> bool:
        return self.score(frame) >= self.threshold

    def reset(self) -> None:
        self.model.reset()


def beep() -> None:
    if sys.platform == "win32":
        import winsound

        winsound.Beep(880, 150)


def wake_test(cfg: dict, seconds: int = 30) -> None:
    """Show live microphone level and wake score. Nothing is recorded."""
    import sounddevice as sd

    wake = WakeWord(cfg["wake_model"], cfg["wake_threshold"])
    print(f"Mikrofon: {sd.query_devices(sd.default.device[0])['name']}")
    print(f"{seconds} saniye boyunca birkaç kez 'Jarvis' de.", flush=True)
    best = loudest = level = score = 0.0
    with sd.InputStream(
        samplerate=SAMPLE_RATE, channels=1, dtype="int16", blocksize=FRAME
    ) as stream:
        for index in range(seconds * SAMPLE_RATE // FRAME):
            frame = stream.read(FRAME)[0][:, 0]
            level = max(level, float(np.sqrt(np.mean(frame.astype(np.float32) ** 2))))
            score = max(score, float(wake.score(frame)))
            if index % 12 == 11:  # about once a second
                print(f"ses {level:6.0f}   skor {score:.2f}", flush=True)
                best, loudest = max(best, score), max(loudest, level)
                level = score = 0.0
    print(f"En yüksek ses {loudest:.0f}, en yüksek skor {best:.2f}, eşik {wake.threshold}")


class SpeechDetector:
    """Silero VAD plus a loudness floor: speech counts, breath and clicks do not."""

    def __init__(self, threshold: float, floor: float):
        from openwakeword.vad import VAD

        self.vad = VAD(model_path=str(MODEL_DIR / "silero_vad.onnx"))
        self.threshold, self.floor = threshold, floor

    def __call__(self, frame: np.ndarray) -> bool:
        # always feed the model, it keeps state from frame to frame
        score = float(self.vad.predict(frame, frame_size=640))
        loud = float(np.sqrt(np.mean(frame.astype(np.float32) ** 2))) > self.floor
        return loud and score >= self.threshold

    def reset(self) -> None:
        self.vad.reset_states()


class Player:
    """Non-blocking playback, so the microphone can be read meanwhile."""

    def start(self, wav: bytes) -> None:
        import sounddevice as sd
        import soundfile as sf

        data, rate = sf.read(io.BytesIO(wav), dtype="float32")
        sd.play(data, rate)

    def busy(self) -> bool:
        import sounddevice as sd

        return sd.get_stream().active

    def stop(self) -> None:
        import sounddevice as sd

        sd.stop()


class Typed(Exception):
    """A line was typed while we were listening."""


def typed_lines() -> queue.Queue:
    lines: queue.Queue = queue.Queue()

    def reader() -> None:
        for line in sys.stdin:
            if line.strip():
                lines.put(line.strip())

    threading.Thread(target=reader, daemon=True).start()
    return lines


def is_yes(answer: str) -> bool:
    """Only a plain "evet" approves; anything longer or unclear does not."""
    return re.fullmatch(r"\W*evet\W*", answer, re.I) is not None


def converse(cfg: dict, wake: WakeWord, stt, engine, speaker, typed=None) -> None:
    """Talk or type: both go to the same Jarvis, with the same memory and tools."""
    import sounddevice as sd

    from conversation import (
        command_after_name,
        prefetched,
        record_turn,
        speak_interruptible,
    )
    import extra
    from core import Jarvis, load_tools
    from openjarvis.core.types import Message, Role

    detector = SpeechDetector(cfg["vad_threshold"], cfg["silence_threshold"])
    typed = typed_lines() if typed is None else typed  # the window has its own
    extra.background = True
    asking = False  # while asking for approval, finished jobs wait
    with sd.InputStream(
        samplerate=SAMPLE_RATE, channels=1, dtype="int16", blocksize=FRAME
    ) as stream:

        def read() -> np.ndarray:
            if not typed.empty() or (not asking and not extra.notices.empty()):
                raise Typed
            return stream.read(FRAME)[0][:, 0].copy()

        def drain() -> None:  # drop audio that piled up while we were busy
            while stream.read_available >= FRAME:
                stream.read(FRAME)

        def turn(start_seconds: float, preroll=(), source=read) -> bytes | None:
            detector.reset()
            return record_turn(
                source,
                threshold=cfg["silence_threshold"],
                silence_seconds=cfg["silence_seconds"],
                max_seconds=cfg["max_seconds"],
                start_seconds=start_seconds,
                preroll=preroll,
                is_speech=detector,
            )

        def transcribe(audio: bytes) -> str:
            return stt.transcribe(audio, language=cfg["language"], hotwords="Jarvis").text

        def say(text: str) -> list | None:
            """Speak; return what was heard if the user cut in."""
            drain()
            if not speaker:
                return None
            try:
                detector.reset()
                return speak_interruptible(
                    prefetched(speaker.split(text), speaker.synthesize),
                    Player(),
                    read,
                    is_speech=detector,
                    needed=cfg["barge_in_frames"],
                    window=cfg["barge_in_window"],
                )
            except Typed:
                Player().stop()
            except Exception as exc:  # the answer is on screen; keep going
                print(f"Ses çalınamadı: {type(exc).__name__}: {exc}", flush=True)
            return None

        def approve(question: str) -> bool:
            nonlocal asking
            asking = True
            print(f"ONAY GEREKİYOR: {question}\n  'evet' yaz ya da söyle.", flush=True)
            try:
                say(f"Şunu yapacağım: {question[:200]}. Onaylıyor musun?")
                drain()
                audio = turn(20.0)
                answer = transcribe(audio) if audio else ""
            except Typed:
                answer = typed.get()
            asking = False
            print(f"  cevap: {answer or '(yok)'}", flush=True)
            return is_yes(answer)

        jarvis = Jarvis(engine, load_tools(cfg["tools"]), approve, city=cfg["city"])

        def wait_for_call() -> str:
            """Block until someone calls Jarvis; return the command ("" if none).

            Two ways to be heard: the wake word model, or the name showing up
            in the transcript of what was said.
            """
            print("Bekliyorum ('Jarvis' de ya da yaz)...", flush=True)
            while True:
                wake.reset()
                drain()
                hit = False

                def read_and_score() -> np.ndarray:
                    nonlocal hit
                    frame = read()
                    hit = wake.heard(frame) or hit
                    return frame

                said = turn(3600, source=read_and_score)
                if said is None and not hit:
                    continue
                command = command_after_name(transcribe(said) if said else "")
                if command is None and not hit:
                    continue
                if command:
                    return command
                beep()
                drain()
                print("Dinliyorum...", flush=True)
                audio = turn(5.0)
                if audio is not None:
                    return transcribe(audio)
                print("Bekliyorum ('Jarvis' de ya da yaz)...", flush=True)

        interrupted = None
        follow_up = False
        while True:
            try:
                audio = None
                if interrupted:
                    audio = turn(0.0, interrupted)
                elif follow_up and cfg["follow_up_seconds"]:
                    drain()
                    audio = turn(cfg["follow_up_seconds"])
                interrupted, follow_up = None, False
                text = transcribe(audio) if audio else wait_for_call()
            except Typed:
                interrupted, follow_up = None, False
                if typed.empty():  # a background job finished
                    note = extra.notices.get()
                    print(f"Jarvis: {note}", flush=True)
                    jarvis.history.append(Message(role=Role.ASSISTANT, content=note))
                    interrupted = say(note[:400])
                    continue
                text = typed.get()
            if not text:
                continue
            print(f"Sen: {text}", flush=True)
            start = time.time()
            try:
                reply = jarvis.ask(text)
            except Exception as exc:  # keep listening after a failed request
                print(f"Model hatası: {type(exc).__name__}: {exc}", flush=True)
                continue
            print(f"Jarvis ({time.time() - start:.1f} sn): {reply}", flush=True)
            interrupted = say(reply)
            if interrupted:
                print("(sözün kesildi, dinliyorum)", flush=True)
            follow_up = True


def bench(cfg: dict) -> None:
    """Record one sentence and transcribe it with several models. Nothing is saved."""
    from openjarvis.speech.faster_whisper import FasterWhisperBackend
    from openjarvis.speech.voice_io import record_until_silence

    models = {
        name: FasterWhisperBackend(model_size=name, device="cpu", compute_type="int8")
        for name in BENCH_MODELS
    }
    for name, stt in models.items():
        if not stt.health():
            raise SystemExit(f"{name} yüklenemedi: {stt.last_error()}")
    input("Enter'a bas, bip sesini bekle, sonra cümleni söyle.")
    beep()
    audio = record_until_silence(
        silence_threshold=cfg["silence_threshold"],
        silence_seconds=cfg["silence_seconds"],
        max_seconds=cfg["max_seconds"],
    )
    samples = np.frombuffer(audio[44:], dtype=np.int16).astype(np.float32)
    peak = max(
        (np.sqrt(np.mean(samples[i : i + FRAME] ** 2)) for i in range(0, len(samples), FRAME)),
        default=0,
    )
    print(f"Kayıt {len(samples) / SAMPLE_RATE:.1f} sn, en yüksek seviye {peak:.0f}")
    for name, stt in models.items():
        start = time.time()
        text = stt.transcribe(audio, language=cfg["language"], hotwords="Jarvis").text
        print(f"{name:15s} {time.time() - start:5.1f} sn  {text}", flush=True)


def main(typed: queue.Queue | None = None) -> None:
    import logging
    import winsound  # noqa: F401  (Windows only for now)

    import sounddevice as sd

    from fallback import FallbackEngine
    from openjarvis.speech.faster_whisper import FasterWhisperBackend

    logging.basicConfig(level=logging.WARNING, format="%(message)s")
    cfg = load_settings()
    mic = find_mic(list(sd.query_devices()), cfg["mic"])
    if mic is not None:
        sd.default.device = (mic, sd.default.device[1])
    if "--wake-test" in sys.argv:
        wake_test(cfg)
        return
    if "--bench" in sys.argv:
        bench(cfg)
        return

    print("Modeller yükleniyor...", flush=True)
    wake = WakeWord(cfg["wake_model"], cfg["wake_threshold"])
    stt = FasterWhisperBackend(
        model_size=cfg["stt_model"], device=cfg["stt_device"], compute_type="int8"
    )
    if not stt.health():
        raise SystemExit(f"Whisper yüklenemedi: {stt.last_error()}")
    engine = FallbackEngine()
    from tts import make_speaker

    speaker = make_speaker(
        cfg["tts_engine"], cfg["edge_voice"], cfg["tts_voice"], cfg["eleven_voice"]
    )
    name = sd.query_devices(sd.default.device[0])["name"]
    print(f"Hazır. Mikrofon: {name}. Çıkış: Ctrl+C", flush=True)
    converse(cfg, wake, stt, engine, speaker, typed)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
