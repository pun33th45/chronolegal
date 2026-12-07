"""
LLM Provider factory — swap models by changing LLM_PROVIDER in .env.
Supported: ollama, openai, anthropic, groq

Each provider's client is built once and cached per unique configuration.
"""

import re
from functools import lru_cache
from typing import AsyncGenerator

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import BaseMessage, HumanMessage, SystemMessage
from loguru import logger

from app.core.config import settings
from app.core.exceptions import AppException, LLMError, LLMRateLimitedError
from app.services.ai.citations import normalize_citation_markers


@lru_cache(maxsize=4)
def _build_llm(
    provider: str,
    model: str,
    base_url: str,
    temperature: float,
    max_tokens: int,
    timeout: int,
) -> BaseChatModel:
    """Build and cache one LLM client per unique (provider, model, …) tuple."""
    if provider == "ollama":
        from langchain_ollama import ChatOllama

        return ChatOllama(
            model=model,
            base_url=base_url,
            temperature=temperature,
            num_predict=max_tokens,
            async_client_kwargs={"timeout": timeout},
        )

    if provider == "openai":
        from langchain_openai import ChatOpenAI

        # ChatOpenAI's stub lags its pydantic-alias/populate_by_name
        # runtime behavior: max_tokens aliases max_completion_tokens, and
        # api_key aliases openai_api_key (str auto-coerces to SecretStr).
        # Verified correct via direct construction + field inspection.
        return ChatOpenAI(  # type: ignore[call-arg]
            model=model,
            api_key=settings.OPENAI_API_KEY,  # type: ignore[arg-type]
            temperature=temperature,
            max_tokens=max_tokens,
            streaming=True,
        )

    if provider == "anthropic":
        from langchain_anthropic import ChatAnthropic

        # Same stub-vs-runtime gap as ChatOpenAI above: ChatAnthropic's
        # actual __init__ is (*args, **kwargs) with populate_by_name=True;
        # model/max_tokens are real fields, api_key aliases
        # anthropic_api_key (str auto-coerces to SecretStr). Verified via
        # direct construction + field inspection.
        return ChatAnthropic(  # type: ignore[call-arg]
            model=model,
            api_key=settings.ANTHROPIC_API_KEY,  # type: ignore[arg-type]
            temperature=temperature,
            max_tokens=max_tokens,
        )

    if provider == "groq":
        from langchain_groq import ChatGroq

        # ChatGroq's actual __init__ is (*args, **kwargs) with
        # populate_by_name=True; model_name/max_tokens are real fields,
        # api_key aliases groq_api_key and timeout aliases request_timeout
        # (str/int auto-coerce). Verified via direct construction + field
        # inspection, same as the ChatOpenAI/ChatAnthropic branches above.
        return ChatGroq(  # type: ignore[call-arg]
            model=model,
            api_key=settings.GROQ_API_KEY,  # type: ignore[arg-type]
            temperature=temperature,
            max_tokens=max_tokens,
            timeout=timeout,
            streaming=True,
            reasoning_effort=settings.GROQ_REASONING_EFFORT,
        )

    raise ValueError(f"Unsupported LLM provider: {provider}")


_PROVIDER_MODEL_SETTING = {
    "ollama": "LLM_MODEL",
    "openai": "OPENAI_MODEL",
    "anthropic": "ANTHROPIC_MODEL",
    "groq": "GROQ_MODEL",
}


def get_llm() -> BaseChatModel:
    """Return the cached LLM client for the currently configured provider."""
    provider = settings.LLM_PROVIDER.lower()
    model_setting = _PROVIDER_MODEL_SETTING.get(provider, "LLM_MODEL")
    return _build_llm(
        provider=provider,
        model=getattr(settings, model_setting),
        base_url=settings.ollama_base_url,
        temperature=settings.LLM_TEMPERATURE,
        max_tokens=settings.LLM_MAX_TOKENS,
        timeout=settings.LLM_TIMEOUT_SECONDS,
    )


def _extract_text(content: str | list[str | dict]) -> str:
    """BaseMessage.content is typed str | list[str | dict] because some
    providers (e.g. Anthropic, for multi-block or citation-bearing replies)
    return a list of content blocks instead of plain text. Concatenate the
    text portions so callers always get the plain string they expect."""
    if isinstance(content, str):
        return content
    parts = []
    for block in content:
        if isinstance(block, str):
            parts.append(block)
        elif isinstance(block, dict) and isinstance(block.get("text"), str):
            parts.append(block["text"])
    return "".join(parts)


def _provider_error(exc: Exception) -> AppException:
    """A provider failure as an application error the API reports clearly:
    429 with a "wait and retry" message for rate limits (Groq's free tier is
    8,000 tokens per minute), otherwise a generic 503. Provider details stay
    in the server log."""
    if getattr(exc, "status_code", None) == 429 or type(exc).__name__ == "RateLimitError":
        return LLMRateLimitedError(retry_after=_retry_after_seconds(exc))
    return LLMError("the language model request failed")


_TRY_AGAIN_RE = re.compile(r"try again in\s+(?:(\d+)m)?\s*([\d.]+)\s*(ms|s)\b", re.I)


def _retry_after_seconds(exc: Exception) -> float | None:
    """The provider's suggested wait before retrying, in seconds, or None.

    Prefers the HTTP Retry-After header (seconds); falls back to Groq's
    message text ("Please try again in 17.055s", "674.99ms", "1m2.5s")."""
    response = getattr(exc, "response", None)
    headers = getattr(response, "headers", None)
    if headers is not None:
        try:
            value = headers.get("retry-after")
            if value is not None:
                return max(0.0, float(value))
        except (TypeError, ValueError):
            pass
    m = _TRY_AGAIN_RE.search(str(exc))
    if not m:
        return None
    minutes, amount, unit = m.group(1), float(m.group(2)), m.group(3).lower()
    seconds = amount / 1000 if unit == "ms" else amount
    return seconds + (int(minutes) * 60 if minutes else 0)


async def generate_text(prompt: str, system_prompt: str | None = None) -> str:
    llm = get_llm()
    messages: list[BaseMessage] = []
    if system_prompt:
        messages.append(SystemMessage(content=system_prompt))
    messages.append(HumanMessage(content=prompt))

    try:
        response = await llm.ainvoke(messages)
        # "【1】" (gpt-oss) -> "[1]": every citation parser expects brackets.
        return normalize_citation_markers(_extract_text(response.content))
    except AppException:
        raise
    except Exception as e:
        logger.error(f"LLM generation failed: {e}")
        raise _provider_error(e) from e


async def stream_text(
    prompt: str,
    system_prompt: str | None = None,
) -> AsyncGenerator[str, None]:
    llm = get_llm()
    messages: list[BaseMessage] = []
    if system_prompt:
        messages.append(SystemMessage(content=system_prompt))
    messages.append(HumanMessage(content=prompt))

    try:
        async for chunk in llm.astream(messages):
            if hasattr(chunk, "content") and chunk.content:
                text = _extract_text(chunk.content)
                if text:
                    yield text
    except AppException:
        raise
    except Exception as e:
        logger.error(f"LLM streaming failed: {e}")
        raise _provider_error(e) from e
