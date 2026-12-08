"""Provider-agnostic model access.

Agents never touch a provider SDK directly. They call two methods:

* ``structured(schema, messages, fallback=...)`` - a typed, *quiet* call (its
  tokens are never streamed to the chat UI). Used for routing, planning,
  extraction and anything that returns JSON.
* ``text(messages, fallback=...)`` - a free-text call whose tokens stream to the
  UI as the assistant's reply.

Each call carries an offline ``fallback``. When no model is configured
(PAPERPILOT_MODEL=offline) or the provider call fails, the fallback runs
instead, so the app keeps working without an API key, and tests are deterministic.
"""

from __future__ import annotations

import logging
import re
from collections.abc import Callable, Sequence
from typing import Any, TypeVar

from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage
from langchain_core.runnables import RunnableConfig
from pydantic import BaseModel

from .config import Settings, get_settings

log = logging.getLogger(__name__)

T = TypeVar("T", bound=BaseModel)
MessageLike = BaseMessage | tuple[str, str]


def quiet(config: RunnableConfig | None) -> RunnableConfig:
    """Return a config whose LLM tokens/tool calls are hidden from the AG-UI stream."""
    config = dict(config or {})
    metadata = dict(config.get("metadata") or {})
    metadata["emit-messages"] = False
    metadata["emit-tool-calls"] = False
    config["metadata"] = metadata
    return config  # type: ignore[return-value]


def _to_messages(messages: Sequence[MessageLike]) -> list[BaseMessage]:
    out: list[BaseMessage] = []
    for m in messages:
        if isinstance(m, BaseMessage):
            out.append(m)
            continue
        role, content = m
        if role == "system":
            out.append(SystemMessage(content))
        elif role in {"user", "human"}:
            out.append(HumanMessage(content))
        else:
            out.append(AIMessage(content))
    return out


_GROQ_REASONING = re.compile(r"gpt-oss|qwen|deepseek|-r1|reason", re.I)


def provider_kwargs(name: str) -> dict[str, Any]:
    """Per-provider tweaks. Groq's reasoning models (gpt-oss, qwen3, deepseek-r1) stream
    their chain of thought as separate reasoning chunks; the AG-UI bridge does not always
    close those before the run ends ("Cannot send RUN_FINISHED while reasoning messages
    are still active"), so we ask Groq to return the final answer only."""
    if name.startswith("groq:") and _GROQ_REASONING.search(name):
        return {"reasoning_format": "hidden"}
    return {}


class LLM:
    def __init__(self, settings: Settings | None = None):
        self.settings = settings or get_settings()
        self._main = None
        self._fast = None

    @property
    def offline(self) -> bool:
        return self.settings.offline

    def _init(self, name: str):
        from langchain.chat_models import init_chat_model

        kwargs: dict[str, Any] = {"temperature": self.settings.temperature, "max_tokens": self.settings.max_tokens}
        kwargs.update(provider_kwargs(name))
        try:
            # Retry 429s / transient errors with the SDK's backoff before we fall back.
            return init_chat_model(name, max_retries=self.settings.max_retries, **kwargs)
        except (TypeError, ValueError) as exc:  # a provider class without `max_retries`
            log.info("%s does not accept max_retries (%s); initialising without it", name, exc)
            return init_chat_model(name, **kwargs)

    def model(self, fast: bool = False):
        if self.offline:
            raise RuntimeError("No model configured (PAPERPILOT_MODEL=offline)")
        if fast and self.settings.fast_model:
            if self._fast is None:
                self._fast = self._init(self.settings.fast_model)
            return self._fast
        if self._main is None:
            self._main = self._init(self.settings.model)
        return self._main

    async def structured(
        self,
        schema: type[T],
        messages: Sequence[MessageLike],
        *,
        fallback: Callable[[], T],
        config: RunnableConfig | None = None,
        fast: bool = True,
    ) -> T:
        if self.offline:
            return fallback()
        try:
            runnable = self.model(fast=fast).with_structured_output(schema)
            result = await runnable.ainvoke(_to_messages(messages), config=quiet(config))
            if isinstance(result, schema):
                return result
            return schema.model_validate(result)
        except Exception as exc:  # provider error, refusal, bad JSON...
            log.warning("structured call for %s failed (%s); using fallback", schema.__name__, exc)
            return fallback()

    async def text(
        self,
        messages: Sequence[MessageLike],
        *,
        fallback: Callable[[], str],
        config: RunnableConfig | None = None,
        fast: bool = False,
        stream_to_ui: bool = True,
    ) -> AIMessage:
        """Returns the model's AIMessage (keeping its id, so the streamed message
        and the stored one line up in the UI) with content flattened to a string."""
        if self.offline:
            return AIMessage(fallback())
        try:
            cfg = config if stream_to_ui else quiet(config)
            result: Any = await self.model(fast=fast).ainvoke(_to_messages(messages), config=cfg)
            content = result.content
            if isinstance(content, list):  # content blocks (Anthropic, Gemini)
                content = "".join(
                    b.get("text", "") if isinstance(b, dict) and b.get("type", "text") == "text" else ""
                    for b in content
                )
            return AIMessage(str(content), id=result.id)
        except Exception as exc:
            log.warning("text call failed (%s); using fallback", exc)
            return AIMessage(fallback())


_llm: LLM | None = None


def get_llm() -> LLM:
    global _llm
    if _llm is None:
        _llm = LLM()
    return _llm


def set_llm(llm: LLM | None) -> None:
    """Override the process-wide LLM (used by tests)."""
    global _llm
    _llm = llm
