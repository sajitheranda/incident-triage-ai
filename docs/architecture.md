# Architecture

```mermaid
flowchart LR
  subgraph DEV["Developer laptop / repo"]
    CODE["Git repo<br/>ml/, pipeline/, deploy/, app/"]
    TESTS["pytest<br/>local gate failure test"]
  end

  subgraph TRAIN["ML pipeline (SageMaker Pipelines)"]
    S3D[("S3<br/>synthetic incidents")]
    PRE["Preprocess<br/>(Processing job)"]
    TR["Train<br/>TF-IDF + LogReg"]
    EV["Evaluate<br/>evaluation.json"]
    GATE{"Evaluation gate<br/>macro-F1 ≥ 0.85<br/>class recall ≥ 0.70<br/>beats baseline"}
    FAIL["Fail step<br/>(not registered)"]
    REG[("Model Registry<br/>v1, v2, …<br/>PendingManualApproval")]
  end

  subgraph CD["Separate CI/CD deployment workflow"]
    APPROVE["Human approval<br/>status → Approved"]
    EB["EventBridge rule<br/>ModelPackage Approved"]
    CP["CodePipeline"]
    CB["CodeBuild<br/>deploy.py + smoke test<br/>auto-revert on failure"]
  end

  EP["SageMaker serverless endpoint<br/>IAM SigV4 auth<br/>returns model_version"]

  subgraph APP["Triage application (app/)"]
    IN["Incident text"]
    PII["1. PII masking"]
    ML["2. ML routing"]
    FM["3. Bedrock Amazon Nova Lite<br/>+ Bedrock Guardrails"]
    VAL["4. JSON schema validation<br/>(1 repair retry)"]
    SAFE["5. Output safety check"]
    OUT["Agent / ticketing system"]
    FB["Fallbacks: manual queue,<br/>template summary, circuit breaker"]
  end

  CODE -->|run_pipeline.py| PRE
  S3D --> PRE --> TR --> EV --> GATE
  GATE -- pass --> REG
  GATE -- fail --> FAIL
  REG --> APPROVE --> EB --> CP --> CB --> EP
  IN --> PII --> ML
  ML -->|signed request| EP
  ML --> FM --> VAL --> SAFE --> OUT
  ML -. failure .-> FB
  FM -. timeout / outage .-> FB
  SAFE -. unsafe .-> FB
  FB --> OUT
```

**Trust boundaries**
* Raw incident text (which may contain PII) never leaves the application. Only masked text is sent to the
  SageMaker endpoint and Bedrock.
* The endpoint can only be invoked with IAM-signed requests. There are no public URLs and no API keys.
* CI/CD runs entirely inside AWS (EventBridge → CodePipeline → CodeBuild). No credentials are stored in the
  repository or in GitHub.
