"""Create the single service role used by SageMaker, CodeBuild, CodePipeline and EventBridge.

Not needed in AWS Academy Learner Lab (use LabRole there). Permissions are scoped to this project:
SageMaker, the project S3 bucket, its own logs, starting the deploy pipeline/build, and passing itself.

    python infra/create_service_role.py     # prints the role ARN to put in .env as SAGEMAKER_ROLE_ARN
    python infra/create_service_role.py --delete
"""
import argparse
import json
import os
import sys

import boto3
from botocore.exceptions import ClientError

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import settings  # noqa: E402

ROLE_NAME = "IncidentTriageServiceRole"
TRUST = {
    "Version": "2012-10-17",
    "Statement": [{"Effect": "Allow", "Action": "sts:AssumeRole", "Principal": {"Service": [
        "sagemaker.amazonaws.com", "codebuild.amazonaws.com", "codepipeline.amazonaws.com",
        "events.amazonaws.com"]}}],
}


def inline_policy(account, region):
    bucket = settings.S3_BUCKET
    role_arn = f"arn:aws:iam::{account}:role/{ROLE_NAME}"
    return {
        "Version": "2012-10-17",
        "Statement": [
            {"Sid": "ProjectBucket", "Effect": "Allow", "Action": ["s3:GetObject", "s3:PutObject", "s3:DeleteObject",
             "s3:ListBucket", "s3:GetBucketLocation", "s3:GetObjectVersion", "s3:GetBucketVersioning"],
             "Resource": [f"arn:aws:s3:::{bucket}", f"arn:aws:s3:::{bucket}/*"]},
            {"Sid": "Logs", "Effect": "Allow", "Action": ["logs:CreateLogGroup", "logs:CreateLogStream",
             "logs:PutLogEvents", "logs:DescribeLogStreams"], "Resource": "*"},
            {"Sid": "PassSelf", "Effect": "Allow", "Action": "iam:PassRole", "Resource": role_arn},
            {"Sid": "StartDeployWorkflow", "Effect": "Allow",
             "Action": ["codepipeline:StartPipelineExecution", "codebuild:StartBuild", "codebuild:BatchGetBuilds"],
             "Resource": [f"arn:aws:codepipeline:{region}:{account}:{settings.CICD_NAME}",
                          f"arn:aws:codebuild:{region}:{account}:project/{settings.CICD_NAME}"]},
            {"Sid": "CodeBuildReports", "Effect": "Allow", "Action": ["codebuild:CreateReportGroup",
             "codebuild:CreateReport", "codebuild:UpdateReport", "codebuild:BatchPutTestCases"], "Resource": "*"},
        ],
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--delete", action="store_true")
    args = parser.parse_args()
    iam = boto3.client("iam")
    account = boto3.client("sts").get_caller_identity()["Account"]

    if args.delete:
        for arn in [p["PolicyArn"] for p in iam.list_attached_role_policies(RoleName=ROLE_NAME)["AttachedPolicies"]]:
            iam.detach_role_policy(RoleName=ROLE_NAME, PolicyArn=arn)
        for name in iam.list_role_policies(RoleName=ROLE_NAME)["PolicyNames"]:
            iam.delete_role_policy(RoleName=ROLE_NAME, PolicyName=name)
        iam.delete_role(RoleName=ROLE_NAME)
        print("Deleted", ROLE_NAME)
        return

    settings.require("S3_BUCKET")
    try:
        role = iam.create_role(RoleName=ROLE_NAME, AssumeRolePolicyDocument=json.dumps(TRUST),
                               Description="Incident triage MSc project: SageMaker/CodeBuild/CodePipeline/EventBridge",
                               Tags=settings.TAGS)["Role"]
    except ClientError as e:
        if e.response["Error"]["Code"] != "EntityAlreadyExists":
            raise
        role = iam.get_role(RoleName=ROLE_NAME)["Role"]
        iam.update_assume_role_policy(RoleName=ROLE_NAME, PolicyDocument=json.dumps(TRUST))
    # SageMaker jobs/endpoints need broad SageMaker + ECR image pull permissions: AWS managed policy.
    iam.attach_role_policy(RoleName=ROLE_NAME, PolicyArn="arn:aws:iam::aws:policy/AmazonSageMakerFullAccess")
    iam.put_role_policy(RoleName=ROLE_NAME, PolicyName="IncidentTriageProjectAccess",
                        PolicyDocument=json.dumps(inline_policy(account, settings.AWS_REGION)))
    print(f"SAGEMAKER_ROLE_ARN={role['Arn']}")


if __name__ == "__main__":
    main()
