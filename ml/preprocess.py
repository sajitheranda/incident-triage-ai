"""Preprocess step: build the text feature and create stratified train/validation/test splits.

Runs inside a SageMaker Processing job (default paths) or locally with --input-dir/--output-dir.
"""
import argparse
import glob
import os

import pandas as pd
from sklearn.model_selection import train_test_split

BASE = "/opt/ml/processing"


def build_text(df):
    return (df["title"].fillna("") + ". " + df["description"].fillna("")).str.strip()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--input-dir", default=f"{BASE}/input")
    parser.add_argument("--output-dir", default=f"{BASE}")
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()

    files = glob.glob(os.path.join(args.input_dir, "*.csv"))
    if not files:
        raise FileNotFoundError(f"No CSV files found in {args.input_dir}")
    df = pd.concat([pd.read_csv(f) for f in files], ignore_index=True)

    df = df.dropna(subset=["team"]).drop_duplicates(subset=["title", "description"])
    out = pd.DataFrame({"text": build_text(df), "label": df["team"].str.upper().str.strip()})
    out = out[out["text"].str.len() > 10]

    train, rest = train_test_split(out, test_size=0.30, stratify=out["label"], random_state=args.seed)
    val, test = train_test_split(rest, test_size=0.50, stratify=rest["label"], random_state=args.seed)

    for name, split in [("train", train), ("validation", val), ("test", test)]:
        d = os.path.join(args.output_dir, name)
        os.makedirs(d, exist_ok=True)
        split.to_csv(os.path.join(d, f"{name}.csv"), index=False)
        print(f"{name}: {len(split)} rows")


if __name__ == "__main__":
    main()
