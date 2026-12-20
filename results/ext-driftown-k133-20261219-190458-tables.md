Rounds: 13; Kubernetes v1.33.1; tfdrift tfdrift, version 0.5.6

| Method | Alerts | TP | FP | FN | Precision | Recall | F1 | NR | HDR | Time (s) |
|---|---|---|---|---|---|---|---|---|---|---|
| B1 Plain terraform plan -refresh-only | 182 | 130 | 52 | 0 | 0.714 | 1.000 | 0.833 | 0.00 | 0.00 | 2.8 +/- 0.6 |
| B2-norule tfdrift, no ignore rule | 182 | 130 | 52 | 0 | 0.714 | 1.000 | 0.833 | 0.00 | 0.00 | 4.9 +/- 0.9 |
| B2 tfdrift + replicas ignore rule (spec) | 11 | 11 | 0 | 119 | 1.000 | 0.085 | 0.156 | 0.94 | 0.92 | 5.2 +/- 1.3 |
| B3 DriftOwn, no identity check | 78 | 78 | 0 | 52 | 1.000 | 0.600 | 0.750 | 0.57 | 0.40 | 6.9 +/- 3.2 |
| B4 DriftOwn (full) | 130 | 130 | 0 | 0 | 1.000 | 1.000 | 1.000 | 0.29 | 0.00 | 6.9 +/- 1.3 |
| B5 ignore_changes on replicas (Terraform only) | 26 | 26 | 0 | 104 | 1.000 | 0.200 | 0.333 | 0.86 | 0.80 | 2.8 +/- 0.6 |
| B6 ignore_changes + DriftOwn guard | 156 | 130 | 26 | 0 | 0.833 | 1.000 | 0.909 | 0.14 | 0.00 | 5.9 +/- 1.0 |

Correct rate per scenario (real drift: alerted; expected drift S1 and S7: not alerted):

| Method | S1 HPA | S2 person edit | S3 kubectl scale | S4 fake name | S5 fake name + impersonation | S6 HPA then person | S7 person then HPA |
|---|---|---|---|---|---|---|---|
| B1 | 0.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 0.00 |
| B2-norule | 0.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 0.00 |
| B2 | 1.00 | 0.42 | 0.00 | 0.00 | 0.00 | 0.00 | 1.00 |
| B3 | 1.00 | 1.00 | 1.00 | 0.00 | 0.00 | 1.00 | 1.00 |
| B4 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 |
| B5 | 1.00 | 1.00 | 0.00 | 0.00 | 0.00 | 0.00 | 1.00 |
| B6 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 0.00 |
