"""Create the separate CI/CD deployment workflow inside AWS (no GitHub connection needed):

    Model Registry (Approved) --EventBridge rule--> CodePipeline --> CodeBuild (deploy/buildspec.yml)

The deploy source (deploy/, settings.py) is zipped and uploaded to S3; CodePipeline reads it from S3.
Re-run this script after changing deploy code to upload a new source version.

    python infra/setup_cicd.py
"""
import io
import json
import os
import sys
import zipfile

import boto3
from botocore.exceptions import ClientError

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import settings  # noqa: E402

SOURCE_KEY = f"{settings.S3_PREFIX}/cicd/deploy-source.zip"


def build_source_zip():
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.write(os.path.join(ROOT, "settings.py"), "settings.py")
        for name in ("deploy.py", "buildspec.yml"):
            z.write(os.path.join(ROOT, "deploy", name), f"deploy/{name}")
    return buf.getvalue()


def upsert_codebuild(cb):
    env_vars = [{"name": k, "value": v, "type": "PLAINTEXT"} for k, v in {
        "AWS_REGION": settings.AWS_REGION, "SAGEMAKER_ROLE_ARN": settings.SAGEMAKER_ROLE_ARN,
        "MODEL_PACKAGE_GROUP": settings.MODEL_PACKAGE_GROUP, "ENDPOINT_NAME": settings.ENDPOINT_NAME,
        "PROJECT_TAG": settings.PROJECT_TAG}.items()]
    spec = dict(
        name=settings.CICD_NAME,
        source={"type": "CODEPIPELINE", "buildspec": "deploy/buildspec.yml"},
        artifacts={"type": "CODEPIPELINE"},
        environment={"type": "LINUX_CONTAINER", "image": "aws/codebuild/standard:7.0",
                     "computeType": "BUILD_GENERAL1_SMALL", "environmentVariables": env_vars},
        serviceRole=settings.CODEBUILD_ROLE_ARN,
        timeoutInMinutes=30,
        tags=[{"key": t["Key"], "value": t["Value"]} for t in settings.TAGS],
    )
    try:
        cb.create_project(**spec)
        print("Created CodeBuild project", settings.CICD_NAME)
    except ClientError as e:
        if e.response["Error"]["Code"] != "ResourceAlreadyExistsException":
            raise
        spec.pop("tags")
        cb.update_project(**spec)
        print("Updated CodeBuild project", settings.CICD_NAME)


def upsert_codepipeline(cp):
    definition = {
        "name": settings.CICD_NAME,
        "roleArn": settings.CODEPIPELINE_ROLE_ARN,
        "artifactStore": {"type": "S3", "location": settings.S3_BUCKET},
        "stages": [
            {"name": "Source", "actions": [{
                "name": "DeploySource", "actionTypeId": {"category": "Source", "owner": "AWS",
                                                         "provider": "S3", "version": "1"},
                "configuration": {"S3Bucket": settings.S3_BUCKET, "S3ObjectKey": SOURCE_KEY,
                                  "PollForSourceChanges": "false"},
                "outputArtifacts": [{"name": "src"}]}]},
            {"name": "DeployApprovedModel", "actions": [{
                "name": "DeployToSageMaker", "actionTypeId": {"category": "Build", "owner": "AWS",
                                                              "provider": "CodeBuild", "version": "1"},
                "configuration": {"ProjectName": settings.CICD_NAME},
                "inputArtifacts": [{"name": "src"}]}]},
        ],
    }
    try:
        cp.create_pipeline(pipeline=definition, tags=[{"key": t["Key"], "value": t["Value"]} for t in settings.TAGS])
        print("Created CodePipeline", settings.CICD_NAME)
    except ClientError as e:
        if e.response["Error"]["Code"] != "PipelineNameInUseException":
            raise
        cp.update_pipeline(pipeline=definition)
        print("Updated CodePipeline", settings.CICD_NAME)


def upsert_eventbridge_rule(events, account, region):
    pattern = {
        "source": ["aws.sagemaker"],
        "detail-type": ["SageMaker Model Package State Change"],
        "detail": {"ModelPackageGroupName": [settings.MODEL_PACKAGE_GROUP], "ModelApprovalStatus": ["Approved"]},
    }
    rule = f"{settings.CICD_NAME}-on-approval"
    events.put_rule(Name=rule, EventPattern=json.dumps(pattern), State="ENABLED",
                    Description="Start deployment when a model version is Approved", Tags=settings.TAGS)
    events.put_targets(Rule=rule, Targets=[{
        "Id": "codepipeline",
        "Arn": f"arn:aws:codepipeline:{region}:{account}:{settings.CICD_NAME}",
        "RoleArn": settings.EVENTBRIDGE_ROLE_ARN}])
    print("EventBridge rule", rule, "-> CodePipeline", settings.CICD_NAME)


def main():
    settings.require("S3_BUCKET", "SAGEMAKER_ROLE_ARN")
    region = settings.AWS_REGION
    account = boto3.client("sts", region_name=region).get_caller_identity()["Account"]

    boto3.client("s3", region_name=region).put_object(Bucket=settings.S3_BUCKET, Key=SOURCE_KEY,
                                                      Body=build_source_zip())
    print(f"Uploaded deploy source -> s3://{settings.S3_BUCKET}/{SOURCE_KEY}")

    upsert_codebuild(boto3.client("codebuild", region_name=region))
    upsert_codepipeline(boto3.client("codepipeline", region_name=region))
    upsert_eventbridge_rule(boto3.client("events", region_name=region), account, region)
    print("CI/CD ready. Approve a model version to trigger a deployment.")


if __name__ == "__main__":
    main()
