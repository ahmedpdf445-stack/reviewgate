### Ordering comparison at 20% of review capacity (same budget for all three)

| corpus | arrival order (FIFO) | v0.0.1 ordering | v0.1.0 ordering |
|---|---|---|---|
| A - tuning corpus (flask, requests, django) | 49 defects (24.8%) | 10 defects (5.0%) | 110 defects (55.0%) |
| B - held-out (httpx) | 16 defects (29.5%) | 4 defects (7.1%) | 35 defects (62.5%) |
| C - second validation (starlette) | 22 defects (30.1%) | 15 defects (20.5%) | 38 defects (52.0%) |
| D - untouched validation (click) | 23 defects (34.6%) | 16 defects (23.2%) | 41 defects (59.4%) |

### Before/after, review-line budget

| corpus | budget | FIFO caught | gate caught | lift | FIFO precision | gate precision |
|---|---|---|---|---|---|---|
| A - tuning corpus (flask, requests, django) | 10% | 29 (15.0%) | 110 (55.0%) | +40.0 pp | 48.7% | 82.7% |
| A - tuning corpus (flask, requests, django) | 20% | 48 (24.2%) | 110 (55.0%) | +30.8 pp | 47.0% | 76.9% |
| A - tuning corpus (flask, requests, django) | 30% | 68 (34.1%) | 110 (55.0%) | +20.9 pp | 46.5% | 71.9% |
| B - held-out (httpx) | 10% | 11 (20.0%) | 35 (62.5%) | +42.5 pp | 39.5% | 76.1% |
| B - held-out (httpx) | 20% | 16 (29.6%) | 35 (62.5%) | +32.9 pp | 36.6% | 72.9% |
| B - held-out (httpx) | 30% | 22 (39.9%) | 35 (62.5%) | +22.6 pp | 35.5% | 67.3% |
| C - second validation (starlette) | 10% | 14 (20.2%) | 44 (60.3%) | +40.0 pp | 47.4% | 74.6% |
| C - second validation (starlette) | 20% | 22 (30.4%) | 45 (61.6%) | +31.2 pp | 43.9% | 71.4% |
| C - second validation (starlette) | 30% | 29 (40.1%) | 43 (58.9%) | +18.8 pp | 42.2% | 67.2% |
| D - untouched validation (click) | 10% | 16 (23.9%) | 43 (62.3%) | +38.5 pp | 50.3% | 76.8% |
| D - untouched validation (click) | 20% | 23 (33.8%) | 43 (62.3%) | +28.5 pp | 45.4% | 69.3% |
| D - untouched validation (click) | 30% | 30 (43.8%) | 43 (62.3%) | +18.5 pp | 43.0% | 61.4% |

### Before/after, reviewer-minute budget

| corpus | budget | FIFO caught | gate caught | lift | FIFO precision | gate precision |
|---|---|---|---|---|---|---|
| A - tuning corpus (flask, requests, django) | 10% | 20 (10.2%) | 46 (23.0%) | +12.8 pp | 45.6% | 90.2% |
| A - tuning corpus (flask, requests, django) | 20% | 40 (20.2%) | 106 (53.0%) | +32.8 pp | 45.6% | 95.5% |
| A - tuning corpus (flask, requests, django) | 30% | 59 (29.8%) | 110 (55.0%) | +25.2 pp | 45.2% | 80.3% |
| B - held-out (httpx) | 10% | 5 (10.6%) | 14 (25.0%) | +14.4 pp | 32.7% | 77.8% |
| B - held-out (httpx) | 20% | 11 (20.8%) | 35 (62.5%) | +41.7 pp | 32.6% | 85.4% |
| B - held-out (httpx) | 30% | 17 (31.1%) | 35 (62.5%) | +31.5 pp | 32.6% | 68.6% |
| C - second validation (starlette) | 10% | 8 (11.0%) | 26 (35.6%) | +24.6 pp | 39.9% | 96.3% |
| C - second validation (starlette) | 20% | 15 (21.0%) | 38 (52.0%) | +31.1 pp | 38.9% | 79.2% |
| C - second validation (starlette) | 30% | 22 (30.7%) | 38 (52.0%) | +21.4 pp | 38.2% | 66.7% |
| D - untouched validation (click) | 10% | 7 (11.2%) | 36 (52.2%) | +41.0 pp | 38.4% | 97.3% |
| D - untouched validation (click) | 20% | 14 (21.2%) | 40 (58.0%) | +36.8 pp | 37.6% | 76.9% |
| D - untouched validation (click) | 30% | 21 (31.2%) | 40 (58.0%) | +26.8 pp | 37.2% | 67.8% |

### Detection by injected defect class (corpus A)

| defect class | injected | flagged at severity 4+ | blocked |
|---|---|---|---|
| hardcoded_secret | 27 | 27 | 27 |
| logic_inversion | 26 | 0 | 0 |
| silent_null | 26 | 0 | 0 |
| swallowed_error | 26 | 26 | 0 |
| test_weakening | 26 | 26 | 0 |
| missing_guard | 24 | 24 | 0 |
| debug_residue | 22 | 0 | 0 |
| boundary | 18 | 2 | 0 |
| sql_injection | 2 | 2 | 2 |
| tls_bypass | 2 | 2 | 2 |
| unpinned_dependency | 1 | 1 | 1 |
| **total** | **200** | **110** | **32** |

False blocks on real merged commits: **0 of 240** (corpus A), **1 of 120** (B), **0 of 120** (C).

Classifier throughput: 0.72 ms per diff mean, 2.04 ms p95, 1387 diffs/second (single core, corpus A).
At a realistic 5% defect rate, precision of the reviewed set: 5.2% (FIFO) vs 13.9% (gate).
