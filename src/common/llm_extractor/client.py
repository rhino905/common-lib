"""Anthropic API client for Claude-based market extraction."""

from __future__ import annotations

import logging
from dataclasses import dataclass

from ._api_key import load_api_key_from_env_file
from ._client_helpers import extract_text, request_with_retries

logger = logging.getLogger(__name__)

_ANTHROPIC_VERSION = "2023-06-01"

_MODEL_COSTS: dict[str, tuple[float, float]] = {
    "claude-haiku-4-5": (1.0, 5.0),
    "claude-opus-4": (15.0, 75.0),
    "claude-opus-4-6": (5.0, 25.0),
}


@dataclass(frozen=True)
class MessageResponse:
    """Structured response from the Anthropic Messages API."""

    text: str
    input_tokens: int
    output_tokens: int


class AnthropicClient:
    """Client for the Anthropic Messages API."""

    def __init__(self, *, model: str, max_tokens: int, temperature: float | None = None, api_key: str | None = None) -> None:
        """Initialize the client with model, max_tokens, and an API key."""
        if api_key:
            self._api_key = api_key
        else:
            loaded_key = load_api_key_from_env_file("ANTHROPIC_API_KEY")
            if not loaded_key:
                raise ValueError("ANTHROPIC_API_KEY not found in ~/.env")
            self._api_key = loaded_key
        self._model = model
        self._max_tokens = max_tokens
        self._temperature = temperature
        costs = _MODEL_COSTS[model]
        self._input_cost_per_mtok = costs[0]
        self._output_cost_per_mtok = costs[1]
        self._total_input_tokens = 0
        self._total_output_tokens = 0
        logger.info("Initialized AnthropicClient (model: %s)", self._model)

    async def send_message(
        self,
        system_prompt: str,
        user_content: str,
        *,
        json_prefill: str | None = "{",
        tools: list[dict] | None = None,
        thinking_budget: int | None = None,
    ) -> MessageResponse:
        """Send a message to Claude and return a structured response."""
        messages = [{"role": "user", "content": user_content}]
        if json_prefill:
            messages.append({"role": "assistant", "content": json_prefill})

        payload: dict = {
            "model": self._model,
            "max_tokens": self._max_tokens,
            "system": system_prompt,
            "messages": messages,
        }
        if thinking_budget is not None:
            payload["thinking"] = {"type": "enabled", "budget_tokens": thinking_budget}
        elif self._temperature is not None:
            payload["temperature"] = self._temperature
        if tools:
            payload["tools"] = tools
        headers: dict[str, str] = {
            "x-api-key": self._api_key,
            "anthropic-version": _ANTHROPIC_VERSION,
            "content-type": "application/json",
        }
        if tools and any("type" in t and t["type"].startswith("web_search") for t in tools):
            headers["anthropic-beta"] = "web-search-2025-03-05"
        data = await request_with_retries(payload, headers)
        self._accumulate_usage(data)
        text = extract_text(data)

        if json_prefill:
            text = json_prefill + text

        usage = data["usage"]
        return MessageResponse(
            text=text,
            input_tokens=usage["input_tokens"],
            output_tokens=usage["output_tokens"],
        )

    def _accumulate_usage(self, data: dict) -> None:
        """Accumulate token usage from API response."""
        usage = data["usage"]
        self._total_input_tokens += usage["input_tokens"]
        self._total_output_tokens += usage["output_tokens"]

    def compute_call_cost(self, input_tokens: int, output_tokens: int) -> float:
        """Calculate cost in USD for a single call's token usage."""
        input_cost = (input_tokens / 1_000_000) * self._input_cost_per_mtok
        output_cost = (output_tokens / 1_000_000) * self._output_cost_per_mtok
        return input_cost + output_cost

    def get_usage(self) -> tuple[int, int]:
        """Return (total_input_tokens, total_output_tokens)."""
        return self._total_input_tokens, self._total_output_tokens

    def get_cost(self) -> float:
        """Calculate total cost in USD based on token usage."""
        input_cost = (self._total_input_tokens / 1_000_000) * self._input_cost_per_mtok
        output_cost = (self._total_output_tokens / 1_000_000) * self._output_cost_per_mtok
        return input_cost + output_cost

    def reset_usage(self) -> None:
        """Reset token counters."""
        self._total_input_tokens = 0
        self._total_output_tokens = 0


__all__ = ["AnthropicClient", "MessageResponse"]
