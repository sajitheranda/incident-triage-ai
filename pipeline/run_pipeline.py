"""Upload training data, create/update the SageMaker pipeline and start an execution.

    python pipeline/run_pipeline.py                 # normal run
    python pipeline/run_pipeline.py --degrade       # gate-failure demo in the cloud
    python pipeline/run_pipeline.py --wait          # block until finished
"""
import argparse
import os
import sys

import boto3

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import settings  # noqa: E402
from pipeline.pipeline import get_pipeline  # noqa: E402


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--data", default="data/generated/incidents.csv")
    parser.add_argument("--degrade", action="store_true", help="train a bad model to show the gate failing")
    parser.add_argument("--min-macro-f1", type=float)
    parser.add_argument("--wait", action="store_true")
    parser.add_argument("--training-job", action="store_true",
                        help="train with a SageMaker Training job (needs CPU training quota); "
                             "default trains inside a Processing job")
    args = parser.parse_args()

    settings.require("SAGEMAKER_ROLE_ARN", "S3_BUCKET")
    data_key = f"{settings.S3_PREFIX}/data/incidents.csv"
    boto3.client("s3", region_name=settings.AWS_REGION).upload_file(args.data, settings.S3_BUCKET, data_key)
    print(f"Uploaded {args.data} -> s3://{settings.S3_BUCKET}/{data_key}")

    pipeline = get_pipeline(settings.AWS_REGION, settings.SAGEMAKER_ROLE_ARN, settings.S3_BUCKET,
                            settings.S3_PREFIX, settings.PIPELINE_NAME, settings.MODEL_PACKAGE_GROUP,
                            train_on_processing=not args.training_job)
    pipeline.upsert(role_arn=settings.SAGEMAKER_ROLE_ARN, tags=settings.TAGS)
    print(f"Pipeline '{settings.PIPELINE_NAME}' created/updated")

    params = {}
    if args.degrade:
        params["DegradeModel"] = "true"
    if args.min_macro_f1 is not None:
        params["MinMacroF1"] = args.min_macro_f1
    execution = pipeline.start(parameters=params)
    print("Started execution:", execution.arn)

    if args.wait:
        try:
            execution.wait(delay=30, max_attempts=120)
        finally:
            for step in execution.list_steps():
                print(f"  {step['StepName']:<16} {step['StepStatus']:<10} {step.get('FailureReason', '')}")


if __name__ == "__main__":
    main()
