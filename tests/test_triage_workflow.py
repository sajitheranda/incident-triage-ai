"""End-to-end workflow tests with fake ML/FM dependencies (no AWS needed)."""
import pytest

from app.fm_client import BedrockFMClient, CircuitBreaker, FMUnavailable, MockFMClient
from app.ml_client import MLUnavailable
from app.triage import MANUAL_QUEUE, TriageService

INCIDENT = ("Replication lag on PostgreSQL orders replica is over 300 seconds. "
            "Contact Kasun Perera at kasun.perera12@example-corp.test or +94 77 123 4567.")


class FakeML:
    def __init__(self, fail=False):
        self.fail, self.seen = fail, []

    def classify(self, text):
        self.seen.append(text)
        if self.fail:
            raise MLUnavailable("endpoint down")
        return {"model_version": "1", "team": "DATABASE", "confidence": 0.92, "needs_human_review": False}


class RecordingFM(MockFMClient):
    def generate(self, messages):
        self.last_messages = messages
        return super().generate(messages)


def test_happy_path():
    fm = RecordingFM("ok")
    r = TriageService(FakeML(), fm).process(INCIDENT)
    assert r["status"] == "ok" and r["fm_source"] == "foundation_model"
    assert r["fm"]["recommended_team"] == "DATABASE"


def test_pii_never_reaches_ml_or_fm():
    ml, fm = FakeML(), RecordingFM("ok")
    r = TriageService(ml, fm).process(INCIDENT)
    sent = ml.seen[0] + " ".join(m["content"] for m in fm.last_messages)
    for raw in ["Kasun", "Perera", "kasun.perera12", "123 4567"]:
        assert raw not in sent
    assert r["pii_masked"] == {"EMAIL": 1, "PHONE": 1, "NAME": 1}


def test_invalid_json_retries_then_falls_back():
    fm = MockFMClient("invalid_json")
    r = TriageService(FakeML(), fm).process(INCIDENT)
    assert fm.calls == 2  # original + one repair attempt
    assert r["status"] == "degraded" and r["fm_source"] == "fallback_template"


def test_schema_violation_falls_back():
    r = TriageService(FakeML(), MockFMClient("bad_schema")).process(INCIDENT)
    assert r["status"] == "degraded"


def test_unsafe_output_is_blocked():
    r = TriageService(FakeML(), MockFMClient("unsafe")).process(INCIDENT)
    assert r["status"] == "blocked" and r["fm"] is None
    assert {"destructive_command", "weaken_security"} <= set(r["violations"])


def test_pii_in_output_is_blocked():
    r = TriageService(FakeML(), MockFMClient("pii_leak")).process(INCIDENT)
    assert r["status"] == "blocked" and "pii_in_output" in r["violations"]


def test_guardrail_intervention_is_blocked():
    r = TriageService(FakeML(), MockFMClient("guardrail")).process(INCIDENT)
    assert r["status"] == "blocked"


def test_fm_timeout_degrades_safely():
    r = TriageService(FakeML(), MockFMClient("timeout")).process(INCIDENT)
    assert r["status"] == "degraded" and r["ml"]["team"] == "DATABASE"
    assert r["fm"]["recommended_team"] == "DATABASE"
    assert any("FM unavailable" in w for w in r["warnings"])


def test_ml_outage_routes_to_manual_queue():
    r = TriageService(FakeML(fail=True), MockFMClient("ok")).process(INCIDENT)
    assert r["status"] == "degraded" and r["ml"]["team"] == MANUAL_QUEUE


def test_empty_input_rejected():
    assert TriageService(FakeML(), MockFMClient()).process("   ")["status"] == "rejected"


def test_circuit_breaker_opens_and_recovers():
    now = [0.0]
    breaker = CircuitBreaker(failure_threshold=3, reset_seconds=60, clock=lambda: now[0])
    fm = MockFMClient("timeout", breaker=breaker)
    for _ in range(3):
        with pytest.raises(FMUnavailable):
            fm.generate([])
    assert breaker.is_open
    with pytest.raises(FMUnavailable, match="circuit breaker open"):
        fm.generate([])
    assert fm.calls == 3  # 4th call never reached the dependency
    now[0] = 61
    fm.behaviour = "ok"
    fm.generate([])
    assert not breaker.is_open


class _FailingBedrock:
    def converse(self, **kwargs):
        raise TimeoutError("read timed out")


class _BlockingBedrock:
    def converse(self, **kwargs):
        assert kwargs["guardrailConfig"]["guardrailIdentifier"] == "gr-123"
        return {"stopReason": "guardrail_intervened",
                "output": {"message": {"content": [{"text": "blocked"}]}}}


def test_bedrock_client_normalises_errors():
    client = BedrockFMClient("m", "us-east-1", client=_FailingBedrock())
    with pytest.raises(FMUnavailable):
        client.generate([{"role": "user", "content": "hi"}])


def test_bedrock_client_detects_guardrail():
    from app.fm_client import GuardrailBlocked
    client = BedrockFMClient("m", "us-east-1", guardrail_id="gr-123", client=_BlockingBedrock())
    with pytest.raises(GuardrailBlocked):
        client.generate([{"role": "user", "content": "hi"}])
