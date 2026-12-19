# Contract and property checks: run before every commit. Any failing rule blocks the change.
check:
	python -m pytest -q

.PHONY: check
