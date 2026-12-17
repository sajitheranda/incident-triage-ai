"""Evaluation step + registration gate.

Computes metrics on the held-out test split and decides whether the model may be registered.
Writes evaluation.json, which the SageMaker pipeline ConditionStep reads (gate.passed_int).

Gate criteria (justified in docs/technical-decision-note.md):
  * macro-F1 >= min_macro_f1               -> overall routing quality, not biased to large teams
  * every class recall >= min_class_recall -> no team (e.g. SECURITY) is silently starved
  * macro-F1 beats the majority-class baseline by >= 0.20 -> the model actually learned something

This file is self-contained so it can run inside a SageMaker Processing container.
"""
import argparse
import json
import os
import tarfile

import joblib
import pandas as pd
from sklearn.metrics import accuracy_score, f1_score, recall_score

BASE = "/opt/ml/processing"
DEFAULT_MIN_MACRO_F1 = 0.85
DEFAULT_MIN_CLASS_RECALL = 0.70
MIN_GAIN_OVER_BASELINE = 0.20


def compute_metrics(y_true, y_pred):
    labels = sorted(set(y_true))
    recalls = recall_score(y_true, y_pred, labels=labels, average=None, zero_division=0)
    majority = pd.Series(y_true).value_counts().idxmax()
    baseline_f1 = f1_score(y_true, [majority] * len(y_true), average="macro", zero_division=0)
    return {
        "accuracy": round(float(accuracy_score(y_true, y_pred)), 4),
        "macro_f1": round(float(f1_score(y_true, y_pred, average="macro", zero_division=0)), 4),
        "min_class_recall": round(float(min(recalls)), 4),
        "per_class_recall": {l: round(float(r), 4) for l, r in zip(labels, recalls)},
        "baseline_macro_f1": round(float(baseline_f1), 4),
        "n_test": int(len(y_true)),
    }


def check_gate(metrics, min_macro_f1=DEFAULT_MIN_MACRO_F1, min_class_recall=DEFAULT_MIN_CLASS_RECALL):
    """Return (passed, reasons). Reasons list every failed criterion."""
    reasons = []
    if metrics["macro_f1"] < min_macro_f1:
        reasons.append(f"macro_f1 {metrics['macro_f1']} < {min_macro_f1}")
    if metrics["min_class_recall"] < min_class_recall:
        weak = [l for l, r in metrics["per_class_recall"].items() if r < min_class_recall]
        reasons.append(f"class recall < {min_class_recall} for {weak}")
    if metrics["macro_f1"] - metrics["baseline_macro_f1"] < MIN_GAIN_OVER_BASELINE:
        reasons.append("model does not beat majority-class baseline by required margin")
    return len(reasons) == 0, reasons


def evaluate_model(model, test_df, min_macro_f1=DEFAULT_MIN_MACRO_F1,
                   min_class_recall=DEFAULT_MIN_CLASS_RECALL):
    y_pred = model.predict(test_df["text"])
    metrics = compute_metrics(list(test_df["label"]), list(y_pred))
    passed, reasons = check_gate(metrics, min_macro_f1, min_class_recall)
    return {
        "metrics": metrics,
        "gate": {
            "passed": passed,
            "passed_int": 1 if passed else 0,
            "reasons": reasons,
            "criteria": {"min_macro_f1": min_macro_f1, "min_class_recall": min_class_recall,
                         "min_gain_over_baseline": MIN_GAIN_OVER_BASELINE},
        },
        # Shown in the SageMaker Model Registry "model quality" tab
        "multiclass_classification_metrics": {
            "accuracy": {"value": metrics["accuracy"]},
            "macro_f1": {"value": metrics["macro_f1"]},
        },
    }


def load_model(model_dir):
    tar_path = os.path.join(model_dir, "model.tar.gz")
    if os.path.exists(tar_path):
        with tarfile.open(tar_path) as tar:
            tar.extractall(model_dir)
    return joblib.load(os.path.join(model_dir, "model.joblib"))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--model-dir", default=f"{BASE}/model")
    parser.add_argument("--test-dir", default=f"{BASE}/test")
    parser.add_argument("--output-dir", default=f"{BASE}/evaluation")
    parser.add_argument("--min-macro-f1", type=float, default=DEFAULT_MIN_MACRO_F1)
    parser.add_argument("--min-class-recall", type=float, default=DEFAULT_MIN_CLASS_RECALL)
    args = parser.parse_args()

    model = load_model(args.model_dir)
    test_df = pd.read_csv(os.path.join(args.test_dir, "test.csv"))
    report = evaluate_model(model, test_df, args.min_macro_f1, args.min_class_recall)

    os.makedirs(args.output_dir, exist_ok=True)
    with open(os.path.join(args.output_dir, "evaluation.json"), "w") as f:
        json.dump(report, f, indent=2)
    print(json.dumps(report, indent=2))
    print("GATE:", "PASSED" if report["gate"]["passed"] else "FAILED -> " + "; ".join(report["gate"]["reasons"]))


if __name__ == "__main__":
    main()
