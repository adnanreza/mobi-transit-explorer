# Mobi Transit Explorer — release / CI quality gates.
# These targets require the DuckDB warehouse and data-raw/ to be present.
# They are NOT run by `npm test` or `pytest` — invoke deliberately before
# committing regenerated artifacts or cutting a release.

PYTHON := .venv/bin/python

# Check that every committed generated artifact (src/data/generated/*.json,
# docs/data-quality-report.md, docs/data/equity-catchments.json) matches a
# fresh pipeline run. Exits 0 if everything is in sync; exits 1 and lists
# drifted files otherwise. Run after any SQL or pipeline change to confirm
# artifacts have been regenerated.
check-artifacts:
	$(PYTHON) pipeline/check_freshness.py

.PHONY: check-artifacts
