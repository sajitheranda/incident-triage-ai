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
| Rubric item | Evidence |
|---|---|
| Automated cloud ML pipeline | `evidence/01-pipeline-success.png` |
| Evaluation gate + failure test | `evidence/02-pipeline-gate-failed.png`, `evidence/03-local-gate-test.png` |
| Model registry, versioning, approval | `evidence/04-registry-versions.png`, `evidence/05-approved.png` |
| Separate CI/CD deployment | `evidence/06-codepipeline.png`, `evidence/07-codebuild-log.png` |
| Authenticated inference | `evidence/08-signed-vs-unsigned.png`, demo video |
| Rollback strategy | [technical decision note](docs/technical-decision-note.md#rollback) |
| FM integration + validation | demo video, `evidence/09-bedrock-output.png` |
| PII protection / guardrails | `evidence/10-pii-masked.png`, `evidence/11-guardrail-block.png` |
| Dependency failure handling | `evidence/12-fm-outage-fallback.png` |
| Cleanup | `evidence/13-cleanup.png` |
| Demo video (≤ 5 min) | _link to be added_ |

## Reused code and own contributions
* **Reused / third-party:** open-source libraries only (scikit-learn, pandas, Pydantic, boto3, SageMaker
  Python SDK); pipeline structure follows the public SageMaker Pipelines documentation patterns.
  _TODO: list any workshop code reused, or state that none was used._
* **Own work:** use-case design, synthetic data generator, evaluation gate and criteria, deployment
  automation with smoke test and auto-revert, CI/CD wiring, PII masking, output validation and safety
  layer, failure handling (timeouts, circuit breaker, fallbacks), tests and documentation.
  _TODO: declare AI-assisted development tools, if used, as required by the university's policy._
