"""Podcast audio: segments are synthesized in parallel but stitched in order."""

import asyncio
import time

from paperpilot import tts


async def test_synthesize_parallel_and_ordered(monkeypatch, store):
    def fake(text, speaker):
        time.sleep(0.05)
        return f"[{speaker}:{text}]".encode()

    monkeypatch.setattr(tts, "_gtts", fake)
    segs = [{"speaker": "Maya" if i % 2 else "Dr. Rao", "text": f"line {i}"} for i in range(12)] + [{"speaker": "Maya", "text": "  "}]
    t = time.perf_counter()
    audio = await tts.synthesize(segs)
    elapsed = time.perf_counter() - t
    assert audio == b"".join(f"[{s['speaker']}:{s['text']}]".encode() for s in segs[:12])
    assert elapsed < 12 * 0.05 * 0.6  # ran concurrently


async def test_tts_none_is_unavailable(monkeypatch, store):
    monkeypatch.setenv("PAPERPILOT_TTS_PROVIDER", "none")
    from paperpilot import config

    config.get_settings.cache_clear()
    try:
        await tts.synthesize([{"speaker": "Maya", "text": "hi"}])
    except tts.TTSUnavailable:
        pass
    else:
        raise AssertionError("expected TTSUnavailable")
    finally:
        config.get_settings.cache_clear()
