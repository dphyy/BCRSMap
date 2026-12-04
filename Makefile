.PHONY: install browsers build run check
install:
	uv sync --locked
	npm --prefix web ci
browsers:
	PLAYWRIGHT_BROWSERS_PATH="$(CURDIR)/data/local/browsers" uv run playwright install chromium
build:
	npm --prefix web run build
run: build
	uv run uvicorn bcrsmap.main:app --app-dir backend --host 127.0.0.1 --port 8765 --no-access-log
check:
	uv run ruff check backend
	uv run ruff format --check backend
	uv run pytest
	npm --prefix web run lint
	npm --prefix web run format:check
	npm --prefix web run build
