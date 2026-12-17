"""Local gate demonstration: a GOOD model passes the registration gate, a BAD model is rejected.

Uses exactly the same check_gate() as the SageMaker Evaluate step.

    python scripts/local_gate_check.py
"""
import os
import sys

import numpy as np
import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from ml.evaluate import evaluate_model  # noqa: E402
from ml.train import build_model  # noqa: E402

SPLITS = os.path.join(ROOT, "artifacts", "splits")


def main():
    train = pd.read_csv(os.path.join(SPLITS, "train", "train.csv"))
    test = pd.read_csv(os.path.join(SPLITS, "test", "test.csv"))

    candidates = {
        "good model (real labels)": train["label"].values,
        "bad model (shuffled labels)": np.random.default_rng(0).permutation(train["label"].values),
    }
    exit_code = 0
    for name, labels in candidates.items():
        model = build_model().fit(train["text"], labels)
        report = evaluate_model(model, test)
        m, g = report["metrics"], report["gate"]
        verdict = "REGISTER (PendingManualApproval)" if g["passed"] else "REJECTED - not registered"
        print(f"\n{name}\n  macro_f1={m['macro_f1']}  min_class_recall={m['min_class_recall']}  "
              f"baseline_f1={m['baseline_macro_f1']}\n  gate -> {verdict}")
        for r in g["reasons"]:
            print("   -", r)
        expected_pass = name.startswith("good")
        if g["passed"] != expected_pass:
            exit_code = 1
    sys.exit(exit_code)


if __name__ == "__main__":
    main()
