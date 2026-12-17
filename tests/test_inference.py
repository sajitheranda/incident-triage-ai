import json

import pytest

from ml import inference
from ml.train import build_model


def test_serving_contract(splits, monkeypatch):
    train, _ = splits
    model = build_model().fit(train["text"], train["label"])
    monkeypatch.setenv("MODEL_VERSION", "7")
    texts = inference.input_fn(json.dumps({"text": "Deadlocks in MySQL billing during nightly batch"}))
    body, ctype = inference.output_fn(inference.predict_fn(texts, model))
    body = json.loads(body)
    assert ctype == "application/json"
    assert body["model_version"] == "7"
    pred = body["predictions"][0]
    assert pred["team"] == "DATABASE"
    assert 0 <= pred["confidence"] <= 1 and len(pred["top3"]) == 3


@pytest.mark.parametrize("payload", ['{}', '{"text": ""}', '{"instances": []}', '{"instances": [1, 2]}'])
def test_bad_requests_rejected(payload):
    with pytest.raises(ValueError):
        inference.input_fn(payload)


def test_wrong_content_type_rejected():
    with pytest.raises(ValueError):
        inference.input_fn("text", "text/plain")
