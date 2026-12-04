PYTHON := .venv/bin/python

.PHONY: setup run check bench seed studio eval mock-hexagon mcp

setup:
	$(PYTHON) -m pip install -r requirements-dev.txt

run:
	$(PYTHON) -m flask --app app run --port 5002

check:
	$(PYTHON) -m ruff check .
	$(PYTHON) -m ruff format --check .
	$(PYTHON) -m pytest
	node --test test_dashboard.js test_assistant_page.js

bench:
	$(PYTHON) -m scripts.bench

seed:
	$(PYTHON) -m assistant.seed

studio:
	.venv/bin/langgraph dev

eval:
	$(PYTHON) -m scripts.eval_assistant

mock-hexagon:
	$(PYTHON) -m flask --app mock_hexagon.app run --host 127.0.0.1 --port 5003

mcp:
	@$(PYTHON) -m assistant.mcp_stdio

ONBOARDING_PYTHON ?= $(if $(wildcard $(PYTHON)),$(PYTHON),python3.14)
export ONBOARDING_TEST

.PHONY: eval-onboarding eval-onboarding-baselines verify-onboarding
eval-onboarding: eval-onboarding-baselines
	$(ONBOARDING_PYTHON) -m scripts.eval_onboarding agent $(if $(ONBOARDING_TEST),--test "$$ONBOARDING_TEST")

eval-onboarding-baselines:
	$(ONBOARDING_PYTHON) -m scripts.eval_onboarding run

verify-onboarding:
	$(ONBOARDING_PYTHON) -m scripts.eval_onboarding verify
