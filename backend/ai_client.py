"""
ai_client.py — Unified async AI caller for OpenAI-compatible APIs.

Works with Ollama Cloud, NVIDIA NIM, OpenAI, and any provider that
implements the /v1/chat/completions endpoint.

Usage:
    text = await call_ai(
        base_url="https://api.ollama.com/v1",
        api_key="...",
        model="deepseek-v3.2:cloud",
        system_prompt="You are helpful.",
        user_message="Hello!",
    )
"""

import asyncio
import json
import logging
import random
from typing import Any, Optional

import httpx

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Backoff helper
# ---------------------------------------------------------------------------

def _backoff_seconds(attempt: int, base: float = 1.0, cap: float = 20.0) -> float:
    """Exponential backoff with jitter."""
    exponential = min(cap, base * (2 ** max(0, attempt - 1)))
    jitter = random.uniform(0.0, exponential * 0.35)
    return exponential + jitter


# ---------------------------------------------------------------------------
# Main caller
# ---------------------------------------------------------------------------

async def call_ai(
    *,
    base_url: str,
    api_key: str,
    model: str,
    system_prompt: str,
    user_message: str,
    max_tokens: int = 4096,
    temperature: float = 0.3,
    max_attempts: int = 5,
    timeout_seconds: float = 90.0,
) -> str:
    """
    Call any OpenAI-compatible chat/completions endpoint.

    Args:
        base_url:  e.g. "https://api.ollama.com/v1" or "https://integrate.api.nvidia.com/v1"
        api_key:   Bearer token
        model:     Model identifier
        system_prompt: System message
        user_message:  User message
        max_tokens:    Max response tokens
        temperature:   Sampling temperature
        max_attempts:  Retry limit
        timeout_seconds: Per-request timeout

    Returns:
        The assistant's text response.

    Raises:
        RuntimeError on exhausted retries or non-retryable errors.
    """
    url = f"{base_url.rstrip('/')}/chat/completions"
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    }
    payload = {
        "model": model,
        "max_tokens": max_tokens,
        "temperature": temperature,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_message},
        ],
    }

    last_error: Optional[Exception] = None

    for attempt in range(1, max_attempts + 1):
        logger.info(
            "[ai_client] attempt=%s/%s model=%s url=%s",
            attempt, max_attempts, model, url,
        )
        try:
            timeout = httpx.Timeout(timeout=timeout_seconds, connect=15.0)
            async with httpx.AsyncClient(timeout=timeout, follow_redirects=True) as client:
                resp = await client.post(url, headers=headers, json=payload)

            status = resp.status_code

            # --- Retryable HTTP errors: 429 / 5xx ---
            if status == 429 or status >= 500:
                body_preview = (resp.text or "")[:400]
                logger.warning(
                    "[ai_client] retryable HTTP %s on attempt=%s body=%s",
                    status, attempt, body_preview,
                )
                if attempt >= max_attempts:
                    resp.raise_for_status()
                delay = _backoff_seconds(attempt)
                logger.info("[ai_client] sleeping %.2fs before retry", delay)
                await asyncio.sleep(delay)
                continue

            # --- Non-retryable 4xx ---
            if 400 <= status < 500:
                body_preview = (resp.text or "")[:400]
                logger.error(
                    "[ai_client] non-retryable HTTP %s on attempt=%s body=%s",
                    status, attempt, body_preview,
                )
                raise RuntimeError(
                    f"AI API returned HTTP {status}: {body_preview}"
                )

            # --- Success ---
            resp.raise_for_status()
            data = resp.json()

            # OpenAI format: data.choices[0].message.content
            # Some models (DeepSeek) put output in "reasoning" when content is empty
            choices = data.get("choices", [])
            if choices and "message" in choices[0]:
                msg = choices[0]["message"]
                text = msg.get("content", "") or ""
                # Fallback: some models use "reasoning" field (DeepSeek-style)
                if not text.strip():
                    text = msg.get("reasoning", "") or ""
                if text.strip():
                    logger.info(
                        "[ai_client] success on attempt=%s, response length=%d",
                        attempt, len(text),
                    )
                    return text

            # Fallback: maybe the response is in a different format
            # Try Anthropic-style content array
            content_array = data.get("content", [])
            if content_array and isinstance(content_array, list):
                for block in content_array:
                    if isinstance(block, dict) and "text" in block:
                        return block["text"]

            raise RuntimeError(
                f"Unexpected API response structure: {json.dumps(data)[:500]}"
            )

        except (httpx.TimeoutException, httpx.NetworkError) as exc:
            last_error = exc
            logger.warning(
                "[ai_client] transient error on attempt=%s: %s", attempt, exc
            )
            if attempt >= max_attempts:
                raise RuntimeError(
                    f"AI API call failed after {max_attempts} attempts: {exc}"
                ) from exc
            delay = _backoff_seconds(attempt)
            logger.info("[ai_client] sleeping %.2fs before retry", delay)
            await asyncio.sleep(delay)

        except httpx.HTTPStatusError as exc:
            status = exc.response.status_code if exc.response is not None else None
            if status == 429 or (status is not None and status >= 500):
                last_error = exc
                if attempt >= max_attempts:
                    raise RuntimeError(
                        f"AI API call failed after {max_attempts} attempts (HTTP {status})"
                    ) from exc
                delay = _backoff_seconds(attempt)
                await asyncio.sleep(delay)
                continue
            raise RuntimeError(f"AI API error HTTP {status}: {exc}") from exc

    raise RuntimeError(
        f"AI API call failed after {max_attempts} attempts: {last_error}"
    )
