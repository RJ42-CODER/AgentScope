# tests — Mock support agents and test suite (Owner: Shubham)

Run from the repository root after installing `backend/requirements.txt`.

```bash
python -m unittest discover -s tests -v
python tests/mock_agent.py
python -m tests.run_demo_scenarios --case GLD-007
```

- `golden_dataset.json` contains 22 canonical traces covering valid outcomes, false claims, incomplete actions, role and tone problems, missing evidence, and efficiency warnings. Each trace records the expected overall verdict and all four pillar verdicts in its metadata.
- `import_samples/` contains five synthetic files used to check alias mapping, CSV import, markup and quoted text, and untrusted log text.
- `test_agent_cases.py` runs offline, checks the verdicts through the real adapter and engine, and uses a temporary SQLite database to verify storage. The four expected failures document open evaluator cases. When a case is fixed, remove its expected-failure marker so it becomes a regression check.
- [Review findings](REVIEW.md) record the original browser and API observations.

The demo runner and test suite use the same verdict comparison. A mismatch reports the case ID and each differing field with its expected and actual values. Missing evidence and the presence of a suggested human check are compared alongside the four pillars.
