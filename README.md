# dep-risk-radar

[![Python 3.8+](https://img.shields.io/badge/python-3.8%2B-blue.svg)](https://www.python.org/)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![Zero Dependencies](https://img.shields.io/badge/dependencies-zero-brightgreen.svg)]()

> **Spot abandoned dependencies before they become your problem.** Queries the free public PyPI and npm registries to compute a quantitative abandonment-risk score for every package in your project. Zero dependencies. No API keys.

Supply chain attacks and abandonware cost teams hours of unplanned upgrades. `dep-risk-radar` gives every dependency a **risk score (0–100)** based on release cadence, staleness, yanked versions, and deprecation flags — so you can prioritise proactively, not reactively.

```
$ python dep_risk_radar.py --pypi requests flask numpy

  ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
  ⚡ dep-risk-radar — Dependency Abandonment Report
  ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

  Package                          Eco   Version      Last Release   Stale    Score  Risk
  ──────────────────────────────── ───── ──────────── ───────────── ──────  ──────  ────────
  numpy                            pypi  2.2.6        2025-04-19      34d     12.3  LOW
  requests                         pypi  2.32.3       2024-05-29     359d     19.1  LOW
  flask                            pypi  3.1.1        2025-03-08      76d      8.4  LOW

  ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
  3 LOW | 3 packages scanned
  ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
```

---

## Risk Levels

| Score  | Level        | Meaning |
|--------|-------------|---------|
| 0–19   | 🟢 LOW      | Actively maintained, healthy release cadence |
| 20–44  | 🟡 MEDIUM   | Slowing activity, worth watching |
| 45–69  | 🔴 HIGH     | Stale or sparse — plan an upgrade |
| 70–100 | 🟣 CRITICAL | Likely abandoned or explicitly deprecated |

---

## Install

```bash
git clone https://github.com/sushii15/dep-risk-radar.git
cd dep-risk-radar
# No pip install needed — pure stdlib
```

**Requirements:** Python 3.8+ with internet access (uses PyPI/npm public APIs).

---

## Usage

```bash
# Scan individual packages
python dep_risk_radar.py --pypi requests flask django
python dep_risk_radar.py --npm react lodash webpack

# Scan from a requirements.txt
python dep_risk_radar.py --requirements requirements.txt

# Scan from package.json (deps + devDeps)
python dep_risk_radar.py --package-json package.json

# Auto-detect (looks for requirements.txt and package.json in cwd)
python dep_risk_radar.py

# Output JSON for CI pipelines
python dep_risk_radar.py --pypi flask --json
```

### CI / Pre-commit

```bash
# Fail build if any package is CRITICAL
python dep_risk_radar.py --requirements requirements.txt --json \
  | python -c "import json,sys; data=json.load(sys.stdin); \
    sys.exit(1 if any(r.get('risk_level')=='CRITICAL' for r in data) else 0)"
```

---

## How the score is computed

**PyPI score** (0–100):

| Factor | Weight | Description |
|--------|--------|-------------|
| Staleness | 50% | Days since last release ÷ 3.65 (365 d = 100) |
| Release count | 20% | Fewer lifetime releases = higher risk |
| Yanked versions | 10% | Each yanked file adds penalty |
| Missing homepage | 10% | No project URL is a red flag |
| Missing docs | 10% | No docs URL is a mild warning |

**npm score** uses similar factors plus a large penalty for the `deprecated` field.

---

## Contributing

1. Fork and create a feature branch.
2. Add or update tests in `test_dep_risk_radar.py` — all 29 must stay green.
3. Run `python test_dep_risk_radar.py` to verify.
4. Open a PR with a clear description of the change.

---

## License

MIT © 2024 sushii15

Permission is hereby granted, free of charge, to any person obtaining a copy of this software and associated documentation files (the "Software"), to deal in the Software without restriction, including without limitation the rights to use, copy, modify, merge, publish, distribute, sublicense, and/or sell copies of the Software, and to permit persons to whom the Software is furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR IMPLIED.
