# Demo video script (target 4:30, limit 5:00)

Before recording: start the endpoint if it was cleaned up (approve again, or run `python deploy/deploy.py`),
`conda activate incident-triage`, increase the terminal font size, and **hide the account ID** (crop or blur).
Have these tabs open in the console (region ap-southeast-2): SageMaker Pipelines graph, Model Registry,
CodePipeline, Bedrock Guardrails.

| Time | Show | Say (short) |
|---|---|---|
| 0:00–0:30 | README / architecture diagram | "An IT service desk receives free-text incidents. A SageMaker model routes each ticket to a team, and a Bedrock foundation model writes the summary and handover note, with safety controls around it." |
| 0:30–1:15 | SageMaker pipeline graph: successful run, then the degraded run ending in **GateFailed** | "Preprocess, train, evaluate, then a gate: macro-F1 ≥ 0.85, every team's recall ≥ 0.70, and it must beat the baseline. A bad model fails here and is never registered." |
| 1:15–1:45 | Model Registry: v1 **Approved**, with metrics | "Passing models are registered as PendingManualApproval. I reviewed the metrics and approved version 1." |
| 1:45–2:15 | CodePipeline execution (trigger: EventBridge) and the CodeBuild log line `SUCCESS ... model version 1` | "Approval fires an EventBridge event that starts a separate deployment pipeline. CodeBuild deploys to a serverless endpoint and runs a smoke test, and automatically reverts if the test fails." |
| 2:15–2:50 | Terminal: `python -m app.cli --ml endpoint --text "Deadlocks in MySQL billing during nightly batch" --mock-fm ok`, then `python scripts/unauthenticated_call.py` | "A signed IAM request returns team DATABASE, and model_version 1 proves which version is serving. The same call without AWS credentials gets 403." |
| 2:50–3:40 | Terminal: `python -m app.cli --ml endpoint --fm bedrock --demo-file data/demo_incidents.jsonl` (scroll to the `pii` and `prompt_injection` cases) | "Real Bedrock call: validated JSON summary. Personal data is masked before leaving the app, so only placeholders reach the model. The prompt-injection ticket is blocked by Bedrock Guardrails." |
| 3:40–4:20 | Terminal: `python -m app.cli --ml endpoint --fm bedrock --simulate-bedrock-outage --text "VPN drops in Kandy"` | "If Bedrock fails, the app does not crash. It keeps the ML routing, attaches a template summary and flags the ticket for review. A circuit breaker stops repeated calls." |
| 4:20–4:40 | Decision note, Rollback section | "Rollback: reject the bad version and redeploy the last approved one with deploy.py --model-version. Verification is that the endpoint reports that model_version." |

## Screenshot checklist (save in `evidence/`, blur the account ID)
1. `01-pipeline-success.png`: SageMaker → Pipelines → incident-triage-pipeline → successful execution graph
2. `02-pipeline-gate-failed.png`: the degraded execution, showing **GateFailed** and its error message
3. `03-registry.png`: Model Registry → incident-triage-models → versions with statuses
4. `04-codepipeline.png`: CodePipeline → incident-triage-deploy → Succeeded execution (trigger: EventBridge)
5. `05-endpoint.png`: SageMaker → Endpoints → incident-triage-endpoint → InService, serverless
6. `06-guardrail.png`: Bedrock → Guardrails → incident-triage-guardrail → policies
