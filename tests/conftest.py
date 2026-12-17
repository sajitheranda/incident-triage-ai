import os
import random
import sys

import pandas as pd
import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "data"))

import generate_synthetic as gen  # noqa: E402


@pytest.fixture(scope="session")
def splits():
    rng = random.Random(7)
    rows = [gen.make_row(i, rng, label_noise=0.03) for i in range(1500)]
    df = pd.DataFrame(rows)
    df["text"] = df["title"] + ". " + df["description"]
    df = df.rename(columns={"team": "label"})[["text", "label"]].sample(frac=1, random_state=1)
    cut = int(len(df) * 0.8)
    return df.iloc[:cut], df.iloc[cut:]
