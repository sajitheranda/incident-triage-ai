"""Command-line entry point for the triage workflow.

Local (no AWS):
    python -m app.cli --text "VPN drops every few minutes in Kandy"
    python -m app.cli --demo-file data/demo_incidents.jsonl
    python -m app.cli --text "..." --mock-fm timeout          # failure-handling demo
AWS:
    python -m app.cli --ml endpoint --fm bedrock --text "..."
"""
import argparse
import json
import logging
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import settings  # noqa: E402
from app.fm_client import BedrockFMClient, MockFMClient  # noqa: E402
from app.ml_client import LocalModelClient, SageMakerEndpointClient  # noqa: E402
from app.triage import TriageService  # noqa: E402


def build_service(ml_mode, fm_mode, mock_behaviour, bad_model_id=False):
    ml = (SageMakerEndpointClient(settings.ENDPOINT_NAME, settings.AWS_REGION) if ml_mode == "endpoint"
          else LocalModelClient())
    if fm_mode == "bedrock":
        model_id = "invalid.model-id-for-failure-demo" if bad_model_id else settings.BEDROCK_MODEL_ID
        fm = BedrockFMClient(model_id, settings.AWS_REGION, settings.BEDROCK_GUARDRAIL_ID,
                             settings.BEDROCK_GUARDRAIL_VERSION, settings.FM_TIMEOUT_SECONDS)
    else:
        fm = MockFMClient(mock_behaviour)
    return TriageService(ml, fm)


def main():
    parser = argparse.ArgumentParser()
    src = parser.add_mutually_exclusive_group(required=True)
    src.add_argument("--text")
    src.add_argument("--demo-file")
    parser.add_argument("--ml", choices=["local", "endpoint"], default="local")
    parser.add_argument("--fm", choices=["mock", "bedrock"], default="mock")
    parser.add_argument("--mock-fm", default="ok",
                        choices=["ok", "invalid_json", "bad_schema", "unsafe", "pii_leak", "timeout", "guardrail"])
    parser.add_argument("--simulate-bedrock-outage", action="store_true",
                        help="use an invalid Bedrock model id to demonstrate dependency failure handling")
    args = parser.parse_args()
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(name)s: %(message)s")

    service = build_service(args.ml, args.fm, args.mock_fm, args.simulate_bedrock_outage)
    if args.text:
        cases = [{"case": "cli", "text": args.text}]
    else:
        with open(args.demo_file) as f:
            cases = [json.loads(line) for line in f if line.strip()]

    for case in cases:
        print(f"\n===== case: {case['case']} =====")
        print(json.dumps(service.process(case["text"]), indent=2))


if __name__ == "__main__":
    main()
