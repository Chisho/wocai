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
        # Answers when the queue is empty — a scripted agent for the browser
        # test, stateless: it reads the conversation it is handed.
        self.policy = policy
        self.app = FastAPI()

        @self.app.post("/chat/completions")
        async def completions(request: Request) -> JSONResponse:  # noqa: ANN202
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
