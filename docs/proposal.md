# Proposal – AI-assisted IT Incident Triage

The selected use case is **IT incident triage for an IT operations service desk**. Service-desk agents and
on-call engineers receive free-text incident tickets, which today are read and routed by hand to one of six
resolver teams (Network, Database, Application, Security, Access, Infrastructure). Wrong routing and long,
unstructured tickets delay resolution and make shift handovers error-prone. In the proposed workflow, a new
ticket is first stripped of personal data. A **custom ML model** (TF-IDF + Logistic Regression, trained,
evaluated, registered and deployed through Amazon SageMaker) then classifies the incident and recommends a
resolver team with a confidence score. Low-confidence tickets are flagged for human review. A **managed
foundation model** (Anthropic Claude Haiku on Amazon Bedrock, protected by Bedrock Guardrails) then writes a
structured incident summary, impact statement, priority, next steps and a shift handover note. The output is
validated against a strict JSON schema and safety-checked before it reaches the agent or the ticketing system.
The data source is a **synthetic incident dataset** (3,000 generated tickets with fabricated names, emails,
phone numbers, NIC and employee IDs), and the cloud platform is **AWS**: S3, SageMaker Pipelines, Model
Registry, serverless endpoints, EventBridge, CodePipeline/CodeBuild, Bedrock and Bedrock Guardrails. A
**potential failure scenario** is a Bedrock outage or throttling during a major incident. Without safe
handling, ticket processing would stall or agents would see errors exactly when volume peaks. The design
therefore degrades gracefully: the ML routing still works, a template summary containing the masked original
text is attached, and the ticket is marked for manual review. Similarly, if the ML endpoint is unavailable,
tickets go to a manual triage queue instead of being misrouted.
