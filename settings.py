"""Central configuration, read from environment variables (.env locally, never committed)."""
import os

try:
    from dotenv import load_dotenv

    load_dotenv()
except ImportError:  # python-dotenv is optional (e.g. inside CodeBuild)
    pass


def _get(name, default=None):
    value = os.environ.get(name, default)
    return value if value not in ("", None) else default


AWS_REGION = _get("AWS_REGION", "us-east-1")
PROJECT_TAG = _get("PROJECT_TAG", "incident-triage-ai")

# SageMaker
SAGEMAKER_ROLE_ARN = _get("SAGEMAKER_ROLE_ARN")
S3_BUCKET = _get("S3_BUCKET")
S3_PREFIX = _get("S3_PREFIX", "incident-triage")
PIPELINE_NAME = _get("PIPELINE_NAME", "incident-triage-pipeline")
MODEL_PACKAGE_GROUP = _get("MODEL_PACKAGE_GROUP", "incident-triage-models")
ENDPOINT_NAME = _get("ENDPOINT_NAME", "incident-triage-endpoint")

# CI/CD (in AWS Academy Learner Lab all three can be the LabRole ARN)
CODEBUILD_ROLE_ARN = _get("CODEBUILD_ROLE_ARN", SAGEMAKER_ROLE_ARN)
CODEPIPELINE_ROLE_ARN = _get("CODEPIPELINE_ROLE_ARN", SAGEMAKER_ROLE_ARN)
EVENTBRIDGE_ROLE_ARN = _get("EVENTBRIDGE_ROLE_ARN", SAGEMAKER_ROLE_ARN)
CICD_NAME = _get("CICD_NAME", "incident-triage-deploy")

# Foundation model (Amazon Bedrock)
BEDROCK_MODEL_ID = _get("BEDROCK_MODEL_ID", "anthropic.claude-3-haiku-20240307-v1:0")
BEDROCK_GUARDRAIL_ID = _get("BEDROCK_GUARDRAIL_ID")
BEDROCK_GUARDRAIL_VERSION = _get("BEDROCK_GUARDRAIL_VERSION", "DRAFT")
FM_TIMEOUT_SECONDS = float(_get("FM_TIMEOUT_SECONDS", "20"))

TAGS = [{"Key": "project", "Value": PROJECT_TAG}]


def require(*names):
    missing = [n for n in names if not globals().get(n)]
    if missing:
        raise SystemExit(f"Missing configuration: {', '.join(missing)}. Set them in .env (see .env.example).")
