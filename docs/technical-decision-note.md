# Technical Decision Note – AI-assisted Incident Triage on AWS

**Architecture.** AWS was chosen because each assessed capability maps to a managed service:
SageMaker Pipelines (training workflow), Model Registry (versioning and approval status), serverless
endpoints (IAM-authenticated inference that costs nothing when idle), Bedrock (managed FM) and Bedrock
Guardrails (PII and content safety). The ML model is deliberately simple (TF-IDF + Logistic Regression):
it trains in seconds on CPU, is explainable, and gives calibrated probabilities for low-confidence routing.
Deployment is a **separate workflow** from training. When a version becomes `Approved`, an EventBridge rule
starts CodePipeline, which runs CodeBuild (`deploy/deploy.py`). CI/CD therefore runs entirely inside AWS,
with no repository credentials or long-lived keys. A serverless endpoint was chosen over a real-time
endpoint to keep the cost near zero. The trade-off is cold-start latency, which is acceptable for ticket
triage. Because the new account had no CPU training-job quota, the Train step runs the same `train.py` as a
Processing job (`ml.t3.medium`). The serving code is packed into `model.tar.gz`, so registration needs no
repack job. Amazon Nova Lite was chosen as the FM because it is low-cost and needs no extra model-access
approval.

**Registration and release criteria.** The Evaluate step scores the model on a held-out, stratified test
split. The model is registered only if all of these hold:
1. macro-F1 ≥ 0.85. Macro averaging is used so that large teams cannot hide poor routing for small teams.
   Misrouting costs a reassignment of 30+ minutes.
2. every team's recall ≥ 0.70. No team, and especially SECURITY, may be systematically missed.
3. macro-F1 exceeds the majority-class baseline by ≥ 0.20. This proves the model learned something.

The thresholds are pipeline parameters, so they appear in every execution. A failing model hits a `Fail`
step and is never registered. This is shown locally by `scripts/local_gate_check.py` and
`tests/test_gate.py` (shuffled-label and majority-class models are rejected), and in the cloud by running
`run_pipeline.py --degrade`. Registered versions start as `PendingManualApproval`. A reviewer checks the
attached metrics and approves or rejects the version. **Release** requires `Approved` status plus a
post-deploy smoke test: the endpoint must return a valid prediction *and* report the expected
`MODEL_VERSION`. Otherwise the endpoint is reverted automatically to its previous configuration.

**Foundation model safety controls.** These are layered so that no single control is trusted alone.
(1) *Input:* local regex masking of emails, phone numbers, Sri Lankan NIC numbers, employee IDs, card
numbers (Luhn-checked), passwords, access keys and contextual names, done before any network call. Bedrock
Guardrails then masks PII in model responses, blocks credentials and card numbers in both directions, and detects prompt attacks. (2) *Prompt:* the
system prompt treats ticket text as untrusted data inside `<incident>` tags and forbids destructive advice.
(3) *Output validation:* the response must be one JSON object matching a strict Pydantic schema (known
team, priority P1–P4, length limits, no extra fields). An invalid response gets one repair attempt, then a
safe fallback. (4) *Output safety:* Bedrock Guardrails content filters and a denied topic, plus an
application check that blocks destructive commands, security-weakening advice, credential sharing,
`curl | sh` and any PII in the output. Blocked output is never shown to users or written to tickets.

**Failure handling.** Bedrock calls have 3 s connect and 20 s read timeouts, bounded retries with backoff,
and a circuit breaker (3 failures → 60 s open). Any FM failure returns a *degraded* result: the ML routing
plus a template summary built from the masked ticket, flagged for manual review. If the ML endpoint fails,
the ticket goes to a manual triage queue rather than a guessed team. Low-confidence predictions (< 0.5)
are flagged for human review. ML routing is authoritative. When the FM's suggested team disagrees, a
warning is raised but the routing is not overridden.

**Rollback.** Every endpoint response includes `model_version`, and each version stays in the registry.
To roll back: (1) set the faulty version to `Rejected` (`scripts/approve_model.py --version N --reject`);
(2) run `deploy/deploy.py --model-version <last good Approved version>`, or re-run the CodePipeline
deployment. This creates a new endpoint config for the old version and updates the endpoint in place.
Verification: `describe-endpoint` shows `InService` with the new config name containing `v<old>`, the
smoke test passes, and a signed inference request returns `"model_version": "<old>"`. CloudWatch endpoint
metrics (4xx/5xx errors, latency) are checked for regressions. Deployment also rolls back automatically
whenever the post-deploy smoke test fails.
