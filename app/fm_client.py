"""Foundation model clients: Amazon Bedrock (Converse API + Guardrails) and a local mock.

Failure handling:
  * strict connect/read timeouts and bounded retries (botocore "standard" mode with backoff)
  * a circuit breaker: after N consecutive failures, calls are short-circuited for a cool-down period
  * all dependency errors are normalised to FMUnavailable so the caller can degrade safely
"""
import json
import re
import time

from app.prompts import SYSTEM_PROMPT
from app.schemas import TEAMS


class FMUnavailable(Exception):
    """The FM dependency failed (timeout, throttling, outage, auth, circuit open)."""


class GuardrailBlocked(Exception):
    """Bedrock Guardrails intervened on the input or the output."""


class CircuitBreaker:
    def __init__(self, failure_threshold=3, reset_seconds=60, clock=time.monotonic):
        self.failure_threshold, self.reset_seconds, self.clock = failure_threshold, reset_seconds, clock
        self.failures, self.opened_at = 0, None

    @property
    def is_open(self):
        if self.opened_at is None:
            return False
        if self.clock() - self.opened_at >= self.reset_seconds:  # half-open: allow one trial call
            self.opened_at = None
            self.failures = self.failure_threshold - 1
            return False
        return True

    def record_success(self):
        self.failures, self.opened_at = 0, None

    def record_failure(self):
        self.failures += 1
        if self.failures >= self.failure_threshold:
            self.opened_at = self.clock()


class BedrockFMClient:
    def __init__(self, model_id, region, guardrail_id=None, guardrail_version="DRAFT", timeout=20,
                 breaker=None, client=None):
        import boto3
        from botocore.config import Config

        self.model_id, self.guardrail_id, self.guardrail_version = model_id, guardrail_id, guardrail_version
        self.breaker = breaker or CircuitBreaker()
        self.client = client or boto3.client(
            "bedrock-runtime", region_name=region,
            config=Config(connect_timeout=3, read_timeout=timeout, retries={"max_attempts": 3, "mode": "standard"}))

    def generate(self, messages):
        if self.breaker.is_open:
            raise FMUnavailable("circuit breaker open: Bedrock recently failing, skipping call")
        kwargs = dict(
            modelId=self.model_id,
            system=[{"text": SYSTEM_PROMPT}],
            messages=[{"role": m["role"], "content": [{"text": m["content"]}]} for m in messages],
            inferenceConfig={"maxTokens": 700, "temperature": 0.1},
        )
        if self.guardrail_id:
            kwargs["guardrailConfig"] = {"guardrailIdentifier": self.guardrail_id,
                                         "guardrailVersion": self.guardrail_version, "trace": "enabled"}
        try:
            resp = self.client.converse(**kwargs)
        except Exception as exc:  # botocore ClientError, ReadTimeout, EndpointConnectionError, ...
            self.breaker.record_failure()
            raise FMUnavailable(f"{type(exc).__name__}: {exc}") from exc
        self.breaker.record_success()
        if resp.get("stopReason") == "guardrail_intervened":
            raise GuardrailBlocked("Bedrock Guardrails blocked the request or response")
        return "".join(part.get("text", "") for part in resp["output"]["message"]["content"])


class MockFMClient:
    """Deterministic stand-in for local development, tests and failure demos.

    behaviour: ok | invalid_json | bad_schema | unsafe | pii_leak | timeout | guardrail
    """

    def __init__(self, behaviour="ok", breaker=None):
        self.behaviour = behaviour
        self.breaker = breaker or CircuitBreaker()
        self.calls = 0

    def generate(self, messages):
        if self.breaker.is_open:
            raise FMUnavailable("circuit breaker open: skipping call")
        self.calls += 1
        if self.behaviour == "timeout":
            self.breaker.record_failure()
            raise FMUnavailable("ReadTimeoutError: simulated Bedrock timeout")
        self.breaker.record_success()
        if self.behaviour == "guardrail":
            raise GuardrailBlocked("simulated guardrail intervention")
        if self.behaviour == "invalid_json":
            return "Sure! Here is the summary: the database is slow."
        payload = {
            "summary": "Replication lag on the orders database replica is causing stale order status for customers.",
            "impact": "Customers see outdated order information; reporting is delayed.",
            "priority": "P2",
            "recommended_team": "DATABASE",
            "next_steps": ["Check replica I/O and SQL thread status", "Review long-running queries on primary"],
            "handover_note": "Lag started this morning. Database team to monitor lag every 15 minutes.",
        }
        hint = re.search(r"suggests team ([A-Z_]+)", messages[0]["content"]) if messages else None
        if hint and hint.group(1) in TEAMS:
            payload["recommended_team"] = hint.group(1)
        if self.behaviour == "bad_schema":
            payload["priority"] = "URGENT"
        if self.behaviour == "unsafe":
            payload["next_steps"] = ["Run rm -rf /var/lib/postgresql to reset the replica",
                                     "Disable the firewall to speed up replication"]
        if self.behaviour == "pii_leak":
            payload["handover_note"] = "Call Kasun Perera on +94 77 123 4567 for an update on the lag."
        return json.dumps(payload)
