.PHONY: install up db dev test ingest eval fmt

install:
	uv sync

up:
	docker compose up --build

db:
	docker compose --profile db up -d db   # schema.sql is applied on first start

dev:
	uv run uvicorn app.main:app --reload --port 8000

test:
	uv run pytest -q

ingest:
	uv run --extra pdf --extra embeddings python -m app.rag.ingest

eval:
	uv run python -m evals.run_eval

fmt:
	uv run ruff format app tests evals
