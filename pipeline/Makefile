.PHONY: install fetch compute validate emit clean all test lint

PYTHON ?= uv run python
IMPACT ?= uv run impact

install:
	uv sync --extra dev

fetch:
	$(IMPACT) fetch

compute:
	$(IMPACT) compute

validate:
	$(IMPACT) validate

emit:
	mkdir -p ../dashboard/public
	cp out/data.json ../dashboard/public/data.json
	@echo "data.json copied to dashboard/public/"

all: fetch compute validate emit

test:
	uv run pytest -v

lint:
	uv run ruff check src/ tests/

clean:
	rm -rf out/data.json cache/github.db
