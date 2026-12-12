"""The connection to Claude: what is sent, and what its answers and errors become."""

from __future__ import annotations

import json
from typing import Any

import httpx2
import pytest
from anthropic import DefaultHttpxClient

from app.config import Settings
from app.providers.base import (
    ProviderDataError,
    ProviderNotConfiguredError,
    ProviderUnavailableError,
)
from app.providers.claude import ClaudeModel, ModelAnswer

ANSWER = {"answered": True, "claims": [{"text": "It sells {F1}.", "quotes": ["a quote"]}]}


class Api:
    """Answers every request the same way and keeps the requests."""

    def __init__(self, status: int = 200, body: dict[str, Any] | None = None, **changes: Any):
        self.requests: list[httpx2.Request] = []
        self.status = status
        self.body = body or {
            "id": "msg_1",
            "type": "message",
            "role": "assistant",
            "model": "claude-opus-5-5",
            "content": [{"type": "text", "text": json.dumps(ANSWER)}],
            "stop_reason": "end_turn",
            "stop_sequence": None,
            "usage": {
                "input_tokens": 100,
                "output_tokens": 1_000,
                "cache_creation_input_tokens": 20_000,
                "cache_read_input_tokens": 10_000,
            },
            **changes,
        }

    def ask(self, key: str = "test-key", *, more_to_come: bool = True) -> ModelAnswer:
        def answer(request: httpx2.Request) -> httpx2.Response:
            self.requests.append(request)
            return httpx2.Response(self.status, json=self.body, headers={"x-should-retry": "false"})

        client = DefaultHttpxClient(transport=httpx2.MockTransport(answer))
        model = ClaudeModel(key, "claude-opus-5-5", http_client=client)
        return model.ask(
            instructions="Be careful.",
            sources="<figures/>",
            question="Why?",
            more_to_come=more_to_come,
        )


def test_the_request_and_the_answer(monkeypatch: pytest.MonkeyPatch) -> None:
    # Other credentials and addresses on the computer must not be used.
    monkeypatch.setenv("ANTHROPIC_BASE_URL", "https://elsewhere.test")
    monkeypatch.setenv("ANTHROPIC_AUTH_TOKEN", "someone-elses")
    api = Api()
    result = api.ask()

    (request,) = api.requests
    assert request.url.host == "api.anthropic.com"
    assert request.headers["authorization"] == "Bearer test-key"
    assert "someone-elses" not in str(request.headers)
    body = json.loads(request.content)
    assert body["model"] == "claude-opus-5-5"
    assert body["system"] == "Be careful."
    assert body["messages"][0]["content"][0]["cache_control"] == {"type": "ephemeral"}
    assert body["output_config"]["format"]["type"] == "json_schema"
    assert body["output_config"]["effort"] == "medium"

    assert result.answer.claims[0].text == "It sells {F1}."
    assert result.usage.input_tokens == 30_100
    # 100 at $4, 1,000 at $20, 20,000 at $5 and 10,000 at $0.20 per million
    assert result.usage.cost_usd == pytest.approx(0.0004 + 0.02 + 0.1 + 0.002)


def test_sources_are_only_cached_when_another_question_is_likely() -> None:
    api = Api()
    api.ask(more_to_come=False)
    assert b"cache_control" not in api.requests[0].content


def test_an_unknown_model_has_no_price() -> None:
    assert Api(model="claude-next").ask().usage.cost_usd is None


def test_without_a_key_nothing_is_sent() -> None:
    api = Api()
    with pytest.raises(ProviderNotConfiguredError, match="ANTHROPIC_API_KEY"):
        api.ask(key="  ")
    assert api.requests == []


@pytest.mark.parametrize(
    ("status", "error", "message"),
    [
        (401, ProviderNotConfiguredError, "refused the API key"),
        (429, ProviderUnavailableError, "limit"),
        (400, ProviderUnavailableError, "no credit left"),
        (500, ProviderUnavailableError, "HTTP 500"),
    ],
)
def test_errors_say_what_to_do(status: int, error: type[Exception], message: str) -> None:
    body = {
        "type": "error",
        "error": {"type": "some_error", "message": "Your credit balance is too low"},
    }
    if status == 500:
        body["error"] = {"type": "api_error", "message": "Oops"}
    with pytest.raises(error, match=message):
        Api(status, body).ask()


@pytest.mark.parametrize(
    "changes",
    [
        {"stop_reason": "refusal", "content": []},
        {"stop_reason": "max_tokens", "content": [{"type": "text", "text": '{"answered": tr'}]},
        {"content": [{"type": "text", "text": '{"something": "else"}'}]},
    ],
)
def test_unusable_answers_are_errors(changes: dict[str, Any]) -> None:
    with pytest.raises(ProviderDataError):
        Api(**changes).ask()


def test_printing_the_settings_hides_the_key() -> None:
    settings = Settings(_env_file=None, anthropic_api_key="secret-key")
    assert "secret-key" not in repr(settings)
