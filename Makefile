# claude-verified-agent — 1-command demo, tests, gates.
# Portable: uses python3 (override with `make ... PYTHON=/path/to/python`).

PYTHON ?= python3

.PHONY: demo banking-demo demo-wd gates-wd test eval gates pillars all clean help

pillars: ## Install the optional pillar packages
	$(PYTHON) -m pip install -e ".[pillars]" || echo "pillars unavailable offline, using stdlib fallback"

demo: ## Run the main offline demo
	$(PYTHON) demo/demo.py

banking-demo: ## Run the banking compliance demo
	$(PYTHON) examples/banking-compliance/demo_banking.py

demo-wd: ## Run the demo through the watchdog
	$(PYTHON) scripts/run_watchdog.py --target demo --json

gates-wd: ## Run the evaluation gates through the watchdog
	$(PYTHON) scripts/run_watchdog.py --target gates --json

test: ## Run the pytest suite
	$(PYTHON) -m pytest -v

eval: gates ## Run the evaluation gates

gates: ## Run the evaluation suites
	@for suite in evals/non_regression.json evals/schema.json evals/tripwires.json evals/banking_compliance.json; do \
		if $(PYTHON) -c "import llm_eval" 2>/dev/null && command -v llm-eval >/dev/null 2>&1; then \
			echo "== llm-eval run $$suite"; \
			llm-eval run "$$suite" --report report.md --json report.json || exit $$?; \
		else \
			echo "== fallback gate $$suite (llm-eval-ci not installed)"; \
			$(PYTHON) -m verified_agent.gates run "$$suite" || exit $$?; \
		fi; \
	done

all: test gates demo ## Run the tests, evaluation gates, and demo

clean: ## Remove generated reports and caches
	rm -rf report.md report.json src/*.egg-info .pytest_cache tests/__pycache__ src/verified_agent/__pycache__ demo/__pycache__ examples/banking-compliance/__pycache__
	find examples -name "__pycache__" -type d -prune -exec rm -rf {} + 2>/dev/null; true
	find . -name "__pycache__" -type d -prune -exec rm -rf {} + 2>/dev/null; true

help: ## List the available targets
	@awk -F ':[^#]*## ' '/^[a-z-]+:[^#]*## / { printf "  %-14s %s\n", $$1, $$2 }' $(MAKEFILE_LIST)
