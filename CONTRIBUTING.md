# Contributing to BuildScope-AI

Create a focused branch from main. Use a clean Python environment and synthetic fixtures. Avoid committing local environments, API keys, private datasets or generated databases.

## Checks

Run python -m pytest -q, python evaluate.py and python evaluate_takeoff.py. Confirm that one F03 costs INR 3,510 and that a missing ID does not return unrelated dimensions. Check source citations, ambiguous IDs and blocked approvals.

## Pull request

Explain the user-visible change, reproduction steps and test results. Flag changes to data handling and external services. Identify the source and license of any reused code and preserve required notices. See [security reporting](SECURITY.md) for sensitive issues.
