"""Delete every billable resource created by this project. Run after capturing evidence.

    python infra/cleanup.py            # endpoint, models, configs, CI/CD, pipeline, guardrail
    python infra/cleanup.py --all      # also model registry group and S3 objects under the prefix
"""
import argparse
import os
import sys

import boto3
from botocore.exceptions import ClientError

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import settings  # noqa: E402


def attempt(label, fn, *args, **kwargs):
    try:
        fn(*args, **kwargs)
        print("deleted:", label)
    except ClientError as e:
        print(f"skip   : {label} ({e.response['Error']['Code']})")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--all", action="store_true")
    args = parser.parse_args()
    region = settings.AWS_REGION
    sm = boto3.client("sagemaker", region_name=region)

    attempt(f"endpoint {settings.ENDPOINT_NAME}", sm.delete_endpoint, EndpointName=settings.ENDPOINT_NAME)
    for cfg in sm.list_endpoint_configs(NameContains="incident-triage", MaxResults=100)["EndpointConfigs"]:
        attempt(f"endpoint config {cfg['EndpointConfigName']}", sm.delete_endpoint_config,
                EndpointConfigName=cfg["EndpointConfigName"])
    for m in sm.list_models(NameContains="incident-triage", MaxResults=100)["Models"]:
        attempt(f"model {m['ModelName']}", sm.delete_model, ModelName=m["ModelName"])

    events = boto3.client("events", region_name=region)
    rule = f"{settings.CICD_NAME}-on-approval"
    attempt(f"eventbridge targets {rule}", events.remove_targets, Rule=rule, Ids=["codepipeline"])
    attempt(f"eventbridge rule {rule}", events.delete_rule, Name=rule)
    attempt(f"codepipeline {settings.CICD_NAME}", boto3.client("codepipeline", region_name=region).delete_pipeline,
            name=settings.CICD_NAME)
    attempt(f"codebuild {settings.CICD_NAME}", boto3.client("codebuild", region_name=region).delete_project,
            name=settings.CICD_NAME)
    attempt(f"sagemaker pipeline {settings.PIPELINE_NAME}", sm.delete_pipeline, PipelineName=settings.PIPELINE_NAME)

    if settings.BEDROCK_GUARDRAIL_ID:
        attempt(f"guardrail {settings.BEDROCK_GUARDRAIL_ID}",
                boto3.client("bedrock", region_name=region).delete_guardrail,
                guardrailIdentifier=settings.BEDROCK_GUARDRAIL_ID)

    if args.all:
        pkgs = sm.list_model_packages(ModelPackageGroupName=settings.MODEL_PACKAGE_GROUP, MaxResults=100)
        for p in pkgs["ModelPackageSummaryList"]:
            attempt(f"model package v{p['ModelPackageVersion']}", sm.delete_model_package,
                    ModelPackageName=p["ModelPackageArn"])
        attempt(f"model package group {settings.MODEL_PACKAGE_GROUP}", sm.delete_model_package_group,
                ModelPackageGroupName=settings.MODEL_PACKAGE_GROUP)
        if settings.S3_BUCKET:
            bucket = boto3.resource("s3", region_name=region).Bucket(settings.S3_BUCKET)
            bucket.objects.filter(Prefix=settings.S3_PREFIX + "/").delete()
            print(f"deleted: s3://{settings.S3_BUCKET}/{settings.S3_PREFIX}/*")

    print("Cleanup finished. Check Billing > Cost Explorer (tag project=%s) to confirm." % settings.PROJECT_TAG)


if __name__ == "__main__":
    main()
