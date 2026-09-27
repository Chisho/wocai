"""The mock's policy hook: a scripted agent for the browser test, used when
the response queue is empty."""

import json

from tests.mock_openai import MockOpenAI, ok_text, ok_text_cached, ok_text_deepseek


async def test_a_policy_answers_when_the_queue_is_empty():
    mock = MockOpenAI(policy=lambda body: ok_text(f"policy saw {len(body['messages'])} messages"))
    async with mock.client() as http:
        res = await http.post("/chat/completions", json={"messages": [{"role": "user", "content": "hi"}]})
    assert res.json()["choices"][0]["message"]["content"] == "policy saw 1 messages"


async def test_a_pushed_response_wins_over_the_policy():
    mock = MockOpenAI(policy=lambda body: ok_text("policy"))
    mock.push(ok_text("pushed"))
    async with mock.client() as http:
        res = await http.post("/chat/completions", json={"messages": []})
    assert res.json()["choices"][0]["message"]["content"] == "pushed"


async def test_ok_text_cached_reports_the_zai_shaped_field():
    mock = MockOpenAI()
    mock.push(ok_text_cached("hi", 80))
    async with mock.client() as http:
        res = await http.post("/chat/completions", json={"messages": []})
    usage = res.json()["usage"]
    assert usage["prompt_tokens_details"]["cached_tokens"] == 80


async def test_ok_text_deepseek_reports_the_deepseek_shaped_field():
    mock = MockOpenAI()
    mock.push(ok_text_deepseek("hi", 60))
    async with mock.client() as http:
        res = await http.post("/chat/completions", json={"messages": []})
    usage = res.json()["usage"]
    assert usage["prompt_cache_hit_tokens"] == 60


async def test_raw_bodies_records_the_exact_request_bytes():
    mock = MockOpenAI()
    mock.push(ok_text("hi"))
    payload = {"messages": [{"role": "user", "content": "hi"}]}
    async with mock.client() as http:
        await http.post("/chat/completions", json=payload)
    assert len(mock.raw_bodies) == 1
    assert json.loads(mock.raw_bodies[0]) == payload
