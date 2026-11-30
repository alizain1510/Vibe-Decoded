"""LLM adapter: Amazon Bedrock Converse API through boto3 (default), or Google Gemini (LLM_PROVIDER=gemini).

This is the only module that talks to the model. Swapping the model or the service is a
change here (or in config): callers only see `complete(system, user) -> LLMResult`.

It never raises. When credentials are missing, the service throttles, or anything else fails,
it returns an `LLMResult` with `ok=False` and a short machine-readable `reason`, so every view
can fall back to analysis only.

Credentials: AWS_BEARER_TOKEN_BEDROCK (Bedrock API key, read by botocore) or the standard
AWS credential chain. Check connectivity with: python -m app.llm_provider
"""

from __future__ import annotations

import os
import random
import threading
import time
from dataclasses import dataclass, field
from typing import Any, Callable, Protocol

from app import config

RETRYABLE_CODES = {
    "ThrottlingException",
    "TooManyRequestsException",
    "ServiceUnavailableException",
    "ModelNotReadyException",
    "InternalServerException",
    "ModelTimeoutException",
}


@dataclass
class LLMResult:
    ok: bool
    text: str | None = None
    reason: str | None = None  # "no_credentials", "throttled", "access_denied", "model_error", "network", "empty"
    detail: str | None = None  # short technical detail for logs; never shown to end users as-is
    model_id: str | None = None
    usage: dict[str, Any] = field(default_factory=dict)
    attempts: int = 0

    @classmethod
    def unavailable(cls, reason: str, detail: str | None = None, model_id: str | None = None, attempts: int = 0) -> "LLMResult":
        return cls(ok=False, reason=reason, detail=detail, model_id=model_id, attempts=attempts)


class LLMProvider(Protocol):
    model_id: str

    def complete(self, system: str, user: str, max_tokens: int | None = None) -> LLMResult: ...


def _has_credentials() -> bool:
    if os.environ.get("AWS_BEARER_TOKEN_BEDROCK", "").strip():
        return True
    try:
        import boto3

        return boto3.Session().get_credentials() is not None
    except Exception:
        return False


class BedrockProvider:
    def __init__(
        self,
        model_id: str,
        region: str,
        max_tokens: int,
        temperature: float,
        client: Any = None,
        max_attempts: int = 3,
        base_delay: float = 0.8,
        sleep: Callable[[float], None] = time.sleep,
        has_credentials: Callable[[], bool] = _has_credentials,
    ):
        self.model_id = model_id
        self.region = region
        self.max_tokens = max_tokens
        self.temperature = temperature
        self._client = client
        self.max_attempts = max(1, max_attempts)
        self.base_delay = base_delay
        self._sleep = sleep
        self._has_credentials = has_credentials
        self._credentials_checked_at = 0.0
        self._credentials_ok = False

    def _credentials(self) -> bool:
        # Cached for a minute: the AWS chain can be slow when it falls through to instance metadata.
        now = time.monotonic()
        if self._client is not None:
            return True
        if now - self._credentials_checked_at > 60:
            self._credentials_ok = self._has_credentials()
            self._credentials_checked_at = now
        return self._credentials_ok

    def _get_client(self) -> Any:
        if self._client is None:
            import boto3
            from botocore.config import Config

            self._client = boto3.client(
                "bedrock-runtime",
                region_name=self.region,
                config=Config(connect_timeout=5, read_timeout=45, retries={"max_attempts": 1}),
            )
        return self._client

    def complete(self, system: str, user: str, max_tokens: int | None = None) -> LLMResult:
        if not self._credentials():
            return LLMResult.unavailable("no_credentials", "No Bedrock API key or AWS credentials found.", self.model_id)
        try:
            client = self._get_client()
        except Exception as exc:  # e.g. invalid region
            return LLMResult.unavailable("model_error", type(exc).__name__, self.model_id)

        request = {
            "modelId": self.model_id,
            "system": [{"text": system}],
            "messages": [{"role": "user", "content": [{"text": user}]}],
            "inferenceConfig": {
                "maxTokens": min(max_tokens or self.max_tokens, self.max_tokens),
                "temperature": self.temperature,
            },
        }
        last_reason, last_detail = "model_error", None
        for attempt in range(1, self.max_attempts + 1):
            try:
                response = client.converse(**request)
            except Exception as exc:
                reason, retry = _classify(exc)
                last_reason, last_detail = reason, f"{type(exc).__name__}: {_error_code(exc) or ''}".strip(": ")
                if retry and attempt < self.max_attempts:
                    self._sleep(self.base_delay * (2 ** (attempt - 1)) + random.uniform(0, 0.25))
                    continue
                return LLMResult.unavailable(last_reason, last_detail, self.model_id, attempt)
            text = _response_text(response)
            if not text:
                return LLMResult.unavailable("empty", "The model returned no text.", self.model_id, attempt)
            return LLMResult(
                ok=True, text=text, model_id=self.model_id, usage=response.get("usage", {}) or {}, attempts=attempt
            )
        return LLMResult.unavailable(last_reason, last_detail, self.model_id, self.max_attempts)


def _error_code(exc: Exception) -> str | None:
    response = getattr(exc, "response", None)
    if isinstance(response, dict):
        return response.get("Error", {}).get("Code")
    return None


def _classify(exc: Exception) -> tuple[str, bool]:
    """(reason, retryable) for an exception raised by the client."""
    code = _error_code(exc)
    if code in RETRYABLE_CODES:
        return ("throttled" if "Throttl" in code or "TooMany" in code else "model_error"), True
    if code in ("AccessDeniedException", "UnrecognizedClientException", "ExpiredTokenException"):
        return "access_denied", False
    if code in ("ValidationException", "ResourceNotFoundException"):
        return "model_error", False
    name = type(exc).__name__
    if name in ("NoCredentialsError", "PartialCredentialsError"):
        return "no_credentials", False
    if name in ("EndpointConnectionError", "ConnectTimeoutError", "ReadTimeoutError", "ConnectionClosedError"):
        return "network", True
    return "model_error", False


def _response_text(response: dict[str, Any]) -> str | None:
    try:
        blocks = response["output"]["message"]["content"]
    except (KeyError, TypeError):
        return None
    text = "".join(b.get("text", "") for b in blocks if isinstance(b, dict))
    return text.strip() or None


# ---- Google Gemini (alternative provider) ----------------------------------------------

GEMINI_URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
GEMINI_RETRYABLE_STATUS = {429, 500, 502, 503, 504}


class GeminiProvider:
    """Gemini through its REST API (no extra package). Same contract as BedrockProvider:
    `complete()` never raises and returns a typed unavailable result on any failure.

    Several API keys can be given (GEMINI_API_KEYS). Requests use one key until it hits its rate
    limit (HTTP 429) or is rejected (401/403); then the next key takes over at once. A rate-limited
    key rests for `cooldown` seconds before it is tried again; a rejected key is skipped until restart.

    Only the prompt is sent (analysis facts and, for explanations, code with secrets masked).
    Keys travel in a header, never in the URL, and are never logged.
    """

    def __init__(
        self,
        model_id: str,
        api_key: str | list[str] | tuple[str, ...],
        max_tokens: int,
        temperature: float,
        max_attempts: int = 3,
        base_delay: float = 0.8,
        sleep: Callable[[float], None] = time.sleep,
        opener: Callable[..., Any] | None = None,
        timeout: float = 45.0,
        cooldown: float = 60.0,
        clock: Callable[[], float] = time.monotonic,
    ):
        self.model_id = model_id
        keys = [api_key] if isinstance(api_key, str) else list(api_key)
        self.api_keys = list(dict.fromkeys(k.strip() for k in keys if k and k.strip()))
        self.max_tokens = max_tokens
        self.temperature = temperature
        self.max_attempts = max(1, max_attempts)
        self.base_delay = base_delay
        self._sleep = sleep
        self._opener = opener
        self.timeout = timeout
        self.cooldown = cooldown
        self._clock = clock
        self._active = 0  # index of the key in use
        self._resting_until: dict[int, float] = {}  # rate-limited keys
        self._rejected: set[int] = set()  # keys the API refused (bad or revoked)
        self._lock = threading.Lock()

    @property
    def api_key(self) -> str:
        return self.api_keys[self._active] if self.api_keys else ""

    def _request_body(self, system: str, user: str, max_tokens: int | None) -> dict[str, Any]:
        generation: dict[str, Any] = {
            "temperature": self.temperature,
            "maxOutputTokens": min(max_tokens or self.max_tokens, self.max_tokens),
        }
        # Every app prompt asks for one JSON object; JSON mode makes Gemini return exactly that.
        if "JSON" in system:
            generation["responseMimeType"] = "application/json"
        # Models "think" before answering and that counts against the output cap; these are short,
        # grounded tasks, so thinking is kept to a minimum. Gemini 2.x Flash takes a token budget (0 turns
        # it off); Gemini 3 and later reject that and take a level instead.
        thinking = _thinking_config(self.model_id)
        if thinking:
            generation["thinkingConfig"] = thinking
        return {
            "systemInstruction": {"parts": [{"text": system}]},
            "contents": [{"role": "user", "parts": [{"text": user}]}],
            "generationConfig": generation,
        }

    def _usable_keys(self) -> list[int]:
        """Key indexes to try, starting with the one in use; resting and rejected keys are left out."""
        now = self._clock()
        with self._lock:
            order = [(self._active + i) % len(self.api_keys) for i in range(len(self.api_keys))]
            return [i for i in order if i not in self._rejected and self._resting_until.get(i, 0) <= now]

    def _rest(self, index: int) -> None:
        with self._lock:
            self._resting_until[index] = self._clock() + self.cooldown

    def _reject(self, index: int) -> None:
        with self._lock:
            self._rejected.add(index)

    def _use(self, index: int) -> None:
        with self._lock:
            self._active = index
            self._resting_until.pop(index, None)

    def complete(self, system: str, user: str, max_tokens: int | None = None) -> LLMResult:
        if not self.api_keys:
            return LLMResult.unavailable("no_credentials", "No GEMINI_API_KEY is set.", self.model_id)
        import json

        body = json.dumps(self._request_body(system, user, max_tokens)).encode("utf-8")
        keys = self._usable_keys()
        if not keys:
            reason = "access_denied" if len(self._rejected) == len(self.api_keys) else "throttled"
            return LLMResult.unavailable(reason, "Every Gemini key is rate-limited or was refused.", self.model_id)
        last = LLMResult.unavailable("model_error", None, self.model_id)
        for index in keys:
            result, status = self._call_with_key(index, body)
            if result.ok:
                self._use(index)
                return result
            last = result
            if status == 429:
                self._rest(index)  # over its limit: let the next key take over now
                continue
            if status in (401, 403):
                self._reject(index)  # bad or revoked key: skip it from now on
                continue
            return result  # anything else (bad request, network, empty answer) is not about the key
        if len(keys) > 1:
            last.detail = f"All {len(keys)} Gemini keys failed; last: {last.detail}"
        return last

    def _call_with_key(self, index: int, body: bytes) -> tuple[LLMResult, int | None]:
        """One key, with retries for temporary server and network errors. Returns (result, HTTP status)."""
        import json
        import urllib.error
        import urllib.request
        from urllib.parse import quote

        url = GEMINI_URL.format(model=quote(self.model_id, safe=""))
        open_url = self._opener or urllib.request.urlopen
        key = self.api_keys[index]
        last_reason, last_detail, last_status = "model_error", None, None
        for attempt in range(1, self.max_attempts + 1):
            request = urllib.request.Request(
                url, data=body, method="POST",
                headers={"Content-Type": "application/json", "x-goog-api-key": key, "User-Agent": "vibe-decoded"},
            )
            try:
                with open_url(request, timeout=self.timeout) as response:
                    data = json.loads(response.read().decode("utf-8"))
            except urllib.error.HTTPError as exc:
                last_status = exc.code
                last_detail = f"HTTP {exc.code}: {_gemini_error(exc)}"
                if exc.code == 429:
                    if len(self.api_keys) > 1:  # another key can answer right away
                        return LLMResult.unavailable("throttled", last_detail, self.model_id, attempt), 429
                    last_reason = "throttled"
                elif exc.code in GEMINI_RETRYABLE_STATUS:
                    last_reason = "model_error"
                else:
                    reason = "access_denied" if exc.code in (401, 403) else "model_error"
                    return LLMResult.unavailable(reason, last_detail, self.model_id, attempt), exc.code
                if attempt < self.max_attempts:
                    self._sleep(self.base_delay * (2 ** (attempt - 1)) + random.uniform(0, 0.25))
                    continue
                return LLMResult.unavailable(last_reason, last_detail, self.model_id, attempt), last_status
            except (urllib.error.URLError, TimeoutError, OSError) as exc:
                last_reason, last_detail, last_status = "network", type(exc).__name__, None
                if attempt < self.max_attempts:
                    self._sleep(self.base_delay * (2 ** (attempt - 1)) + random.uniform(0, 0.25))
                    continue
                return LLMResult.unavailable(last_reason, last_detail, self.model_id, attempt), None
            except ValueError:
                return LLMResult.unavailable("model_error", "The response was not JSON.", self.model_id, attempt), None
            text = _gemini_text(data)
            if not text:
                reason = (data.get("promptFeedback") or {}).get("blockReason") or _finish_reason(data) or "no text"
                return LLMResult.unavailable("empty", f"The model returned no text ({reason}).", self.model_id, attempt), None
            usage = data.get("usageMetadata") or {}
            return LLMResult(
                ok=True, text=text, model_id=self.model_id, attempts=attempt,
                usage={"inputTokens": usage.get("promptTokenCount"), "outputTokens": usage.get("candidatesTokenCount")},
            ), 200
        return LLMResult.unavailable(last_reason, last_detail, self.model_id, self.max_attempts), last_status


def _thinking_config(model_id: str) -> dict[str, Any] | None:
    import re

    m = re.match(r"gemini-(\d+)", model_id)
    major = int(m.group(1)) if m else None
    if major is not None and major >= 3:
        return {"thinkingLevel": "low"}
    if major == 2 and "flash" in model_id:
        return {"thinkingBudget": 0}
    return None


def _gemini_text(data: dict[str, Any]) -> str | None:
    try:
        parts = data["candidates"][0]["content"]["parts"]
    except (KeyError, IndexError, TypeError):
        return None
    text = "".join(p.get("text", "") for p in parts if isinstance(p, dict) and not p.get("thought"))
    return text.strip() or None


def _finish_reason(data: dict[str, Any]) -> str | None:
    try:
        return data["candidates"][0].get("finishReason")
    except (KeyError, IndexError, TypeError, AttributeError):
        return None


def _gemini_error(exc: Any) -> str:
    """Google's short error message (status and text), without echoing the request."""
    try:
        import json

        err = json.loads(exc.read().decode("utf-8")).get("error", {})
        return f"{err.get('status', '')} {err.get('message', '')}".strip()[:200]
    except Exception:
        return getattr(exc, "reason", "") or "error"


# ---- factory ------------------------------------------------------------------------

_override: LLMProvider | None = None
_default: LLMProvider | None = None


def get_llm() -> LLMProvider:
    global _default
    if _override is not None:
        return _override
    if _default is None:
        _default = make_provider()
    return _default


def make_provider() -> LLMProvider:
    """The provider named by LLM_PROVIDER: "bedrock" (default) or "gemini"."""
    s = config.settings
    if s.llm_provider == "gemini":
        return GeminiProvider(s.gemini_model, list(s.gemini_api_keys), s.llm_max_tokens, s.llm_temperature)
    return BedrockProvider(s.bedrock_model_id, s.aws_region, s.llm_max_tokens, s.llm_temperature)


def set_llm(provider: LLMProvider | None) -> None:
    """Override the provider (tests, or swapping to another service)."""
    global _override
    _override = provider


if __name__ == "__main__":
    llm = get_llm()
    name = "Gemini" if isinstance(llm, GeminiProvider) else "Bedrock"
    result = llm.complete("Reply with the single word: ready", "Are you there?", max_tokens=200)
    if result.ok:
        print(f"{name} is reachable with {result.model_id}: {result.text!r}")
    else:
        print(f"{name} is unavailable ({result.reason}): {result.detail}")
