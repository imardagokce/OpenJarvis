"""Speak text: Microsoft Edge voices (online) or a local Piper voice.

Edge sounds natural but sends each sentence to Microsoft. Piper stays on this
PC and takes over when Edge cannot be reached.
"""

from __future__ import annotations

import io
import re
import wave
from pathlib import Path

VOICE_DIR = Path.home() / ".openjarvis" / "voices" / "tts"


def clean(text: str) -> str:
    """Drop markdown that would be read aloud as symbols."""
    text = re.sub(r"```.*?```", " Kod ekranda. ", text, flags=re.S)
    text = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", text)  # links keep their label
    text = re.sub(r"https?://\S+", " bağlantı ", text)
    text = re.sub(r"(?m)^\s*(#{1,6}|[-*+]|>)\s+", "", text)
    text = re.sub(r"[*_`#|]+", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def sentences(text: str) -> list[str]:
    return [part for part in re.split(r"(?<=[.!?…:])\s+", clean(text)) if part]


class Speaker:
    """Local Piper voice."""

    def __init__(self, voice: str):
        from piper import PiperVoice

        model = VOICE_DIR / f"{voice}.onnx"
        if not model.exists():
            raise SystemExit(
                f"Ses dosyası yok: {model}\nİndir: python -m piper.download_voices "
                f"{voice} --data-dir {VOICE_DIR}"
            )
        self.voice = PiperVoice.load(model)

    def synthesize(self, text: str) -> bytes:
        """WAV bytes for one piece of text."""
        buffer = io.BytesIO()
        with wave.open(buffer, "wb") as wav:
            self.voice.synthesize_wav(text, wav)
        return buffer.getvalue()

    def split(self, text: str) -> list[str]:
        """Sentences, so a long answer starts playing at once and can be cut."""
        return sentences(text)


class EdgeSpeaker:
    """Edge online voice, returning MP3 bytes; Piper if the request fails."""

    def __init__(self, voice: str, fallback: str):
        self.voice, self.fallback_voice, self.fallback = voice, fallback, None

    def synthesize(self, text: str) -> bytes:
        import edge_tts

        try:
            stream = edge_tts.Communicate(text, self.voice).stream_sync()
            audio = b"".join(c["data"] for c in stream if c["type"] == "audio")
            if audio:
                return audio
        except Exception as exc:  # offline, or the service changed
            print(f"Edge sesi alınamadı ({type(exc).__name__}), yerel sese geçiliyor.")
        if self.fallback is None:
            self.fallback = Speaker(self.fallback_voice)
        return self.fallback.synthesize(text)

    def split(self, text: str) -> list[str]:
        return sentences(text)


class ElevenSpeaker:
    """ElevenLabs voice (paid service, MP3); the Edge voice if it fails.

    The key comes from ELEVENLABS_API_KEY and each sentence is sent to
    ElevenLabs, which counts it against your monthly credits.
    """

    URL = "https://api.elevenlabs.io/v1/text-to-speech/"

    def __init__(self, voice: str, fallback, model: str = "eleven_flash_v2_5"):
        self.voice, self.model, self.fallback = voice, model, fallback

    def synthesize(self, text: str) -> bytes:
        import os

        import httpx

        try:
            response = httpx.post(
                self.URL + self.voice,
                headers={"xi-api-key": os.environ["ELEVENLABS_API_KEY"]},
                json={"text": text, "model_id": self.model},
                timeout=20,
            )
            response.raise_for_status()
            return response.content
        except (KeyError, httpx.HTTPError) as exc:
            status = getattr(getattr(exc, "response", None), "status_code", "")
            reason = "anahtar yok" if isinstance(exc, KeyError) else type(exc).__name__
            print(f"ElevenLabs sesi alınamadı ({reason} {status}), Edge'e geçiliyor.")
        return self.fallback.synthesize(text)

    def split(self, text: str) -> list[str]:
        return sentences(text)


def make_speaker(engine: str, edge_voice: str, piper_voice: str, eleven_voice: str = ""):
    if engine == "off":
        return None
    if engine == "eleven":
        return ElevenSpeaker(eleven_voice, EdgeSpeaker(edge_voice, piper_voice))
    if engine == "edge":
        return EdgeSpeaker(edge_voice, piper_voice)
    return Speaker(piper_voice)
