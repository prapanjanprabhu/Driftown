Rounds: 13; Kubernetes v1.35.1; tfdrift tfdrift, version 0.5.6

| Method | Alerts | TP | FP | FN | Precision | Recall | F1 | NR | HDR | Time (s) |
|---|---|---|---|---|---|---|---|---|---|---|
| B1 Plain terraform plan -refresh-only | 182 | 130 | 52 | 0 | 0.714 | 1.000 | 0.833 | 0.00 | 0.00 | 2.7 +/- 0.8 |
| B2-norule tfdrift, no ignore rule | 182 | 130 | 52 | 0 | 0.714 | 1.000 | 0.833 | 0.00 | 0.00 | 18.6 +/- 50.0 |
| B2 tfdrift + replicas ignore rule (spec) | 11 | 11 | 0 | 119 | 1.000 | 0.085 | 0.156 | 0.94 | 0.92 | 5.5 +/- 3.2 |
| B3 DriftOwn, no identity check | 78 | 78 | 0 | 52 | 1.000 | 0.600 | 0.750 | 0.57 | 0.40 | 5.3 +/- 1.5 |
| B4 DriftOwn (full) | 130 | 130 | 0 | 0 | 1.000 | 1.000 | 1.000 | 0.29 | 0.00 | 5.5 +/- 1.2 |
| B5 ignore_changes on replicas (Terraform only) | 26 | 26 | 0 | 104 | 1.000 | 0.200 | 0.333 | 0.86 | 0.80 | 2.7 +/- 0.8 |
| B6 ignore_changes + DriftOwn guard | 156 | 130 | 26 | 0 | 0.833 | 1.000 | 0.909 | 0.14 | 0.00 | 5.8 +/- 2.2 |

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

Consistency: F1 of each round on its own (mean, standard deviation, worst round):

| Method | Mean | SD | Min |
|---|---|---|---|
| B1 | 0.833 | 0.000 | 0.833 |
| B2-norule | 0.833 | 0.000 | 0.833 |
| B2 | 0.215 | 0.063 | 0.182 |
| B3 | 0.750 | 0.000 | 0.750 |
| B4 | 1.000 | 0.000 | 1.000 |
| B5 | 0.333 | 0.000 | 0.333 |
| B6 | 0.909 | 0.000 | 0.909 |
