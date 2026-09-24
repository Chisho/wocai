"""The mock's policy hook: a scripted agent for the browser test, used when
the response queue is empty."""

from tests.mock_openai import MockOpenAI, ok_text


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
