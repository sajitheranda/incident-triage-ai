"""Training step: TF-IDF + Logistic Regression incident classifier.

Runs as a SageMaker SKLearn training job (reads SM_* env vars) or locally:
    python ml/train.py --train-dir artifacts/splits/train --model-dir artifacts/model

`--degrade true` deliberately trains a useless model (shuffled labels). It exists only to
demonstrate that the evaluation gate rejects a bad model.
"""
import argparse
import json
import os
import shutil
import tarfile

import joblib
import numpy as np
import pandas as pd
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import Pipeline


def build_model(c=4.0, max_features=20000):
    return Pipeline([
        ("tfidf", TfidfVectorizer(ngram_range=(1, 2), sublinear_tf=True, min_df=2,
                                  max_features=max_features, lowercase=True)),
        ("clf", LogisticRegression(C=c, max_iter=2000, class_weight="balanced")),
    ])


def str2bool(v):
    return str(v).lower() in ("1", "true", "yes")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--train-dir", default=os.environ.get("SM_CHANNEL_TRAIN", "artifacts/splits/train"))
    parser.add_argument("--model-dir", default=os.environ.get("SM_MODEL_DIR", "artifacts/model"))
    parser.add_argument("--c", type=float, default=4.0)
    parser.add_argument("--max-features", type=int, default=20000)
    parser.add_argument("--degrade", default="false")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--serving-code", default=os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                                               "inference.py"),
                        help="inference.py to bundle as code/ inside the model (no repack step needed)")
    parser.add_argument("--tar-output-dir", default=None,
                        help="also write model.tar.gz here (used when training runs as a Processing job)")
    args = parser.parse_args()

    df = pd.read_csv(os.path.join(args.train_dir, "train.csv"))
    y = df["label"].values
    if str2bool(args.degrade):
        print("WARNING: --degrade enabled, labels are shuffled (gate failure demo)")
        y = np.random.default_rng(args.seed).permutation(y)

    model = build_model(args.c, args.max_features)
    model.fit(df["text"], y)

    os.makedirs(args.model_dir, exist_ok=True)
    joblib.dump(model, os.path.join(args.model_dir, "model.joblib"))
    with open(os.path.join(args.model_dir, "model_info.json"), "w") as f:
        json.dump({"labels": sorted(set(y)), "c": args.c, "max_features": args.max_features,
                   "degraded": str2bool(args.degrade)}, f)
    if os.path.exists(args.serving_code):
        os.makedirs(os.path.join(args.model_dir, "code"), exist_ok=True)
        shutil.copy(args.serving_code, os.path.join(args.model_dir, "code", "inference.py"))
    print(f"Saved model to {args.model_dir}")

    if args.tar_output_dir:
        os.makedirs(args.tar_output_dir, exist_ok=True)
        tar_path = os.path.join(args.tar_output_dir, "model.tar.gz")
        with tarfile.open(tar_path, "w:gz") as tar:
            for name in os.listdir(args.model_dir):
                tar.add(os.path.join(args.model_dir, name), arcname=name)
        print(f"Packaged {tar_path}")


if __name__ == "__main__":
    main()
