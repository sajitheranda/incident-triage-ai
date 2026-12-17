"""List model versions in the registry, and approve or reject one.

    python scripts/approve_model.py --list
    python scripts/approve_model.py --version 2 --approve --note "macro_f1 0.93, reviewed by Sajith"
    python scripts/approve_model.py --version 3 --reject  --note "rollback: v3 misroutes SECURITY"

Approving fires an EventBridge event that triggers the deployment pipeline.
(The same can be done by clicking in the SageMaker Studio / console Model Registry UI.)
"""
import argparse
import os
import sys

import boto3

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import settings  # noqa: E402


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--list", action="store_true")
    parser.add_argument("--version", type=int)
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--approve", action="store_true")
    group.add_argument("--reject", action="store_true")
    parser.add_argument("--note", default="")
    args = parser.parse_args()

    sm = boto3.client("sagemaker", region_name=settings.AWS_REGION)
    packages = sm.list_model_packages(ModelPackageGroupName=settings.MODEL_PACKAGE_GROUP,
                                      SortBy="CreationTime", SortOrder="Descending")["ModelPackageSummaryList"]

    if args.list or args.version is None:
        print(f"{'VERSION':<8} {'STATUS':<24} CREATED")
        for p in packages:
            print(f"{p['ModelPackageVersion']:<8} {p['ModelApprovalStatus']:<24} {p['CreationTime']:%Y-%m-%d %H:%M}")
        return

    pkg = next((p for p in packages if p["ModelPackageVersion"] == args.version), None)
    if not pkg:
        raise SystemExit(f"Version {args.version} not found")
    if not (args.approve or args.reject):
        raise SystemExit("Pass --approve or --reject")
    status = "Approved" if args.approve else "Rejected"
    sm.update_model_package(ModelPackageArn=pkg["ModelPackageArn"], ModelApprovalStatus=status,
                            ApprovalDescription=args.note or status)
    print(f"Version {args.version} -> {status}")


if __name__ == "__main__":
    main()
