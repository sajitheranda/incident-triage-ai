"""Clients for the custom ML model.

SageMakerEndpointClient calls the deployed endpoint through boto3, so every request is signed
with AWS SigV4 using the caller's IAM credentials (authenticated inference). Unsigned requests
are rejected by AWS (see scripts/unauthenticated_call.py).
"""
import json
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class MLUnavailable(Exception):
    pass


class SageMakerEndpointClient:
    def __init__(self, endpoint_name, region, client=None):
        import boto3
        from botocore.config import Config

        self.endpoint_name = endpoint_name
        self.client = client or boto3.client(
            "sagemaker-runtime", region_name=region,
            config=Config(connect_timeout=3, read_timeout=15, retries={"max_attempts": 2, "mode": "standard"}))

    def classify(self, text):
        try:
            resp = self.client.invoke_endpoint(EndpointName=self.endpoint_name, ContentType="application/json",
                                               Accept="application/json", Body=json.dumps({"text": text}))
            body = json.loads(resp["Body"].read())
        except Exception as exc:
            raise MLUnavailable(f"{type(exc).__name__}: {exc}") from exc
        return {"model_version": body["model_version"], **body["predictions"][0]}


class LocalModelClient:
    """Loads artifacts/model/model.joblib and reuses the exact serving code from ml/inference.py."""

    def __init__(self, model_dir=os.path.join(ROOT, "artifacts", "model")):
        from ml import inference

        self.inference = inference
        try:
            self.model = inference.model_fn(model_dir)
        except FileNotFoundError as exc:
            raise MLUnavailable("local model not found: run `make train-local` first") from exc

    def classify(self, text):
        texts = self.inference.input_fn(json.dumps({"text": text}))
        body, _ = self.inference.output_fn(self.inference.predict_fn(texts, self.model))
        body = json.loads(body)
        return {"model_version": body["model_version"], **body["predictions"][0]}
