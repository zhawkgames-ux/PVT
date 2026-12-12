"""Claude, Anthropic's language model, through the official SDK.

API:    https://platform.claude.com/docs
Costs:  each request is billed to the owner of the key. ``PRICES`` is only for the estimate that
        the page shows; the bill is in the Claude Console.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any, Protocol

import anthropic
from pydantic import BaseModel, Field, ValidationError

from app.providers.base import (
    ProviderDataError,
    ProviderNotConfiguredError,
    ProviderUnavailableError,
)

logger = logging.getLogger(__name__)

API_URL = "https://api.anthropic.com"
TIMEOUT_SECONDS = 120.0  # twice at most, with the retry; next.config.ts waits longer
MOST_OUTPUT_TOKENS = 16_000

# US dollars per million tokens: input, output, cache write, cache read. Checked 2026-12-12.
PRICES = {
    "claude-opus-5-5": (4.00, 20.00, 5.00, 0.20),
    "claude-sonnet-5-5": (2.00, 10.00, 2.50, 0.10),
}


class ClaimFormat(BaseModel):
    text: str = Field(description="One or two sentences, with placeholders such as {F3}.")
    quotes: list[str] = Field(description="Word for word from the sources. Can be empty.")


class AnswerFormat(BaseModel):
    answered: bool = Field(description="False when the sources don't answer the question.")
    claims: list[ClaimFormat]


@dataclass(frozen=True, slots=True)
class Usage:
    input_tokens: int  # all of them, cached or not
    output_tokens: int
    cost_usd: float | None  # an estimate; None for a model without a known price


@dataclass(frozen=True, slots=True)
class ModelAnswer:
    answer: AnswerFormat
    model: str
    usage: Usage


class LanguageModel(Protocol):
    name: str
    is_configured: bool

    def ask(
        self, *, instructions: str, sources: str, question: str, more_to_come: bool
    ) -> ModelAnswer:
        """Answer from the sources. Raise a ProviderError subclass on failure.

        ``more_to_come`` says that another question about the same sources is likely.
        """
        ...


class ClaudeModel:
    """Uses only the key from this app's settings.

    The SDK would also pick up other credentials and addresses on this computer. This app costs
    money per question, so it must never spend from an account nobody chose for it.
    """

    def __init__(self, api_key: str, model: str, *, http_client: Any = None) -> None:
        self.name = model
        self.is_configured = bool(api_key.strip())
        self._client = (
            anthropic.Anthropic(
                api_key=api_key.strip(),
                base_url=API_URL,
                timeout=TIMEOUT_SECONDS,
                max_retries=1,
                http_client=http_client,
            )
            if self.is_configured
            else None
        )

    def ask(
        self, *, instructions: str, sources: str, question: str, more_to_come: bool
    ) -> ModelAnswer:
        if self._client is None:
            raise ProviderNotConfiguredError(
                "The assistant needs an API key. Add ANTHROPIC_API_KEY to backend/.env and restart "
                "the backend."
            )
        text: dict[str, Any] = {"type": "text", "text": sources}
        if more_to_come:
            # Storing the sources for five minutes costs 25% more once, and then saves 95%.
            text["cache_control"] = {"type": "ephemeral"}
        try:
            response = self._client.beta.messages.parse(
                model=self.name,
                max_tokens=MOST_OUTPUT_TOKENS,
                system=instructions,
                messages=[
                    {
                        "role": "user",
                        "content": [
                            text,
                            {"type": "text", "text": f"<question>{question}</question>"},
                        ],
                    }
                ],
                output_config={"effort": "medium"},
                output_format=AnswerFormat,
                # If a safety filter declines a harmless question, another model answers it.
                betas=["server-side-fallback-2026-07-01"],
                fallbacks="default",
            )
        except (anthropic.AuthenticationError, anthropic.PermissionDeniedError) as exc:
            raise ProviderNotConfiguredError(
                "Anthropic refused the API key. Check ANTHROPIC_API_KEY in backend/.env."
            ) from exc
        except anthropic.RateLimitError as exc:
            raise ProviderUnavailableError(
                "Anthropic's request limit is reached. Try again in a minute."
            ) from exc
        except anthropic.APITimeoutError as exc:
            raise ProviderUnavailableError("The assistant took too long to answer.") from exc
        except anthropic.APIConnectionError as exc:
            raise ProviderUnavailableError("Can't reach Anthropic's API.") from exc
        except anthropic.APIStatusError as exc:
            logger.warning("Anthropic API error %s: %s", exc.status_code, exc.message)
            if exc.status_code == 402 or "credit balance" in exc.message.lower():
                raise ProviderUnavailableError(
                    "The Anthropic account has no credit left. Add some in the Claude Console."
                ) from exc
            raise ProviderUnavailableError(
                f"Anthropic's API returned an error (HTTP {exc.status_code})."
            ) from exc
        except ValidationError as exc:  # cut off in the middle, usually
            raise ProviderDataError("The assistant's answer was incomplete. Try again.") from exc

        if response.stop_reason == "refusal":
            raise ProviderDataError("The assistant declined to answer this question.")
        if response.parsed_output is None or response.stop_reason == "max_tokens":
            raise ProviderDataError("The assistant's answer was incomplete. Try again.")
        return ModelAnswer(response.parsed_output, response.model, _usage(response))


def _usage(response: Any) -> Usage:
    usage = response.usage
    written = usage.cache_creation_input_tokens or 0
    read = usage.cache_read_input_tokens or 0
    prices = PRICES.get(response.model)
    cost = None
    if prices:
        amounts = (usage.input_tokens, usage.output_tokens, written, read)
        cost = sum(n * price for n, price in zip(amounts, prices, strict=True)) / 1e6
    return Usage(usage.input_tokens + written + read, usage.output_tokens, cost)
