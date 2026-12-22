Rounds: 13; Kubernetes v1.35.1; tfdrift tfdrift, version 0.5.6

| Method | Alerts | TP | FP | FN | Precision | Recall | F1 | NR | HDR | Time (s) |
|---|---|---|---|---|---|---|---|---|---|---|
| B1 Plain terraform plan -refresh-only | 260 | 208 | 52 | 0 | 0.800 | 1.000 | 0.889 | 0.00 | 0.00 | 4.5 +/- 2.1 |
| B2-norule tfdrift, no ignore rule | 260 | 208 | 52 | 0 | 0.800 | 1.000 | 0.889 | 0.00 | 0.00 | 6.5 +/- 2.2 |
| B2 tfdrift + replicas ignore rule (spec) | 63 | 63 | 0 | 145 | 1.000 | 0.303 | 0.465 | 0.76 | 0.70 | 7.3 +/- 2.3 |
| B3 DriftOwn, no identity check | 156 | 156 | 0 | 52 | 1.000 | 0.750 | 0.857 | 0.40 | 0.25 | 11.0 +/- 5.1 |
| B4 DriftOwn (full) | 208 | 208 | 0 | 0 | 1.000 | 1.000 | 1.000 | 0.20 | 0.00 | 10.5 +/- 3.5 |
| B5 ignore_changes on replicas (Terraform only) | 78 | 78 | 0 | 130 | 1.000 | 0.375 | 0.545 | 0.70 | 0.62 | 4.5 +/- 2.1 |
| B6 ignore_changes + DriftOwn guard | 234 | 208 | 26 | 0 | 0.889 | 1.000 | 0.941 | 0.10 | 0.00 | 8.9 +/- 3.4 |

Correct rate per scenario (real drift: alerted; expected drift S1 and S7: not alerted):

| Method | S1 HPA | S10 RoleBinding edit | S2 person edit | S3 kubectl scale | S4 fake name | S5 fake name + impersonation | S6 HPA then person | S7 person then HPA | S8 scale to 0 | S9 NetworkPolicy edit |
|---|---|---|---|---|---|---|---|---|---|---|
| B1 | 0.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 0.00 | 1.00 | 1.00 |
| B2-norule | 0.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 0.00 | 1.00 | 1.00 |
| B2 | 1.00 | 1.00 | 0.42 | 0.00 | 0.00 | 0.00 | 0.00 | 1.00 | 0.00 | 1.00 |
| B3 | 1.00 | 1.00 | 1.00 | 1.00 | 0.00 | 0.00 | 1.00 | 1.00 | 1.00 | 1.00 |
| B4 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 |
| B5 | 1.00 | 1.00 | 1.00 | 0.00 | 0.00 | 0.00 | 0.00 | 1.00 | 0.00 | 1.00 |
| B6 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 0.00 | 1.00 | 1.00 |

Resource use per scan (CPU time of the whole step; peak resident memory of the step's processes):

| Method | CPU time (s) | Peak memory, mean (MB) | Peak memory, max (MB) |
|---|---|---|---|
| B1 | 3.59 | 156 | 166 |
| B2-norule | 6.49 | 220 | 230 |
| B2 | 6.79 | 218 | 236 |
| B3 | 8.87 | 156 | 166 |
| B4 | 9.23 | 156 | 166 |
| B5 | 3.59 | 156 | 166 |
| B6 | 7.64 | 156 | 166 |

Security: share of security changes (S9 NetworkPolicy, S10 RoleBinding) that raised an alert, and whether DriftOwn gave the expected severity (S9 HIGH, S10 CRITICAL):

| Method | Security recall | Severity as expected | Alerts by severity |
|---|---|---|---|
| B1 | 1.000 | n/a | n/a |
| B2-norule | 1.000 | n/a | n/a |
| B2 | 1.000 | n/a | n/a |
| B3 | 1.000 | 1.000 | CRITICAL 26, HIGH 31, LOW 11, MEDIUM 88 |
| B4 | 1.000 | 1.000 | CRITICAL 26, HIGH 31, LOW 11, MEDIUM 140 |
| B5 | 1.000 | n/a | n/a |
| B6 | 1.000 | n/a | n/a |

Consistency: F1 of each round on its own (mean, standard deviation, worst round):

| Method | Mean | SD | Min |
|---|---|---|---|
| B1 | 0.889 | 0.000 | 0.889 |
| B2-norule | 0.889 | 0.000 | 0.889 |
| B2 | 0.463 | 0.049 | 0.400 |
| B3 | 0.857 | 0.000 | 0.857 |
| B4 | 1.000 | 0.000 | 1.000 |
| B5 | 0.545 | 0.000 | 0.545 |
| B6 | 0.941 | 0.000 | 0.941 |
