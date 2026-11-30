"""Gemini provider: request shape, typed unavailable results, retries, and provider selection. No network."""

import io
import json
import urllib.error

from app import config, llm_provider
from app.llm_provider import BedrockProvider, GeminiProvider, make_provider


class FakeResponse(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def ok(text, **extra):
    body = {"candidates": [{"content": {"parts": [{"text": text}]}, "finishReason": "STOP"}],
            "usageMetadata": {"promptTokenCount": 12, "candidatesTokenCount": 4}, **extra}
    return FakeResponse(json.dumps(body).encode())


def http_error(status, message="nope"):
    payload = json.dumps({"error": {"status": "ERR", "message": message}}).encode()
    return urllib.error.HTTPError("https://x", status, message, {}, io.BytesIO(payload))


class Opener:
    def __init__(self, outcomes):
        self.outcomes = list(outcomes)
        self.requests = []

    def __call__(self, request, timeout):
        self.requests.append((request, timeout))
        outcome = self.outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome


def provider(opener, **kw):
    args = dict(model_id="gemini-2.5-flash", api_key="test-key", max_tokens=1200, temperature=0.2, sleep=lambda s: None, opener=opener)
    args.update(kw)
    return GeminiProvider(**args)


def test_request_shape_and_success():
    opener = Opener([ok('{"summary": "ok"}')])
    result = provider(opener).complete("Reply with ONE JSON object.", "facts", max_tokens=300)
    assert result.ok and result.text == '{"summary": "ok"}' and result.model_id == "gemini-2.5-flash"
    assert result.usage == {"inputTokens": 12, "outputTokens": 4}
    request, timeout = opener.requests[0]
    assert request.full_url == "https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent"
    assert request.get_header("X-goog-api-key") == "test-key" and "test-key" not in request.full_url  # key in a header only
    body = json.loads(request.data)
    assert body["systemInstruction"]["parts"][0]["text"] == "Reply with ONE JSON object."
    assert body["contents"] == [{"role": "user", "parts": [{"text": "facts"}]}]
    assert body["generationConfig"] == {
        "temperature": 0.2, "maxOutputTokens": 300, "responseMimeType": "application/json", "thinkingConfig": {"thinkingBudget": 0},
    }
    assert timeout == 45.0


def test_plain_text_prompts_are_not_forced_to_json():
    opener = Opener([ok("ready")])
    provider(opener, model_id="gemini-2.5-pro").complete("Reply with the single word: ready", "hi")
    generation = json.loads(opener.requests[0][0].data)["generationConfig"]
    assert "responseMimeType" not in generation and "thinkingConfig" not in generation


def test_no_key_is_unavailable_without_a_request():
    opener = Opener([])
    result = provider(opener, api_key="").complete("s", "u")
    assert not result.ok and result.reason == "no_credentials" and opener.requests == []


def test_rate_limit_retries_then_succeeds():
    opener = Opener([http_error(429, "quota"), http_error(503), ok("fine")])
    result = provider(opener).complete("s", "u")
    assert result.ok and result.attempts == 3


def test_rate_limit_that_persists_is_throttled():
    opener = Opener([http_error(429, "quota")] * 3)
    result = provider(opener).complete("s", "u")
    assert not result.ok and result.reason == "throttled" and "429" in result.detail and result.attempts == 3


def test_bad_key_is_access_denied_and_not_retried():
    opener = Opener([http_error(403, "API key not valid")])
    result = provider(opener).complete("s", "u")
    assert not result.ok and result.reason == "access_denied" and len(opener.requests) == 1


def test_network_failure_and_blocked_answer():
    assert provider(Opener([urllib.error.URLError("down")] * 3)).complete("s", "u").reason == "network"
    blocked = FakeResponse(json.dumps({"promptFeedback": {"blockReason": "SAFETY"}}).encode())
    result = provider(Opener([blocked])).complete("s", "u")
    assert result.reason == "empty" and "SAFETY" in result.detail


def test_provider_is_chosen_by_config(monkeypatch):
    monkeypatch.setattr(config, "settings", config.settings.__class__(**{**config.settings.__dict__, "llm_provider": "gemini", "gemini_api_key": "k"}))
    assert isinstance(make_provider(), GeminiProvider)
    monkeypatch.setattr(config, "settings", config.settings.__class__(**{**config.settings.__dict__, "llm_provider": "bedrock"}))
    assert isinstance(make_provider(), BedrockProvider)
    assert llm_provider.get_llm is not None


# ---- several keys: a backup takes over when one hits its limit ------------------------------------


def key_of(request):
    return request.get_header("X-goog-api-key")


def test_rate_limited_key_hands_over_to_the_backup_at_once():
    opener = Opener([http_error(429, "quota"), ok("from backup")])
    p = provider(opener, api_key=["key-one", "key-two"])
    result = p.complete("s", "u")
    assert result.ok and result.text == "from backup"
    assert [key_of(r) for r, _ in opener.requests] == ["key-one", "key-two"]  # no waiting, no retry on the limited key
    # The backup stays in use while the first key rests.
    opener.outcomes.append(ok("again"))
    assert p.complete("s", "u").ok and key_of(opener.requests[-1][0]) == "key-two"


def test_rested_key_is_used_again_after_the_cooldown():
    now = [0.0]
    opener = Opener([ok("a"), http_error(429), ok("b")])
    p = provider(opener, api_key=["key-one", "key-two"], clock=lambda: now[0], cooldown=60)
    p.complete("s", "u")
    p._active = 0
    opener.outcomes = [http_error(429), ok("b")]
    p.complete("s", "u")  # key-one rests, key-two answers
    now[0] = 61
    p._active = 0
    opener.outcomes = [ok("back")]
    assert p.complete("s", "u").ok and key_of(opener.requests[-1][0]) == "key-one"


def test_rejected_key_is_skipped_from_then_on():
    opener = Opener([http_error(403, "API key not valid"), ok("two")])
    p = provider(opener, api_key=["bad-key", "good-key"])
    assert p.complete("s", "u").ok
    opener.outcomes.append(ok("still two"))
    p._active = 0
    p.complete("s", "u")
    assert key_of(opener.requests[-1][0]) == "good-key" and len(opener.requests) == 3


def test_every_key_limited_is_throttled_and_stops_calling():
    opener = Opener([http_error(429), http_error(429)])
    p = provider(opener, api_key=["key-one", "key-two"])
    first = p.complete("s", "u")
    assert not first.ok and first.reason == "throttled" and "All 2 Gemini keys failed" in first.detail
    second = p.complete("s", "u")  # both resting: no request is sent
    assert second.reason == "throttled" and len(opener.requests) == 2


def test_errors_that_are_not_about_the_key_do_not_switch_keys():
    opener = Opener([http_error(400, "bad request")])
    p = provider(opener, api_key=["key-one", "key-two"])
    assert p.complete("s", "u").reason == "model_error" and len(opener.requests) == 1


def test_keys_from_config_are_deduplicated_and_ordered(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "main")
    monkeypatch.setenv("GEMINI_API_KEYS", " backup1 , main,backup2,, ")
    assert config.load_settings().gemini_api_keys == ("main", "backup1", "backup2")


def test_thinking_setting_matches_the_model_generation():
    for model, expected in [("gemini-2.5-flash", {"thinkingBudget": 0}), ("gemini-3.5-flash-lite", {"thinkingLevel": "low"}),
                            ("gemini-3.8-flash", {"thinkingLevel": "low"}), ("gemini-2.5-pro", None)]:
        opener = Opener([ok("{}")])
        provider(opener, model_id=model).complete("Reply with ONE JSON object.", "u")
        assert json.loads(opener.requests[0][0].data)["generationConfig"].get("thinkingConfig") == expected, model
