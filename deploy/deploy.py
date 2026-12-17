"""Deploy an APPROVED model version from the SageMaker Model Registry to a serverless endpoint.

Run by CodeBuild (deploy/buildspec.yml) when EventBridge sees a model package become Approved.
Can also be run manually, e.g. for a rollback:

    python deploy/deploy.py                    # latest Approved version
    python deploy/deploy.py --model-version 2  # specific Approved version (rollback)

Safety:
  * Only versions with ModelApprovalStatus == Approved can be deployed.
  * After deployment a smoke test must pass AND the endpoint must report the expected
    MODEL_VERSION; otherwise the endpoint is reverted to its previous endpoint config.
"""
import argparse
import json
import os
import sys
import time

import boto3
from botocore.exceptions import ClientError

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import settings  # noqa: E402

SMOKE_TEXT = "Replication lag on PostgreSQL orders replica is over 300 seconds, queries timing out."


def find_approved_package(sm, group, version=None):
    paginator = sm.get_paginator("list_model_packages")
    packages = [p for page in paginator.paginate(ModelPackageGroupName=group, ModelApprovalStatus="Approved",
                                                 SortBy="CreationTime", SortOrder="Descending")
                for p in page["ModelPackageSummaryList"]]
    if version is not None:
        packages = [p for p in packages if p["ModelPackageVersion"] == version]
    if not packages:
        raise SystemExit(f"No Approved model package found in '{group}'"
                         + (f" with version {version}" if version else ""))
    return packages[0]


def current_endpoint_config(sm, endpoint):
    try:
        return sm.describe_endpoint(EndpointName=endpoint)["EndpointConfigName"]
    except ClientError:
        return None


def create_model_and_config(sm, package_arn, version, role):
    pkg = sm.describe_model_package(ModelPackageName=package_arn)
    container = pkg["InferenceSpecification"]["Containers"][0]
    env = dict(container.get("Environment", {}))
    env["MODEL_VERSION"] = str(version)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    model_name = f"incident-triage-v{version}-{stamp}"
    config_name = f"incident-triage-v{version}-{stamp}"

    sm.create_model(ModelName=model_name, ExecutionRoleArn=role, Tags=settings.TAGS,
                    PrimaryContainer={"Image": container["Image"], "ModelDataUrl": container["ModelDataUrl"],
                                      "Environment": env})
    sm.create_endpoint_config(
        EndpointConfigName=config_name, Tags=settings.TAGS,
        ProductionVariants=[{"VariantName": "AllTraffic", "ModelName": model_name,
                             "ServerlessConfig": {"MemorySizeInMB": 2048, "MaxConcurrency": 2}}])
    return config_name


def wait_in_service(sm, endpoint):
    sm.get_waiter("endpoint_in_service").wait(EndpointName=endpoint, WaiterConfig={"Delay": 20, "MaxAttempts": 60})


def smoke_test(runtime, endpoint, expected_version):
    resp = runtime.invoke_endpoint(EndpointName=endpoint, ContentType="application/json",
                                   Body=json.dumps({"text": SMOKE_TEXT}))
    body = json.loads(resp["Body"].read())
    print("Smoke test response:", json.dumps(body))
    pred = body["predictions"][0]
    assert body["model_version"] == str(expected_version), "endpoint is not serving the expected version"
    assert pred["team"] and 0.0 <= pred["confidence"] <= 1.0, "invalid prediction payload"
    return body


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--model-version", type=int, help="deploy this Approved version (rollback)")
    args = parser.parse_args()
    settings.require("SAGEMAKER_ROLE_ARN")

    sm = boto3.client("sagemaker", region_name=settings.AWS_REGION)
    runtime = boto3.client("sagemaker-runtime", region_name=settings.AWS_REGION)
    endpoint = settings.ENDPOINT_NAME

    pkg = find_approved_package(sm, settings.MODEL_PACKAGE_GROUP, args.model_version)
    version, arn = pkg["ModelPackageVersion"], pkg["ModelPackageArn"]
    print(f"Deploying Approved model version {version}: {arn}")

    previous = current_endpoint_config(sm, endpoint)
    new_config = create_model_and_config(sm, arn, version, settings.SAGEMAKER_ROLE_ARN)
    if previous:
        print(f"Updating endpoint {endpoint}: {previous} -> {new_config}")
        sm.update_endpoint(EndpointName=endpoint, EndpointConfigName=new_config)
    else:
        print(f"Creating endpoint {endpoint} with {new_config}")
        sm.create_endpoint(EndpointName=endpoint, EndpointConfigName=new_config, Tags=settings.TAGS)

    try:
        wait_in_service(sm, endpoint)
        smoke_test(runtime, endpoint, version)
    except Exception as exc:  # deployment verification failed -> automatic rollback
        print(f"DEPLOYMENT VERIFICATION FAILED: {exc}")
        if previous:
            print(f"Rolling back endpoint to previous config {previous}")
            sm.update_endpoint(EndpointName=endpoint, EndpointConfigName=previous)
            wait_in_service(sm, endpoint)
        sys.exit(1)

    print(f"SUCCESS: endpoint '{endpoint}' is serving model version {version}")


if __name__ == "__main__":
    main()
