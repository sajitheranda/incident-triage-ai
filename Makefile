PY ?= python

.PHONY: data train-local gate-demo test demo-local all-local

data:            ## generate the synthetic dataset
	$(PY) data/generate_synthetic.py --rows 3000 --out data/generated/incidents.csv

train-local: data ## preprocess -> train -> evaluate locally (same scripts as the SageMaker pipeline)
	$(PY) ml/preprocess.py --input-dir data/generated --output-dir artifacts/splits
	$(PY) ml/train.py --train-dir artifacts/splits/train --model-dir artifacts/model
	$(PY) ml/evaluate.py --model-dir artifacts/model --test-dir artifacts/splits/test --output-dir artifacts/evaluation

gate-demo: train-local ## local failure test: good model passes, bad model rejected
	$(PY) scripts/local_gate_check.py

test:            ## unit + workflow tests
	$(PY) -m pytest -q

demo-local: train-local ## run the full triage workflow locally with a mocked FM
	$(PY) -m app.cli --demo-file data/demo_incidents.jsonl

all-local: test gate-demo demo-local
