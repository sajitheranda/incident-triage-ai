# AI-assisted IT Incident Triage on AWS

MSc in Data Science and AI (University of Moratuwa) – *Continuous Assessment in Applied AI Deployment*.

An IT service desk receives free-text incident tickets. This prototype:
1. **routes** each ticket to a resolver team with a custom ML model, trained and gated in **SageMaker
   Pipelines**, approved in the **Model Registry**, deployed by a **separate CI/CD workflow** to an
   **IAM-authenticated serverless endpoint**;
2. **summarises** it with a managed foundation model (**Amazon Nova Lite on Amazon Bedrock**), protected by
   PII masking, **Bedrock Guardrails**, strict output validation, output safety checks and safe fallbacks.

* Proposal: [docs/proposal.md](docs/proposal.md)
* Architecture diagram: [docs/architecture.md](docs/architecture.md)
* Technical decision note: [docs/technical-decision-note.md](docs/technical-decision-note.md)
* Cloud runbook (how the evidence was produced): [docs/aws-runbook.md](docs/aws-runbook.md)

## Repository layout
| Path | Purpose |
|---|---|
| `data/generate_synthetic.py` | Synthetic incident generator (all PII fabricated) |
| `data/demo_incidents.jsonl` | Demo / test cases: normal, PII, prompt injection, … |
| `ml/` | `preprocess.py`, `train.py`, `evaluate.py` (registration gate), `inference.py` (serving) |
| `pipeline/` | SageMaker Pipeline definition and runner |
| `deploy/` | `deploy.py` (approved model → endpoint, smoke test, auto-revert) + CodeBuild `buildspec.yml` |
| `infra/` | CI/CD setup (EventBridge → CodePipeline → CodeBuild), Bedrock Guardrail, cleanup |
| `app/` | Triage workflow: PII masking, ML client, Bedrock client, validation, safety, fallbacks |
| `scripts/` | Model approval, local gate demo, unauthenticated-call check |
| `tests/` | 46 unit and workflow tests (gate failure test, PII, validation, safety, failure handling) |
| `evidence/` | Screenshots and logs from the cloud run |

## Quick start (local, no AWS needed)
```bash
conda create -n incident-triage python=3.10 -y && conda activate incident-triage
pip install -r requirements.txt
make test          # 46 tests
make gate-demo     # good model passes the gate, bad model rejected (local failure test)
make demo-local    # full workflow with local model + mocked FM
python -m app.cli --text "VPN drops in Kandy" --mock-fm timeout   # failure handling
python -m app.cli --text "DB slow" --mock-fm unsafe               # output blocked
```

## Running on AWS
```bash
pip install -r requirements-aws.txt
cp .env.example .env   # fill in bucket, role ARN, etc. (.env is git-ignored)
```
Then follow [docs/aws-runbook.md](docs/aws-runbook.md): guardrail → pipeline → approval → CI/CD deploy →
authenticated inference → Bedrock → **cleanup** (`python infra/cleanup.py --all`).

Configuration is read only from environment variables ([settings.py](settings.py)). No credentials, account
IDs or keys are committed. AWS access uses the caller's IAM credentials (Learner Lab session or SSO).

## Evidence
Cloud run: AWS `ap-southeast-2`, 18 December 2026. Logs are raw command output (account ID redacted).
Screenshots (`*.png`) are console captures; account details are redacted.

| Rubric item | Evidence |
|---|---|
| Automated cloud ML pipeline | [pipeline-run-1-good.log](evidence/pipeline-run-1-good.log) (all 5 steps Succeeded), [cloud-evaluation-run-1.json](evidence/cloud-evaluation-run-1.json), [screenshot](evidence/01-pipeline-success.png) |
| Evaluation gate + failure test | Cloud: [pipeline-run-2-degraded-gate-fails.log](evidence/pipeline-run-2-degraded-gate-fails.log) (GateFailed, nothing registered) · Local: `make gate-demo`, [tests/test_gate.py](tests/test_gate.py) · [screenshot](evidence/02-pipeline-gate-failed.png) |
| Model registry, versioning, approval | [registry-after-run-1.log](evidence/registry-after-run-1.log) (v1 PendingManualApproval), [approve-v1.log](evidence/approve-v1.log) (→ Approved) · screenshots: [v1 Approved + metrics](evidence/03-registry.png), [approval history](evidence/03b-registry-activity.png) |
| Separate CI/CD deployment | [codepipeline-executions.log](evidence/codepipeline-executions.log) (trigger = EventBridge), [codebuild-deploy-v1.log](evidence/codebuild-deploy-v1.log) (smoke test, `serving model version 1`) · [screenshot](evidence/04-codepipeline.png) |
| Authenticated inference | [authenticated-inference.log](evidence/authenticated-inference.log): signed request → `model_version: "1"`, unsigned → HTTP 403 · [endpoint screenshot](evidence/05-endpoint.png) (serverless, InService, model v1) · [demo video](https://drive.google.com/file/d/1eJGICDAfPk_77NNDk-pwdDfl3cG6uLUv/view?usp=sharing) (2:32) |
| Rollback strategy | [technical decision note](docs/technical-decision-note.md) (Rollback section) |
| FM integration + validation | [end-to-end-endpoint-bedrock-guardrail.log](evidence/end-to-end-endpoint-bedrock-guardrail.log), [fm-output-validation-fallback.log](evidence/fm-output-validation-fallback.log) · [demo video](https://drive.google.com/file/d/1eJGICDAfPk_77NNDk-pwdDfl3cG6uLUv/view?usp=sharing) (2:32, 3:12) |
| PII protection | `pii` case in the end-to-end log (`pii_masked` counts, only placeholders sent), [tests/test_pii.py](tests/test_pii.py) · [guardrail PII filters](evidence/06c-guardrail-pii.png) |
| Output safety / guardrails | `prompt_injection` case blocked by Bedrock Guardrails (end-to-end log), [fm-output-safety-block.log](evidence/fm-output-safety-block.log) · guardrail screenshots: [content filters](evidence/06-guardrail.png), [denied topic](evidence/06b-guardrail-denied-topic.png) |
| Dependency failure handling | [fm-dependency-failure-fallback.log](evidence/fm-dependency-failure-fallback.log), [fm-failure-anthropic-not-enabled-circuit-breaker.log](evidence/fm-failure-anthropic-not-enabled-circuit-breaker.log) (real Bedrock errors → fallback + circuit breaker) |
| Cleanup | [cleanup.log](evidence/cleanup.log): all project resources deleted after evidence was captured, with a verification listing |
| Demo video (≤ 5 min) | [Demo video (Google Drive, 4:49)](https://drive.google.com/file/d/1eJGICDAfPk_77NNDk-pwdDfl3cG6uLUv/view?usp=sharing): pipeline + gate failure, registry approval, CI/CD, authenticated inference (signed vs 403), PII masking, guardrail block, Bedrock outage fallback, rollback plan |

## Reused code and own contributions
* **Reused / third-party:** open-source libraries only (scikit-learn, pandas, Pydantic, boto3, SageMaker
  Python SDK); pipeline structure follows the public SageMaker Pipelines documentation patterns.
  No workshop code was reused. The workshop's concepts (pipeline with an evaluation gate, model registry
  approval, separate deployment workflow, guardrails) informed the design only.
* **Own work:** use-case design, synthetic data generator, evaluation gate and criteria, deployment
  automation with smoke test and auto-revert, CI/CD wiring, PII masking, output validation and safety
  layer, failure handling (timeouts, circuit breaker, fallbacks), tests and documentation.
