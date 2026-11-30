"""LLM adapter: Amazon Bedrock Converse API through boto3.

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


# ---- factory ------------------------------------------------------------------------

_override: LLMProvider | None = None
_default: LLMProvider | None = None


def get_llm() -> LLMProvider:
    global _default
    if _override is not None:
        return _override
    if _default is None:
        s = config.settings
        _default = BedrockProvider(s.bedrock_model_id, s.aws_region, s.llm_max_tokens, s.llm_temperature)
    return _default


def set_llm(provider: LLMProvider | None) -> None:
    """Override the provider (tests, or swapping to another service)."""
    global _override
    _override = provider


if __name__ == "__main__":
    result = get_llm().complete("Reply with the single word: ready", "Are you there?", max_tokens=10)
    if result.ok:
        print(f"Bedrock is reachable with {result.model_id}: {result.text!r}")
    else:
        print(f"Bedrock is unavailable ({result.reason}): {result.detail}")
