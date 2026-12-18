# AWS runbook – run everything in the cloud and capture evidence

Estimated time: 3–5 hours. Estimated cost: $0 on AWS Academy Learner Lab, about $1–3 on a normal account.
Capture each screenshot listed under 📸 and save it to `evidence/`. **Blur the account ID** in every screenshot.

## 0. Prerequisites
```bash
conda activate incident-triage
pip install -r requirements-aws.txt
cp .env.example .env          # fill in the values below
aws sts get-caller-identity   # confirms credentials work
```
* **Learner Lab:** Start Lab → AWS Details → copy the CLI credentials into `~/.aws/credentials` (they
  expire after about 4 hours). `SAGEMAKER_ROLE_ARN` = `arn:aws:iam::<account>:role/LabRole`.
* **Region used for the submitted run: `ap-southeast-2`.** The AWS Organization this account belongs to
  restricts most services to that region with a service control policy. Any region with SageMaker and
  Bedrock works on an unrestricted account.
* Create a private S3 bucket (e.g. `incident-triage-msc-<random>`), **enable versioning** (the CodePipeline
  S3 source needs it) and set `S3_BUCKET`.
* Normal accounts: `python infra/create_service_role.py` → set `SAGEMAKER_ROLE_ARN`.
* Bedrock: Amazon Nova Lite works without a request; Claude models need the one-time Anthropic use-case form.
* New accounts have a quota of 0 for CPU **training** jobs, so by default the pipeline runs `train.py` inside a
  Processing job (`ml.t3.medium`). With training quota available, `run_pipeline.py --training-job` uses a
  SageMaker Training job instead.
* Normal accounts only: Billing → Budgets → create a $5 cost budget.

## 1. Guardrail
```bash
python infra/create_guardrail.py      # copy the ID and version into .env
```
📸 Bedrock → Guardrails → policy summary (PII, content filters, denied topic).

## 2. Training pipeline + gate
```bash
make data
python pipeline/run_pipeline.py --wait              # should register v1 (PendingManualApproval)
python pipeline/run_pipeline.py --degrade --wait    # gate failure in the cloud: GateFailed, nothing registered
make gate-demo                                      # local failure test
```
📸 Pipeline graph (successful run) · 📸 pipeline graph (degraded run ending in GateFailed) · 📸 Evaluate step
output `evaluation.json` · 📸 terminal output of `make gate-demo` and `pytest`.

## 3. Registry + CI/CD
```bash
python infra/setup_cicd.py                          # CodeBuild + CodePipeline + EventBridge rule
python scripts/approve_model.py --list
python scripts/approve_model.py --version 1 --approve --note "macro_f1 0.91, all recalls >= 0.84"
```
Approval → EventBridge → CodePipeline → CodeBuild deploys the endpoint (about 5–10 minutes).
📸 Model Registry versions and statuses · 📸 approval status `Approved` · 📸 CodePipeline execution
(triggered by EventBridge) · 📸 CodeBuild log showing `SUCCESS: endpoint ... serving model version 1`.

Optional, for stronger versioning evidence: run the pipeline again → v2 → approve → it redeploys automatically.

## 4. Authenticated inference
```bash
python -m app.cli --ml endpoint --text "Deadlocks in MySQL billing during nightly batch"   # signed: works
python scripts/unauthenticated_call.py                                                    # unsigned: 403
```
📸 both outputs (note `model_version` in the signed response) · 📸 endpoint page (InService, serverless).

## 5. Foundation model + safety
```bash
python -m app.cli --ml endpoint --fm bedrock --demo-file data/demo_incidents.jsonl
python -m app.cli --ml endpoint --fm bedrock --simulate-bedrock-outage --text "VPN drops in Kandy"
```
📸 normal case (validated JSON) · 📸 PII case (`pii_masked` counts, masked text) · 📸 prompt-injection case
(blocked by the guardrail, or by the safety check) · 📸 outage case (`status: degraded`, fallback summary).

## 6. Rollback (explanation only; optional dry run)
```bash
python scripts/approve_model.py --version 2 --reject --note "rollback drill"
python deploy/deploy.py --model-version 1
python -m app.cli --ml endpoint --text "VPN down"   # verify "model_version": "1"
```

## 7. Clean up (do not skip)
```bash
python infra/cleanup.py --all
```
Then check in the console that the endpoint, CodePipeline, CodeBuild project, pipeline and guardrail are
gone. 📸 the cleanup output. Learner Lab: also click **End Lab**.
