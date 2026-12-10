from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import os
import time
from collections import OrderedDict
from typing import Any

import httpx

from analyzer.metrics import SECURITY_METRICS, _add_metric

_logger = logging.getLogger(__name__)

GROQ_DEFAULT_MODEL = "llama-3.3-70b-versatile"


def groq_model_name() -> str:
    """Return the configured Groq model or its documented quickstart model."""
    model = (os.environ.get("GROQ_MODEL") or "").strip()
    return GROQ_DEFAULT_MODEL if model.lower() in {"", "default"} else model


def _get_valid_groq_api_key() -> str | None:
    api_key = (os.environ.get("GROQ_API_KEY") or "").strip()
    if api_key.startswith('"') and api_key.endswith('"'):
        api_key = api_key[1:-1].strip()
    if not api_key or api_key in {"YOUR_API_KEY_HERE", "your_key_here"}:
        return None
    return api_key

def _extract_groq_text(response_json: dict[str, Any]) -> str | None:
    choices = response_json.get("choices")
    if not isinstance(choices, list):
        return None
    for choice in choices:
        if not isinstance(choice, dict):
            continue
        message = choice.get("message")
        if not isinstance(message, dict):
            continue
        content = message.get("content")
        if isinstance(content, str) and content.strip():
            return content.strip()
    return None

def _map_groq_http_error(status_code: int, body_text: str, error_message: str) -> str:
    haystack = f"{error_message}\n{body_text}".lower()
    if status_code in {400, 401, 403} and any(
        text in haystack
        for text in (
            "invalid api key",
            "invalid authentication",
            "incorrect api key",
            "unauthorized",
        )
    ):
        return "AI_MENTOR_INVALID_KEY"
    if status_code == 429 or "quota" in haystack or "rate limit" in haystack:
        return "AI_MENTOR_QUOTA_EXCEEDED"
    return "AI_MENTOR_API_ERROR"

def _ai_mentor_status_from_feedback(feedback: str) -> str:
    if feedback == "AI_MENTOR_DISABLED":
        return "disabled"
    if feedback == "AI_MENTOR_API_DISABLED":
        return "disabled"
    if feedback == "AI_MENTOR_QUOTA_EXCEEDED":
        return "quota_exceeded"
    if feedback == "AI_MENTOR_BAD_RESPONSE":
        return "bad_response"
    if feedback == "AI_MENTOR_INVALID_KEY":
        return "invalid_key"
    if feedback == "AI_MENTOR_API_ERROR":
        return "api_error"
    if feedback.startswith("AI_MENTOR_"):
        return "unknown"
    return "ok"

MAX_GLOBAL_AI_CALLS_PER_DAY = int(os.environ.get("MAX_GLOBAL_AI_CALLS_PER_DAY", "5000"))

_AI_QUOTA_REDIS_PREFIX = "ai_quota:"

def _ai_quota_redis_key() -> str:
    return f"{_AI_QUOTA_REDIS_PREFIX}{time.strftime('%Y-%m-%d')}"

def _check_ai_quota() -> bool:
    client = None
    try:
        from app_pkg.extensions import get_redis_client
        client = get_redis_client()
    except (ImportError, Exception):
        client = None
        _logger.exception("AI quota: Redis unavailable")
    if client is not None:
        key = _ai_quota_redis_key()
        try:
            value = client.get(key)
            return value is not None and int(value) >= MAX_GLOBAL_AI_CALLS_PER_DAY
        except Exception:
            _logger.exception("AI quota: Redis get failed")

    return SECURITY_METRICS.get("ai_mentor_calls_made", 0) >= MAX_GLOBAL_AI_CALLS_PER_DAY

def _increment_ai_quota() -> None:
    client = None
    try:
        from app_pkg.extensions import get_redis_client
        client = get_redis_client()
    except (ImportError, Exception):
        client = None
        _logger.exception("AI quota: Redis unavailable")
    if client is not None:
        key = _ai_quota_redis_key()
        try:
            pipe = client.pipeline()
            pipe.incr(key)
            pipe.expire(key, 86400)
            pipe.execute()
        except Exception:
            _logger.exception("AI quota: Redis pipeline failed")
    else:
        _add_metric("ai_mentor_calls_made")

_AI_MENTOR_CACHE: OrderedDict = OrderedDict()
_AI_MENTOR_CACHE_SIZE = 500


def _cache_mentorship(cache_key: str, text: str) -> None:
    """Store a hint and evict the oldest entry past the size cap."""
    _AI_MENTOR_CACHE[cache_key] = text
    if len(_AI_MENTOR_CACHE) > _AI_MENTOR_CACHE_SIZE:
        _AI_MENTOR_CACHE.popitem(last=False)


MAX_AI_CODE_CHARS = 10000

_MENTOR_PROMPTS = (
    "You are a strict coding instructor helping a student."
    " A student submitted code that has errors.\n"
    "RULES YOU MUST FOLLOW:\n"
    "- For EVERY issue you mention, you MUST reference the exact line number.\n"
    "- Infer the student's level from their code and pitch the explanation to match.\n"
    "- Explain what is wrong in simple terms.\n"
    "- Give a HINT toward the exact line or concept that needs fixing.\n"
    "- Do NOT give the corrected code.\n"
    "- Be VERY BRIEF — max 3 sentences per error.\n"
    "- Focus ONLY on errors that prevent the code from running."
    " Do NOT comment on style issues"
    " (line length, indentation, trailing whitespace, TODO comments).\n\n"
    "Detected issues:\n{error_context}\n\n"
    "Student code ({language}) with line numbers:\n"
    "```\n{numbered_lines}\n```"
)

def _build_mentor_prompt(code: str, language: str, error_context: str) -> str:
    safe = code[:MAX_AI_CODE_CHARS]
    if len(code) > MAX_AI_CODE_CHARS:
        safe += "\n... [TRUNCATED DUE TO LENGTH BUDGET]"
    numbered = "\n".join(f"{i}: {line}" for i, line in enumerate(safe.splitlines(), start=1))
    return _MENTOR_PROMPTS.format(
        error_context=error_context,
        numbered_lines=numbered,
        language=language,
    )

_STYLE_ISSUE_CODES: set[str] = {
    "LONG_LINE",
    "TODO_COMMENT",
    "TRAILING_WHITESPACE",
    "TABS_INDENT",
}

def _build_error_context(execution: dict, issues: list[dict]) -> tuple[str, list[dict]]:
    ctx = ""
    all_errors: list[dict] = []
    for iss in issues:
        if iss.get("severity") == "error" and iss.get("code") not in _STYLE_ISSUE_CODES:
            all_errors.append({
                "line": iss.get("line"),
                "type": iss.get("code", "ERROR"),
                "message": iss.get("message"),
                "severity": "error",
            })
            ctx += f"Line {iss.get('line')}: {iss.get('message')}\n"
    if execution.get("error"):
        ee = execution["error"]
        ln = ee.get("line", "?")
        all_errors.append({
            "line": ln,
            "type": ee.get("type", "RuntimeError"),
            "message": ee.get("message", ""),
            "explanation": ee.get("explanation", ""),
            "severity": "error",
        })
        ctx += f"Line {ln}: {ee.get('type')} - {ee.get('message')}\n"
    if not all_errors:
        for warn in issues:
            if warn.get("severity") == "warning" and warn.get("code") not in _STYLE_ISSUE_CODES:
                ctx += f"Line {warn.get('line')}: {warn.get('message')}\n"
    return ctx, all_errors

def _ai_cache_key(code: str, language: str, error_context: str) -> str:
    """Cache key for an explanation.

    Keyed on the code, language and error context. There is no difficulty
    level to partition on: the model infers the student's level itself, so
    the same (code, language, errors) always yields the same explanation.
    """
    key_str = f"{code[:MAX_AI_CODE_CHARS]}:{language}:{error_context}"
    return hashlib.sha256(key_str.encode("utf-8")).hexdigest()


async def _get_groq_mentorship(prompt: str, cache_key: str, api_key: str) -> str:
    """Ask Groq for a hint; returns text or a stable error code."""
    endpoint = "https://api.groq.com/openai/v1/chat/completions"
    payload = {
        "model": groq_model_name(),
        "messages": [{"role": "user", "content": prompt}],
        "temperature": 0.2,
    }
    _max_retries = 3
    deadline = asyncio.get_running_loop().time() + 30
    status_code = 0
    raw_body = ""
    async with httpx.AsyncClient(timeout=httpx.Timeout(30.0, connect=10.0)) as client:
        for _attempt in range(_max_retries):
            if asyncio.get_running_loop().time() > deadline:
                break
            try:
                response = await client.post(
                    endpoint,
                    json=payload,
                    headers={
                        "Authorization": f"Bearer {api_key}",
                        "Content-Type": "application/json",
                    },
                )
                status_code = response.status_code
                raw_body = response.text
                if status_code == 429 and _attempt < _max_retries - 1:
                    backoff = 2**_attempt
                    if asyncio.get_running_loop().time() + backoff > deadline:
                        _logger.warning(
                            "Groq rate limited (429); no retry budget left. "
                            "aborting retries.",
                        )
                        break
                    _logger.warning(
                        "Groq rate limited (429). Retrying in %ds...", backoff,
                    )
                    await asyncio.sleep(backoff)
                    continue
                break
            except httpx.RequestError:
                backoff = 2**_attempt
                if (
                    _attempt >= _max_retries - 1
                    or asyncio.get_running_loop().time() + backoff > deadline
                ):
                    _logger.exception("Groq network error")
                    return "AI_MENTOR_API_ERROR"
                _logger.warning("Groq network error. Retrying in %ds...", backoff)
                await asyncio.sleep(backoff)
    if status_code < 200 or status_code >= 300:
        _logger.error("Groq unexpected status: %s", status_code)
        return _map_groq_http_error(status_code, raw_body, "")
    try:
        parsed = json.loads(raw_body)
    except json.JSONDecodeError:
        preview = raw_body[:180].replace("\n", " ")
        _logger.exception("Groq JSON decode failed. body_preview=%s", preview)
        return "AI_MENTOR_BAD_RESPONSE"
    feedback_text = _extract_groq_text(parsed)
    try:
        usage = parsed.get("usage", {})
        if usage:
            total_tokens = int(usage.get("total_tokens", 0))
            _add_metric("ai_mentor_tokens_used", total_tokens)
            _logger.info(
                "groq_api_usage",
                extra={
                    "prompt_tokens": usage.get("prompt_tokens", 0),
                    "completion_tokens": usage.get("completion_tokens", 0),
                    "total_tokens": total_tokens,
                },
            )
    except (KeyError, TypeError, AttributeError) as e:
        _logger.warning("Failed to parse usageMetadata", exc_info=e)
    if feedback_text:
        _cache_mentorship(cache_key, feedback_text)
        return feedback_text
    return "AI_MENTOR_BAD_RESPONSE"


async def _get_ai_mentorship(
    code: str,
    language: str,
    execution: dict,
    issues: list[dict],
) -> str:
    # Groq is the sole AI provider.
    if _check_ai_quota():
        return "AI_MENTOR_QUOTA_EXCEEDED"
    groq_key = _get_valid_groq_api_key()
    if not groq_key:
        return "AI_MENTOR_DISABLED"
    try:
        error_context, all_errors = _build_error_context(execution, issues)
        if all_errors or error_context:
            cache_key = _ai_cache_key(code, language, error_context)
            if cache_key in _AI_MENTOR_CACHE:
                res = _AI_MENTOR_CACHE.pop(cache_key)
                _AI_MENTOR_CACHE[cache_key] = res
                return res
            prompt = _build_mentor_prompt(code, language, error_context)
            _increment_ai_quota()
            return await _get_groq_mentorship(prompt, cache_key, groq_key)
    except Exception as exc:
        _logger.exception("Unexpected AI mentor error type=%s", type(exc).__name__)
        return "AI_MENTOR_API_ERROR"
    return "LOOKS_GOOD"
