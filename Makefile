IMAGE ?= bond-engine
PY ?= python3

.PHONY: run run-local test test-docker bench

run:            ## build the container and price the sample data
	docker build --target runtime -t $(IMAGE) .
	docker run --rm --network none $(IMAGE)

run-local:      ## same without Docker (Python >= 3.11, no packages needed)
	PYTHONPATH=src $(PY) -m bond_engine price --input data/sample_bonds.json --output out/prices.json
	PYTHONPATH=src $(PY) -m bond_engine elasticity --input data/sample_demand.csv --output out/elasticity.json

test:           ## local tests (install requirements-dev.lock first)
	$(PY) -m pytest -q tests

test-docker:
	docker build --target test -t $(IMAGE)-test .
	docker run --rm --network none $(IMAGE)-test

bench:
	$(PY) benchmarks/run_benchmarks.py --out benchmarks/results.json
