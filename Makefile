.PHONY: install shapes data test lint fmt types check bench serve docker all

install:
	uv sync

shapes:
	uv run gen-shacl ontology/pharmacovigilance.yaml > ontology/generated_shapes.ttl

data:
	uv run python scripts/generate_cases.py -n 40

test:
	uv run pytest --cov=src/ontoloop --cov-report=term-missing

lint:
	uv run ruff check .

fmt:
	uv run ruff format .

types:
	uv run mypy

check: lint types test

bench:
	uv run python scripts/benchmark.py -n 20

serve:
	uv run uvicorn app.main:app --reload --port 8000

docker:
	docker build -t ontoloop .

all: install shapes data check
