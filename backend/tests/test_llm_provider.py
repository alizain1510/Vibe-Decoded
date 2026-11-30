"""Bedrock provider: typed unavailable results, retries with backoff, and the Converse request shape."""

from app.llm_provider import BedrockProvider


class ClientError(Exception):
    """Mimics botocore.exceptions.ClientError (has a .response dict)."""

    def __init__(self, code):
        super().__init__(code)
        self.response = {"Error": {"Code": code, "Message": code}}


class FakeBedrock:
    def __init__(self, outcomes):
        self.outcomes = list(outcomes)
        self.requests = []

    def converse(self, **request):
        self.requests.append(request)
        outcome = self.outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome


def ok_response(text):
    return {"output": {"message": {"role": "assistant", "content": [{"text": text}]}}, "usage": {"inputTokens": 10, "outputTokens": 5}}


def provider(**kw):
    defaults = dict(model_id="amazon.nova-lite-v1:0", region="us-east-1", max_tokens=1200, temperature=0.2, sleep=lambda s: None)
    defaults.update(kw)
    return BedrockProvider(**defaults)


def test_no_credentials_returns_unavailable_without_raising(monkeypatch):
    monkeypatch.delenv("AWS_BEARER_TOKEN_BEDROCK", raising=False)
    p = provider(has_credentials=lambda: False)
    result = p.complete("system", "user")
    assert result.ok is False and result.reason == "no_credentials" and result.text is None


def test_real_credential_check_with_empty_environment(monkeypatch, tmp_path):
    """The default check, with every credential source pointed at nothing."""
    for var in ("AWS_BEARER_TOKEN_BEDROCK", "AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY", "AWS_SESSION_TOKEN", "AWS_PROFILE"):
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setenv("AWS_SHARED_CREDENTIALS_FILE", str(tmp_path / "none"))
    monkeypatch.setenv("AWS_CONFIG_FILE", str(tmp_path / "none"))
    monkeypatch.setenv("AWS_EC2_METADATA_DISABLED", "true")
    result = provider().complete("system", "user")
    assert result.ok is False and result.reason == "no_credentials"


def test_converse_request_shape_and_success():
    fake = FakeBedrock([ok_response('{"summary": "hi"}')])
    result = provider(client=fake).complete("SYS", "USER", max_tokens=5000)
    assert result.ok and result.text == '{"summary": "hi"}' and result.attempts == 1
    req = fake.requests[0]
    assert req["modelId"] == "amazon.nova-lite-v1:0"
    assert req["system"] == [{"text": "SYS"}]
    assert req["messages"] == [{"role": "user", "content": [{"text": "USER"}]}]
    assert req["inferenceConfig"] == {"maxTokens": 1200, "temperature": 0.2}  # capped at the configured max


def test_retries_throttling_with_backoff_then_succeeds():
    delays = []
    fake = FakeBedrock([ClientError("ThrottlingException"), ClientError("ServiceUnavailableException"), ok_response("ok")])
    result = provider(client=fake, sleep=delays.append).complete("s", "u")
    assert result.ok and result.attempts == 3
    assert len(delays) == 2 and delays[1] > delays[0]  # exponential backoff


def test_gives_up_after_max_attempts():
    fake = FakeBedrock([ClientError("ThrottlingException")] * 3)
    result = provider(client=fake).complete("s", "u")
    assert result.ok is False and result.reason == "throttled" and result.attempts == 3


def test_access_denied_is_not_retried():
    fake = FakeBedrock([ClientError("AccessDeniedException"), ok_response("never")])
    result = provider(client=fake).complete("s", "u")
    assert result.ok is False and result.reason == "access_denied" and len(fake.requests) == 1


def test_unexpected_errors_and_empty_output_never_raise():
    assert provider(client=FakeBedrock([RuntimeError("boom")])).complete("s", "u").reason == "model_error"
    assert provider(client=FakeBedrock([{"output": {}}])).complete("s", "u").reason == "empty"
    assert provider(client=FakeBedrock([ok_response("   ")])).complete("s", "u").reason == "empty"
