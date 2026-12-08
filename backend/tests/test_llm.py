"""LLM-layer behaviour that matters on rate-limited providers (no network)."""

import asyncio

from langgraph.checkpoint.memory import InMemorySaver

from paperpilot import llm as llm_mod
from paperpilot.agents import build_graph
from paperpilot.config import Settings
from test_graph import run


def test_init_passes_max_retries(monkeypatch):
    seen = {}

    def fake_init(name, **kwargs):
        seen.update(kwargs, name=name)
        return object()

    import langchain.chat_models

    monkeypatch.setattr(langchain.chat_models, "init_chat_model", fake_init)
    llm = llm_mod.LLM(Settings(model="groq:openai/gpt-oss-120b", max_retries=3))
    llm.model()
    assert seen["name"] == "groq:openai/gpt-oss-120b" and seen["max_retries"] == 3


def test_init_without_max_retries_support(monkeypatch):
    calls = []

    def fake_init(name, **kwargs):
        calls.append(kwargs)
        if "max_retries" in kwargs:
            raise TypeError("unexpected keyword argument 'max_retries'")
        return object()

    import langchain.chat_models

    monkeypatch.setattr(langchain.chat_models, "init_chat_model", fake_init)
    llm_mod.LLM(Settings(model="someprovider:model")).model()
    assert "max_retries" not in calls[-1]


class CountingLLM(llm_mod.LLM):
    """Pretends to be online; records how many structured calls overlap."""

    def __init__(self):
        super().__init__(Settings(model="offline"))
        self.active = 0
        self.peak = 0
        self.calls = 0

    async def structured(self, schema, messages, *, fallback, config=None, fast=True):
        self.calls += 1
        self.active += 1
        self.peak = max(self.peak, self.active)
        await asyncio.sleep(0.02)
        self.active -= 1
        return fallback()


async def test_summarizer_map_step_is_rate_limited(paper):
    fake = CountingLLM()
    llm_mod.set_llm(fake)
    try:
        out = await run(build_graph(InMemorySaver()), paper, "/summarize")
    finally:
        llm_mod.set_llm(None)
    sections = len(out["summary"]["sections"])
    assert sections > 3
    assert fake.calls >= sections  # every section summarized (+ the reduce step)
    assert fake.peak == 3  # still parallel, but never more than 3 at once


def test_dotenv_provider_keys_reach_the_environment(tmp_path, monkeypatch):
    """Provider SDKs read e.g. GROQ_API_KEY from os.environ, not from Settings."""
    from paperpilot import config

    (tmp_path / ".env").write_text("PAPERPILOT_TEST_ONLY_KEY=from-dotenv\nPAPERPILOT_TEST_REAL=from-dotenv\n")
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("PAPERPILOT_TEST_ONLY_KEY", raising=False)
    monkeypatch.setenv("PAPERPILOT_TEST_REAL", "real-env-wins")
    config.get_settings.cache_clear()
    try:
        config.get_settings()
        import os

        assert os.environ["PAPERPILOT_TEST_ONLY_KEY"] == "from-dotenv"
        assert os.environ["PAPERPILOT_TEST_REAL"] == "real-env-wins"
    finally:
        monkeypatch.delenv("PAPERPILOT_TEST_ONLY_KEY", raising=False)
        config.get_settings.cache_clear()


def test_groq_reasoning_models_hide_reasoning(monkeypatch):
    from paperpilot.llm import provider_kwargs

    assert provider_kwargs("groq:openai/gpt-oss-120b") == {"reasoning_format": "hidden"}
    assert provider_kwargs("groq:llama-3.1-8b-instant") == {}
    assert provider_kwargs("openai:gpt-4.1") == {}
    seen = {}

    def fake_init(name, **kwargs):
        seen.update(kwargs)
        return object()

    import langchain.chat_models

    monkeypatch.setattr(langchain.chat_models, "init_chat_model", fake_init)
    llm_mod.LLM(Settings(model="groq:openai/gpt-oss-20b")).model()
    assert seen["reasoning_format"] == "hidden"
