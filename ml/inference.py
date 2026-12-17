"""SageMaker SKLearn serving functions (model_fn / input_fn / predict_fn / output_fn).

Request : {"text": "..."} or {"instances": ["...", "..."]}
Response: {"model_version": "3", "predictions": [{"team": "DATABASE", "confidence": 0.93,
           "needs_human_review": false, "top3": [...]}]}

MODEL_VERSION is injected as an environment variable at deploy time, so every response proves
which registered model version is serving (used for deployment and rollback verification).
"""
import json
import os

import joblib
import numpy as np

LOW_CONFIDENCE = float(os.environ.get("LOW_CONFIDENCE_THRESHOLD", "0.5"))
MAX_TEXT_CHARS = 5000
MAX_BATCH = 32


def model_fn(model_dir):
    return joblib.load(os.path.join(model_dir, "model.joblib"))


def input_fn(request_body, content_type="application/json"):
    if content_type != "application/json":
        raise ValueError(f"Unsupported content type: {content_type}")
    body = json.loads(request_body)
    texts = body.get("instances") or ([body["text"]] if "text" in body else None)
    if not texts or not all(isinstance(t, str) and t.strip() for t in texts):
        raise ValueError("Body must contain non-empty 'text' or 'instances'")
    if len(texts) > MAX_BATCH:
        raise ValueError(f"At most {MAX_BATCH} instances per request")
    return [t[:MAX_TEXT_CHARS] for t in texts]


def predict_fn(texts, model):
    probs = model.predict_proba(texts)
    classes = model.classes_
    results = []
    for row in probs:
        order = np.argsort(row)[::-1]
        best = float(row[order[0]])
        results.append({
            "team": str(classes[order[0]]),
            "confidence": round(best, 4),
            "needs_human_review": best < LOW_CONFIDENCE,
            "top3": [{"team": str(classes[i]), "p": round(float(row[i]), 4)} for i in order[:3]],
        })
    return results


def output_fn(predictions, accept="application/json"):
    return json.dumps({"model_version": os.environ.get("MODEL_VERSION", "local"),
                       "predictions": predictions}), "application/json"
