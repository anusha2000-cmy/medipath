"""Provider-agnostic LLM client with structured tool/function calling."""

from __future__ import annotations

import os
from typing import Any, Protocol

from backend.env import ensure_project_env_loaded

DEFAULT_ANTHROPIC_MODEL = "claude-sonnet-4-6"
DEFAULT_GEMINI_MODEL = "gemini-2.0-flash"


class LLMClient(Protocol):
    """Protocol for structured tool-calling LLM backends."""

    def call_tool(
        self,
        *,
        system: str,
        user_message: str,
        tool: dict[str, Any],
        max_tokens: int = 2048,
    ) -> dict[str, Any]:
        """Invoke a forced tool call and return the parsed tool input dict."""


class AnthropicLLMClient:
    """Anthropic Claude backend using tool use."""

    def __init__(self, api_key: str, model: str = DEFAULT_ANTHROPIC_MODEL) -> None:
        import anthropic

        self._model = model
        self._client = anthropic.Anthropic(api_key=api_key)

    def call_tool(
        self,
        *,
        system: str,
        user_message: str,
        tool: dict[str, Any],
        max_tokens: int = 2048,
    ) -> dict[str, Any]:
        response = self._client.messages.create(
            model=self._model,
            max_tokens=max_tokens,
            system=system,
            tools=[tool],
            tool_choice={"type": "tool", "name": tool["name"]},
            messages=[{"role": "user", "content": user_message}],
        )

        for block in response.content:
            if block.type == "tool_use" and block.name == tool["name"]:
                return block.input

        raise RuntimeError(
            f"Anthropic model did not return tool output for {tool['name']}."
        )


class GeminiLLMClient:
    """Google Gemini backend using function calling."""

    def __init__(self, api_key: str, model: str = DEFAULT_GEMINI_MODEL) -> None:
        from google import genai

        self._model = model
        self._client = genai.Client(api_key=api_key)

    def call_tool(
        self,
        *,
        system: str,
        user_message: str,
        tool: dict[str, Any],
        max_tokens: int = 2048,
    ) -> dict[str, Any]:
        from google.genai import types

        function_declaration = {
            "name": tool["name"],
            "description": tool.get("description", ""),
            "parameters": tool["input_schema"],
        }

        config = types.GenerateContentConfig(
            system_instruction=system,
            max_output_tokens=max_tokens,
            tools=[types.Tool(function_declarations=[function_declaration])],
            tool_config=types.ToolConfig(
                function_calling_config=types.FunctionCallingConfig(
                    mode="ANY",
                    allowed_function_names=[tool["name"]],
                )
            ),
        )

        response = self._client.models.generate_content(
            model=self._model,
            contents=user_message,
            config=config,
        )

        if not response.candidates:
            raise RuntimeError(
                f"Gemini model returned no candidates for tool {tool['name']}."
            )

        content = response.candidates[0].content
        if content is None or not content.parts:
            raise RuntimeError(
                f"Gemini model returned empty content for tool {tool['name']}."
            )

        for part in content.parts:
            function_call = part.function_call
            if function_call is None or function_call.name != tool["name"]:
                continue

            if function_call.args is None:
                return {}

            if isinstance(function_call.args, dict):
                return function_call.args

            return dict(function_call.args)

        raise RuntimeError(
            f"Gemini model did not return function output for {tool['name']}."
        )


def get_llm_provider() -> str:
    """Return the configured LLM provider name."""
    return os.environ.get("LLM_PROVIDER", "anthropic").strip().lower()


def create_llm_client() -> LLMClient:
    """Create an LLM client based on ``LLM_PROVIDER`` environment variable.

    Supported providers:

    - ``anthropic`` (default) — requires ``ANTHROPIC_API_KEY``
    - ``gemini`` — requires ``GEMINI_API_KEY`` or ``GOOGLE_API_KEY``

    Optional model overrides:

    - ``ANTHROPIC_MODEL`` (default: claude-sonnet-4-6)
    - ``GEMINI_MODEL`` (default: gemini-2.0-flash)
    """
    ensure_project_env_loaded()
    provider = get_llm_provider()

    if provider == "anthropic":
        api_key = (os.environ.get("ANTHROPIC_API_KEY") or "").strip()
        if not api_key:
            raise ValueError(
                "ANTHROPIC_API_KEY environment variable is not set."
            )
        model = os.environ.get("ANTHROPIC_MODEL", DEFAULT_ANTHROPIC_MODEL)
        return AnthropicLLMClient(api_key=api_key, model=model)

    if provider == "gemini":
        api_key = (
            os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY") or ""
        ).strip()
        if not api_key:
            raise ValueError(
                "GEMINI_API_KEY or GOOGLE_API_KEY environment variable is not set."
            )
        model = os.environ.get("GEMINI_MODEL", DEFAULT_GEMINI_MODEL)
        return GeminiLLMClient(api_key=api_key, model=model)

    raise ValueError(
        f"Unsupported LLM_PROVIDER '{provider}'. Use 'anthropic' or 'gemini'."
    )
