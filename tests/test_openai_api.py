"""Exercise the provider request and response without a live key."""
import json

import httpx
import pytest

from jobapplier import llm
from jobapplier.config import Profile


@pytest.fixture
def openai_api(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "fake-test-key")
    monkeypatch.delenv("OPENAI_MODEL", raising=False)
    monkeypatch.delenv("OPENAI_REQUESTS_PER_MINUTE", raising=False)
    monkeypatch.setattr(llm, "_last_request_started", None)

    def simulate(handler):
        client = httpx.Client(transport=httpx.MockTransport(handler))
        monkeypatch.setattr(llm.httpx, "post", client.post)
        return client

    return simulate


def test_score_and_form_answer_use_luna(openai_api, monkeypatch):
    prompts = []
    request_times = []
    now = 0.0

    def advance_clock(seconds):
        nonlocal now
        now += seconds

    monkeypatch.setattr(llm, "monotonic", lambda: now)
    monkeypatch.setattr(llm, "sleep", advance_clock)

    def respond(request):
        assert request.url == "https://api.openai.com/v1/chat/completions"
        assert request.headers["Authorization"] == "Bearer fake-test-key"
        request_times.append(now)
        advance_clock(2)
        payload = json.loads(request.content)
        assert payload["model"] == "gpt-6-luna"
        assert payload["response_format"] == {"type": "json_object"}
        assert payload["reasoning_effort"] == "none"
        assert "temperature" not in payload
        prompts.append(payload["messages"][1]["content"])
        result = {"score": 90, "reason": "Backend fit"} if len(prompts) == 1 else {"answer": None}
        return httpx.Response(200, json={"choices": [{"message": {"content": json.dumps(result)}}]})

    profile = Profile(first_name="Test", last_name="User", email="test@example.com")
    with openai_api(respond):
        assert llm.score_job(profile, "Backend Engineer", "Example", "Pune, India", "Python") == (90, "Backend fit")
        assert llm.answer_question(profile, "Kubernetes certification?", "Backend Engineer", "Example", "Python") is None
    assert "Location: India only" in prompts[0]
    assert "Kubernetes certification?" in prompts[1]
    assert request_times == pytest.approx([0.0, 6.1])


def test_openai_quota_error(openai_api):
    with openai_api(lambda request: httpx.Response(429)):
        with pytest.raises(RuntimeError, match="OpenAI API rate limit or quota reached"):
            llm._chat_json("Respond with JSON.", "Test")
