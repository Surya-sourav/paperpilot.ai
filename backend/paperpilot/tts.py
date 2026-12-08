"""Text-to-speech for podcast episodes: one voice per host, MP3 out."""

from __future__ import annotations

import asyncio
import io

import httpx

from .config import get_settings

GTTS_VOICES = {"Maya": "com", "Dr. Rao": "co.uk"}  # gTTS accents act as two voices
OPENAI_VOICES = {"Maya": "nova", "Dr. Rao": "onyx"}


class TTSUnavailable(RuntimeError):
    pass


def _gtts(text: str, speaker: str) -> bytes:
    from gtts import gTTS

    buf = io.BytesIO()
    gTTS(text=text, lang="en", tld=GTTS_VOICES.get(speaker, "com")).write_to_fp(buf)
    return buf.getvalue()


async def _openai(text: str, speaker: str) -> bytes:
    import os

    key = os.environ.get("OPENAI_API_KEY")
    if not key:
        raise TTSUnavailable("OPENAI_API_KEY is not set")
    async with httpx.AsyncClient(timeout=60) as client:
        r = await client.post(
            "https://api.openai.com/v1/audio/speech",
            headers={"Authorization": f"Bearer {key}"},
            json={"model": get_settings().openai_tts_model, "voice": OPENAI_VOICES.get(speaker, "alloy"), "input": text, "response_format": "mp3"},
        )
        r.raise_for_status()
        return r.content


async def synthesize(segments: list[dict]) -> bytes:
    provider = get_settings().tts_provider.lower()
    if provider == "none":
        raise TTSUnavailable("Text-to-speech is disabled (PAPERPILOT_TTS_PROVIDER=none)")
    parts: list[bytes] = []
    for seg in segments:
        text, speaker = seg.get("text", "").strip(), seg.get("speaker", "Maya")
        if not text:
            continue
        try:
            if provider == "openai":
                parts.append(await _openai(text, speaker))
            else:
                parts.append(await asyncio.to_thread(_gtts, text, speaker))
        except TTSUnavailable:
            raise
        except Exception as exc:
            raise TTSUnavailable(f"{provider} TTS failed: {exc}") from exc
    # MP3 frames are self-delimiting, so concatenated files play back to back.
    return b"".join(parts)
