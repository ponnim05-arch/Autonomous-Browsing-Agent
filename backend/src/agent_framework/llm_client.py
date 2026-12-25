"""
llm_client.py — Unified LLM interface for Gemini, OpenAI, and Anthropic.

Usage:
    client = LLMClient(config)
    response, tokens = await client.complete("Your prompt here")
"""

from __future__ import annotations

import asyncio
import logging
import time
from contextvars import ContextVar
from typing import Any, Optional

from tenacity import retry, wait_exponential, retry_if_exception

from .config import AgentConfig, default_config

logger = logging.getLogger(__name__)


class LLMError(Exception):
    """Raised when all LLM providers fail."""


# Set by a run to have every model call made on its behalf counted, whichever
# LLMClient instance makes it. Each asyncio task sees its own value.
usage_collector: ContextVar[Any] = ContextVar("llm_usage_collector", default=None)


def _transient(exc: BaseException) -> bool:
    """Worth sending again: no answer at all, rate limited, or a server error."""
    if isinstance(exc, LLMError):
        return False
    status = getattr(exc, "status_code", None)
    return status is None or status in (408, 409, 429) or status >= 500


_quick_wait = wait_exponential(multiplier=1, min=2, max=10)
_busy_wait = wait_exponential(multiplier=1, min=2, max=20)


_BUSY = (429, 502, 503, 504)


def _is_busy(state: Any) -> bool:
    return getattr(state.outcome.exception(), "status_code", None) in _BUSY


def _wait(state: Any) -> float:
    return (_busy_wait if _is_busy(state) else _quick_wait)(state)


def _stop(state: Any) -> bool:
    """Three attempts. A busy provider gets eight, over about 70 seconds: NVIDIA's shared
    models refuse some requests and take the next one a few seconds later."""
    return state.attempt_number >= (8 if _is_busy(state) else 3)


_PROVIDER_NAMES = {"nvidia": "NVIDIA", "deepseek": "NVIDIA", "gemini": "Google",
                   "openai": "OpenAI", "anthropic": "Anthropic"}


def _as_llm_error(exc: Exception, provider: str) -> LLMError:
    """Say what to do about a refused key; pass anything else on as it is."""
    status = getattr(exc, "status_code", None)
    if status in (401, 403):
        name = _PROVIDER_NAMES.get(provider, provider)
        return LLMError(
            f"{name} refused the API key (error {status}). "
            f"Enter a working {name} key in Settings, under Model keys."
        )
    if status in _BUSY:
        name = _PROVIDER_NAMES.get(provider, provider)
        return LLMError(f"{name} is busy, or got too many requests from this key. Wait a few minutes and run the task again.")
    return LLMError(str(exc))


async def _metered(tier: str, call: Any) -> tuple[str, int]:
    """Await a provider call and report its cost to the active run."""
    started = time.time()
    text, tokens = await call
    collector = usage_collector.get()
    if collector is not None:
        collector.record_llm_call(tier, tokens=tokens, duration_ms=(time.time() - started) * 1000)
    return text, tokens


class LLMClient:
    """Async LLM client with automatic provider selection, retry, and model routing."""

    def __init__(self, config: AgentConfig = default_config):
        self.config = config
        self._provider = config.llm_provider.lower()
        self._nvidia_clients: dict[str, Any] = {}
        # Performance tracking
        self._call_count = 0
        self._fast_call_count = 0
        self._reasoning_call_count = 0
        self._total_input_tokens = 0
        self._total_output_tokens = 0

    @property
    def call_stats(self) -> dict:
        """Return current call statistics."""
        return {
            "total_calls": self._call_count,
            "fast_calls": self._fast_call_count,
            "reasoning_calls": self._reasoning_call_count,
            "total_input_tokens": self._total_input_tokens,
            "total_output_tokens": self._total_output_tokens,
        }

    def reset_stats(self) -> None:
        """Reset call statistics for a new task."""
        self._call_count = 0
        self._fast_call_count = 0
        self._reasoning_call_count = 0
        self._total_input_tokens = 0
        self._total_output_tokens = 0

    # ── Public API ────────────────────────────────────────────────

    async def complete(self, prompt: str, temperature: Optional[float] = None) -> tuple[str, int]:
        """
        Send a prompt and return (response_text, tokens_used).
        A few attempts, with exponential backoff, on transient errors only (see _stop).
        """
        self._call_count += 1
        temp = temperature if temperature is not None else self.config.llm_temperature
        try:
            if self._provider in ("nvidia", "deepseek"):
                return await _metered("default", self._call_nvidia(prompt, temp))
            elif self._provider == "gemini":
                return await _metered("default", self._call_gemini(prompt, temp))
            elif self._provider == "openai":
                return await _metered("default", self._call_openai(prompt, temp))
            elif self._provider == "anthropic":
                return await _metered("default", self._call_anthropic(prompt, temp))
            else:
                # Default fallback to NVIDIA
                return await _metered("default", self._call_nvidia(prompt, temp))
        except Exception as e:
            logger.error(f"LLM call failed ({self._provider}): {e}")
            raise _as_llm_error(e, self._provider) from e

    async def complete_fast(self, prompt: str, temperature: float = 0.1) -> tuple[str, int]:
        """
        Use the fast/lightweight model for simple tasks.
        Lower max_tokens, faster response.
        """
        self._call_count += 1
        self._fast_call_count += 1
        if self._provider != "nvidia":
            return await self.complete(prompt, temperature)

        logger.debug(f"[LLM] Fast model call ({self.config.fast_model})")
        try:
            return await _metered("fast", self._call_nvidia_model(
                prompt, temperature,
                model=self.config.fast_model,
                max_tokens=self.config.fast_model_max_tokens,
                thinking=False,
                api_key=self._api_key_for_model(self.config.fast_model),
            ))
        except Exception as e:
            if self.config.fast_model == self.config.llm_model:
                raise _as_llm_error(e, self._provider) from e  # the fallback would be the same model
            logger.warning(f"[LLM] Fast model failed: {e}. Falling back to default.")
            return await self.complete(prompt, temperature)

    async def complete_reasoning(self, prompt: str, temperature: float = 0.2) -> tuple[str, int]:
        """
        Use the strong reasoning model for complex tasks.
        Higher max_tokens, deeper reasoning.
        """
        self._call_count += 1
        self._reasoning_call_count += 1
        if self._provider != "nvidia":
            return await self.complete(prompt, temperature)

        logger.debug(f"[LLM] Reasoning model call ({self.config.reasoning_model})")
        try:
            return await _metered("reasoning", self._call_nvidia_model(
                prompt, temperature,
                model=self.config.reasoning_model,
                max_tokens=self.config.reasoning_model_max_tokens,
                thinking=self.config.llm_thinking,
                api_key=self._api_key_for_model(self.config.reasoning_model),
            ))
        except Exception as e:
            if self.config.reasoning_model == self.config.llm_model:
                raise _as_llm_error(e, self._provider) from e  # the fallback would be the same model
            logger.warning(f"[LLM] Reasoning model failed: {e}. Falling back to default.")
            return await self.complete(prompt, temperature)

    # ── NVIDIA (DeepSeek & OpenAI-compatible) ─────────────────────

    def _api_key_for_model(self, model: str) -> str:
        if model == self.config.fast_model and self.config.nvidia_fast_api_key:
            return self.config.nvidia_fast_api_key
        if model == self.config.reasoning_model and self.config.nvidia_reasoning_api_key:
            return self.config.nvidia_reasoning_api_key
        return self.config.nvidia_api_key

    def _set_thinking(self, kwargs: dict, thinking: bool) -> None:
        """
        Always say whether to reason. Leaving it out means "on" at the server:
        several times slower, and it can spend all of max_tokens before any
        answer is written.
        """
        options: dict = {"thinking": thinking, "enable_thinking": thinking}
        if thinking:
            options["reasoning_effort"] = self.config.llm_reasoning_effort
            kwargs["top_p"] = 0.95
        kwargs["extra_body"] = {"chat_template_kwargs": options}

    def _get_nvidia_client(self, api_key: str | None = None):
        from openai import AsyncOpenAI

        resolved_api_key = api_key or self.config.nvidia_api_key or self.config.openai_api_key
        if not resolved_api_key:
            raise LLMError("NVIDIA_API_KEY is not set.")

        if resolved_api_key not in self._nvidia_clients:
            self._nvidia_clients[resolved_api_key] = AsyncOpenAI(
                base_url=self.config.nvidia_base_url,
                api_key=resolved_api_key,
                default_headers={"Accept": "application/json"},
                timeout=self.config.llm_timeout_sec,
                max_retries=0,
            )
        return self._nvidia_clients[resolved_api_key]

    @retry(
        stop=_stop,
        wait=_wait,
        retry=retry_if_exception(_transient),
        reraise=True,
    )
    async def _call_nvidia_model(
        self, prompt: str, temperature: float, *,
        model: str, max_tokens: int, thinking: bool = False, api_key: str | None = None,
    ) -> tuple[str, int]:
        """Call NVIDIA API with explicit model and token limit."""
        client = self._get_nvidia_client(api_key)

        kwargs: dict = {
            "model": model,
            "messages": [{"role": "user", "content": prompt}],
            "temperature": temperature,
            "max_tokens": max_tokens,
            "stream": False,
        }

        self._set_thinking(kwargs, thinking)

        try:
            resp = await client.chat.completions.create(**kwargs)
        except Exception as exc:
            if "extra_body" in kwargs and any(
                k in str(exc).lower()
                for k in ("extra_body", "chat_template_kwargs", "extra_fields", "validation")
            ):
                kwargs.pop("extra_body", None)
                resp = await client.chat.completions.create(**kwargs)
            else:
                raise

        message = resp.choices[0].message
        text = message.content or ""
        reasoning = getattr(message, "reasoning", None) or getattr(message, "reasoning_content", None)
        if reasoning:
            logger.debug(f"[LLM] Reasoning: {reasoning[:100]}")
        if not text and reasoning:
            text = reasoning

        tokens = resp.usage.total_tokens if resp.usage else len(text) // 4
        return text, int(tokens)

    @retry(
        stop=_stop,
        wait=_wait,
        retry=retry_if_exception(_transient),
        reraise=True,
    )
    async def _call_nvidia(self, prompt: str, temperature: float) -> tuple[str, int]:
        model_name = self.config.llm_model
        client = self._get_nvidia_client(self._api_key_for_model(model_name))

        kwargs: dict = {
            "model": model_name,
            "messages": [{"role": "user", "content": prompt}],
            "temperature": temperature,
            "max_tokens": self.config.max_tokens_per_call,
            "stream": False,
        }

        self._set_thinking(kwargs, self.config.llm_thinking)

        try:
            resp = await client.chat.completions.create(**kwargs)
        except Exception as exc:
            # Fallback if extra_body is not supported by target model
            if "extra_body" in kwargs and any(k in str(exc).lower() for k in ("extra_body", "chat_template_kwargs", "extra_fields", "validation")):
                kwargs.pop("extra_body", None)
                resp = await client.chat.completions.create(**kwargs)
            else:
                raise

        message = resp.choices[0].message
        text = message.content or ""
        reasoning = getattr(message, "reasoning", None) or getattr(message, "reasoning_content", None)
        if reasoning:
            logger.debug(f"LLM Reasoning: {reasoning}")
        if not text and reasoning:
            text = reasoning

        tokens = resp.usage.total_tokens if resp.usage else len(text) // 4
        return text, int(tokens)

    # ── Gemini ────────────────────────────────────────────────────

    @retry(
        stop=_stop,
        wait=_wait,
        retry=retry_if_exception(_transient),
        reraise=True,
    )
    async def _call_gemini(self, prompt: str, temperature: float) -> tuple[str, int]:
        api_key = self.config.gemini_api_key
        if not api_key:
            raise LLMError("GEMINI_API_KEY is not set.")

        try:
            # New official Google GenAI SDK (google-genai)
            from google import genai
            from google.genai import types

            client = genai.Client(api_key=api_key)
            gen_config = types.GenerateContentConfig(
                temperature=temperature,
                max_output_tokens=self.config.max_tokens_per_call,
            )
            response = await asyncio.to_thread(
                client.models.generate_content,
                model=self.config.llm_model,
                contents=prompt,
                config=gen_config,
            )
            text = response.text or ""
            tokens = getattr(response.usage_metadata, "total_token_count", len(text) // 4)
            return text, int(tokens)
        except (ImportError, AttributeError):
            # Fallback to google-generativeai
            import google.generativeai as legacy_genai

            legacy_genai.configure(api_key=api_key)
            model = legacy_genai.GenerativeModel(
                model_name=self.config.llm_model,
                generation_config=legacy_genai.GenerationConfig(
                    temperature=temperature,
                    max_output_tokens=self.config.max_tokens_per_call,
                ),
            )
            response = await asyncio.to_thread(model.generate_content, prompt)
            text = response.text or ""
            tokens = getattr(response.usage_metadata, "total_token_count", len(text) // 4)
            return text, int(tokens)

    # ── OpenAI ────────────────────────────────────────────────────

    @retry(
        stop=_stop,
        wait=_wait,
        retry=retry_if_exception(_transient),
        reraise=True,
    )
    async def _call_openai(self, prompt: str, temperature: float) -> tuple[str, int]:
        from openai import AsyncOpenAI  # lazy import

        api_key = self.config.openai_api_key
        if not api_key:
            raise LLMError("OPENAI_API_KEY is not set.")
        client = AsyncOpenAI(api_key=api_key, timeout=self.config.llm_timeout_sec, max_retries=0)

        resp = await client.chat.completions.create(
            model=self.config.llm_model,
            messages=[{"role": "user", "content": prompt}],
            temperature=temperature,
            max_tokens=self.config.max_tokens_per_call,
        )
        text = resp.choices[0].message.content or ""
        tokens = resp.usage.total_tokens if resp.usage else len(text) // 4
        return text, tokens

    # ── Anthropic ─────────────────────────────────────────────────

    @retry(
        stop=_stop,
        wait=_wait,
        retry=retry_if_exception(_transient),
        reraise=True,
    )
    async def _call_anthropic(self, prompt: str, temperature: float) -> tuple[str, int]:
        import anthropic as ant  # lazy import

        api_key = self.config.anthropic_api_key
        if not api_key:
            raise LLMError("ANTHROPIC_API_KEY is not set.")
        client = ant.AsyncAnthropic(api_key=api_key, timeout=self.config.llm_timeout_sec, max_retries=0)

        resp = await client.messages.create(
            model=self.config.llm_model,
            max_tokens=self.config.max_tokens_per_call,
            temperature=temperature,
            messages=[{"role": "user", "content": prompt}],
        )
        text = resp.content[0].text if resp.content else ""
        tokens = resp.usage.input_tokens + resp.usage.output_tokens
        return text, tokens
