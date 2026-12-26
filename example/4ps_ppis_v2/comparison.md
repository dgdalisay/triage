# Version 1 vs version 2

Version 1: datamart-shaped tables, dropout inferred from grants stopping.
Version 2: PPIS-shaped tables, dropout from the client status history.

## How good is the label?

Checked against what really happened in the simulation, on the test dates.

| | Version 1 | Version 2 |
|---|---|---|
| Household-dates scored | 103,414 | 99,061 |
| Test dates | 10 | 10 |
| Labelled dropout rate | 3.2% | 3.1% |
| True dropout rate (exit in the 6-month window) | 3.3% | 3.9% |
| Labelled dropouts that truly dropped out in the window | 78.1% | 84.6% |
| ... within 3 months of the window | 83.9% | 98.0% |
| True dropouts in the window that the label marks | 74.1% | 67.4% |

## How good are the models?

Average over the test dates. *As scored* uses each version's own label; *true* uses what really happened (exit within 3 months of the window).

| Model | Precision top 10%, v1 | v2 | True precision top 10%, v1 | v2 | Recall top 10%, v1 | v2 | AUC, v1 | v2 |
|---|---|---|---|---|---|---|---|---|
| Baseline: one warning sign | 0.044 | 0.042 | 0.098 | 0.077 | 0.138 | 0.136 | 0.533 | 0.527 |
| Baseline: two warning signs | 0.058 | 0.074 | 0.140 | 0.127 | 0.182 | 0.239 | 0.562 | 0.615 |
| Decision tree | 0.089 | 0.125 | 0.157 | 0.210 | 0.285 | 0.405 | 0.767 | 0.731 |
| Logistic regression | 0.096 | 0.137 | 0.179 | 0.227 | 0.305 | 0.441 | 0.780 | 0.764 |
| Random forest | 0.100 | 0.135 | 0.181 | 0.229 | 0.319 | 0.436 | 0.785 | 0.765 |
