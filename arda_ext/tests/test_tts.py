import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "voice"))

import tts  # noqa: E402


def test_markdown_is_not_read_aloud():
    text = "## Başlık\n- **kalın** madde\n[site](http://a.b) ve http://x.y\n```py\nx=1\n```"
    spoken = tts.clean(text)
    assert not set("#*`[]") & set(spoken)
    assert "http" not in spoken and "x=1" not in spoken
    assert "kalın madde" in spoken and "site" in spoken


def test_sentences_split_on_punctuation():
    assert tts.sentences("Merhaba. Nasılsın? İyiyim!") == ["Merhaba.", "Nasılsın?", "İyiyim!"]


def test_eleven_without_a_key_uses_the_fallback(monkeypatch):
    class Fallback:
        def synthesize(self, text):
            return b"yedek"

    monkeypatch.delenv("ELEVENLABS_API_KEY", raising=False)
    assert tts.ElevenSpeaker("v", Fallback()).synthesize("a") == b"yedek"
