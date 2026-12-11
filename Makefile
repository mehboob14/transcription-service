.PHONY: check lint test audit secrets

# Same commands CI runs (trivy image scan runs in CI only).
check: lint test audit secrets

lint:
	ruff check .

test:
	pytest

audit:
	pip-audit -r requirements.lock --require-hashes

secrets:
	gitleaks detect --no-banner --redact
