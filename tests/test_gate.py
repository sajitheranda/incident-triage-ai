"""Registration gate tests: the failure test required by the brief lives here."""
import numpy as np
from sklearn.dummy import DummyClassifier

from ml.evaluate import check_gate, evaluate_model
from ml.train import build_model


def test_good_model_passes_gate(splits):
    train, test = splits
    report = evaluate_model(build_model().fit(train["text"], train["label"]), test)
    assert report["gate"]["passed"], report["gate"]["reasons"]
    assert report["gate"]["passed_int"] == 1


def test_model_trained_on_shuffled_labels_is_rejected(splits):
    train, test = splits
    shuffled = np.random.default_rng(0).permutation(train["label"].values)
    report = evaluate_model(build_model().fit(train["text"], shuffled), test)
    assert not report["gate"]["passed"]
    assert report["gate"]["passed_int"] == 0
    assert any("macro_f1" in r for r in report["gate"]["reasons"])


def test_majority_class_model_is_rejected(splits):
    train, test = splits
    dummy = DummyClassifier(strategy="most_frequent").fit(train["text"], train["label"])
    report = evaluate_model(dummy, test)
    assert not report["gate"]["passed"]
    assert any("baseline" in r for r in report["gate"]["reasons"])


def test_one_weak_class_fails_gate_even_with_good_average():
    metrics = {"macro_f1": 0.90, "min_class_recall": 0.40, "baseline_macro_f1": 0.05,
               "per_class_recall": {"NETWORK": 0.98, "SECURITY": 0.40}}
    passed, reasons = check_gate(metrics, min_macro_f1=0.85, min_class_recall=0.70)
    assert not passed
    assert "SECURITY" in reasons[0]


def test_thresholds_are_configurable():
    metrics = {"macro_f1": 0.80, "min_class_recall": 0.75, "baseline_macro_f1": 0.05,
               "per_class_recall": {"A": 0.75}}
    assert not check_gate(metrics, 0.85, 0.70)[0]
    assert check_gate(metrics, 0.75, 0.70)[0]
