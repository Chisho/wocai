from __future__ import annotations

import time

import httpx
from pydantic import BaseModel

from wocai.models.openai_compat import OpenAICompatAdapter
from wocai.models.types import Message, ModelAdapter, stop_reason
from wocai.store.config import ConfigStore

# Long enough to prove the round trip, short enough that a wedged provider
# does not hold an HTTP request open for two minutes.
TEST_TIMEOUT_S = 30.0
SAMPLE_LIMIT = 200


class TestConnectionResult(BaseModel):
    ok: bool
    latency_ms: int
    model: str
    sample: str
    message: str | None = None
    """Set when `ok` is false although the provider answered: the reply was
    cut at the entry's output limit (CR-013), or the provider ended it for a
    named cause (CR-014)."""


class ModelManager:
    """Turns a configured label into an adapter, and proves one works.

    Owns exactly one `httpx.AsyncClient` for the process: connection pooling
    across a run's dozens of calls is the difference between a TLS handshake
    per iteration and none.
    """

    def __init__(self, config: ConfigStore, client: httpx.AsyncClient | None = None) -> None:
        self._config = config
        self._client = client or httpx.AsyncClient()

    def adapter_for(self, label: str) -> ModelAdapter:
        """Build a fresh adapter per call, resolving the key each time.

        Not cached, deliberately: a user who rotates a key or edits a base URL
        expects the next run to use it, and a cached adapter would keep the old
        one until a restart — a bug that looks like the provider's fault.
        """
        entry = self._config.entry(label)
        return OpenAICompatAdapter(
            label=entry.label,
            base_url=entry.base_url,
            model=entry.model,
            api_key=self._config.resolve_key(entry),
            temperature=entry.temperature,
            max_tokens=entry.max_tokens,
            client=self._client,
            send_reasoning=entry.send_reasoning,
            reasoning_effort=entry.reasoning_effort,
        )

    async def test_connection(self, label: str) -> TestConnectionResult:
        """A real round trip (SPEC §8). Costs a handful of tokens, on purpose:
        anything cheaper would prove the URL parses, not that the model answers.
        """
        entry = self._config.entry(label)
        adapter = self.adapter_for(label)
        started = time.perf_counter()
        response = await adapter.complete(
            [Message(role="user", content="Reply with the single word: ok")], []
        )
        elapsed_ms = int((time.perf_counter() - started) * 1000)
        if response.finish_reason == "length":
            # The provider answered, but every stage and every turn would end
            # the same way: the limit is too low for this model.
            return TestConnectionResult(
                ok=False,
                latency_ms=elapsed_ms,
                model=entry.model,
                sample=(response.message.content or "")[:SAMPLE_LIMIT],
                message=(
                    f"The reply was cut at the output limit (max_tokens {entry.max_tokens}). "
                    "Raise max_tokens for this model in Settings → Models."
                ),
            )
        stopped = stop_reason(response.finish_reason, entry.label, entry.context_window)
        if stopped is not None:
            return TestConnectionResult(
                ok=False,
                latency_ms=elapsed_ms,
                model=entry.model,
                sample=(response.message.content or "")[:SAMPLE_LIMIT],
                message=stopped,
            )
        return TestConnectionResult(
            ok=True,
            latency_ms=elapsed_ms,
            model=entry.model,
            sample=(response.message.content or "")[:SAMPLE_LIMIT],
        )

    async def aclose(self) -> None:
        await self._client.aclose()
