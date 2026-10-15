"""An in-process OpenAI-compatible endpoint for adapter tests.

Deliberately NOT in `wocai/`: nothing that fakes a provider may ship in the
product.

Written as a plain ASGI app with no test-framework coupling, so Phase 5's
Playwright happy path can serve `MockOpenAI().app` under uvicorn on a real
port and point a real model entry at it. A monkeypatched function could not
be served that way, and `ASGITransport` only works in-process.
"""

from __future__ import annotations

from collections import deque
from typing import Callable

import httpx
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse


def ok_text(content: str, *, prompt: int = 11, completion: int = 7) -> tuple[int, dict]:
    return 200, {
        "choices": [{"message": {"role": "assistant", "content": content}, "finish_reason": "stop"}],
        "usage": {"prompt_tokens": prompt, "completion_tokens": completion},
    }


def cut_text(content: str | None, *, prompt: int = 11, completion: int = 4096) -> tuple[int, dict]:
    """A reply cut at the output limit: `finish_reason` is "length" (CR-013)."""
    return 200, {
        "choices": [{"message": {"role": "assistant", "content": content}, "finish_reason": "length"}],
        "usage": {"prompt_tokens": prompt, "completion_tokens": completion},
    }


def with_reasoning(reply: tuple[int, dict], reasoning: str) -> tuple[int, dict]:
    """The same reply with `reasoning_content` on its message (CR-014)."""
    status, payload = reply
    message = {**payload["choices"][0]["message"], "reasoning_content": reasoning}
    choice = {**payload["choices"][0], "message": message}
    return status, {**payload, "choices": [choice]}


def stopped_reply(finish_reason: str, *, completion: int = 0) -> tuple[int, dict]:
    """A reply with no words and no tool call that the provider ended for a
    named cause: `sensitive`, `model_context_window_exceeded`, `network_error`."""
    return 200, {
        "choices": [
            {"message": {"role": "assistant", "content": None}, "finish_reason": finish_reason}
        ],
        "usage": {"prompt_tokens": 11, "completion_tokens": completion},
    }


def ok_text_cached(content: str, cached: int, *, prompt: int = 11, completion: int = 7) -> tuple[int, dict]:
    """A reply reporting cache use z.AI's way: `prompt_tokens_details.cached_tokens`."""
    return 200, {
        "choices": [{"message": {"role": "assistant", "content": content}, "finish_reason": "stop"}],
        "usage": {
            "prompt_tokens": prompt,
            "completion_tokens": completion,
            "prompt_tokens_details": {"cached_tokens": cached},
        },
    }


def ok_text_deepseek(content: str, hit: int, *, prompt: int = 11, completion: int = 7) -> tuple[int, dict]:
    """A reply reporting cache use DeepSeek's way: a top-level `prompt_cache_hit_tokens`."""
    return 200, {
        "choices": [{"message": {"role": "assistant", "content": content}, "finish_reason": "stop"}],
        "usage": {"prompt_tokens": prompt, "completion_tokens": completion, "prompt_cache_hit_tokens": hit},
    }


def ok_tool_call(name: str, arguments: str, *, call_id: str = "call_1") -> tuple[int, dict]:
    """`arguments` is a raw JSON *string*, exactly as OpenAI sends it."""
    return 200, {
        "choices": [
            {
                "message": {
                    "role": "assistant",
                    "content": None,
                    "tool_calls": [
                        {
                            "id": call_id,
                            "type": "function",
                            "function": {"name": name, "arguments": arguments},
                        }
                    ],
                },
                "finish_reason": "tool_calls",
            }
        ],
        "usage": {"prompt_tokens": 13, "completion_tokens": 5},
    }


def usageless(content: str) -> tuple[int, dict]:
    """A provider that answers without a usage block — Ollama and LM Studio do."""
    return 200, {"choices": [{"message": {"role": "assistant", "content": content}}]}


Policy = Callable[[dict], tuple[int, dict]]


class MockOpenAI:
    def __init__(self, policy: Policy | None = None) -> None:
        self.responses: deque[tuple[int, dict]] = deque()
        self.requests: list[dict] = []
        self.raw_bodies: list[bytes] = []
        """The exact request bytes, in order, before any parsing. Proof that
        what the adapter sent on the wire is what the test thinks it sent —
        `json.loads` round-trips a payload back to equality even when key
        order or number formatting changed underneath it."""
        # Answers when the queue is empty — a scripted agent for the browser
        # test, stateless: it reads the conversation it is handed.
        self.policy = policy
        self.app = FastAPI()

        @self.app.post("/chat/completions")
        async def completions(request: Request) -> JSONResponse:  # noqa: ANN202
            self.raw_bodies.append(await request.body())
            body = await request.json()
            self.requests.append({"authorization": request.headers.get("authorization"), "body": body})
            if self.responses:
                status, payload = self.responses.popleft()
            elif self.policy is not None:
                status, payload = self.policy(body)
            else:
                status, payload = ok_text("default")
            return JSONResponse(status_code=status, content=payload)

    def push(self, *responses: tuple[int, dict]) -> None:
        self.responses.extend(responses)

    def client(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(
            transport=httpx.ASGITransport(app=self.app), base_url="http://mock"
        )
