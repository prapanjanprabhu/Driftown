# DriftOwn

**Ownership-aware drift detection for Terraform and Kubernetes.**
*Ignore the noise. Catch the real drift.*

Terraform reports every difference between your code and the live cluster. Many of those
differences are normal: an autoscaler changed `replicas`. Some are not: a person ran
`kubectl scale`. A plain plan shows both the same way.

DriftOwn asks one extra question for each drifted field: **who changed it, and were they
allowed to?** It reads field ownership from Kubernetes, checks the real identity in the API
audit log, and sorts each drift into `EXPECTED`, `REAL` or `NEEDS_REVIEW`.
Everything it does is read-only.

> Final-year project, Ramco Institute of Technology (Anna University, AD3811).
> Base paper: R. Shrestha and A. A. N. Ali, *Configuration Management in Kubernetes Environments: A GitOps
> Approach*, IEEE/ACM UCC 2024, pp. 497-502, doi 10.1109/UCC63386.2024.00077. Their future work asks for a wider
> range of scenarios and more metrics (reliability, consistency, resource use, security). This project
> addresses those two points for Terraform-managed Kubernetes drift: ten scenarios (S1-S10) and added metrics.
> tfdrift (arXiv:2608.18173, Apache-2.0) is used only as a baseline; no tfdrift code is included.
> The IEEE-style paper is built by `paper/build_paper.js` from the result files.

## How it works

```
terraform plan -refresh-only           1 Drift Reader   one item per changed field
        |                                                 (spec[0].replicas -> f:spec, f:replicas)
kubectl get -o json --show-managed-fields
        |                              2 Owner Finder    which manager owns that field
kubectl logs kube-apiserver  (audit)
        |                              3 Identity Check  the authenticated user of that write
approved-owners.yaml
        |                              4 Classifier      EXPECTED / REAL / NEEDS_REVIEW (+ severity)
        v
.driftown/rules.json                   5 Rule Generator  proposes ignore_changes after k clean runs
                                       6 Guard           keeps watching what a rule hides
```

**Why step 3 exists.** The manager name in `managedFields` is chosen by the client.
`kubectl patch ... --field-manager=kube-controller-manager` produces an entry that is identical to the real
autoscaler's. The audit log records the user the API server authenticated, and a client cannot set that.
On the testbed the HPA writes as `system:serviceaccount:kube-system:horizontal-pod-autoscaler`;
the faked patch is recorded as the person who ran it.

| Situation | Verdict |
|---|---|
| Approved controller **and** audit identity matches | `EXPECTED` |
| Approved manager name, **different** audit identity | `REAL` (fake name) |
| A person or any other tool owns the field | `REAL` |
| Owner unknown, field removed, or no audit record | `NEEDS_REVIEW` |

**Rules are proposed, never applied.** After the same field is `EXPECTED` in `k` runs in a row
(default 3), `driftown rules show` prints the `lifecycle { ignore_changes = [spec[0].replicas] }`
block. A human approves it and pastes it into the Terraform code. A real drift on the same field in
the same run resets the count.

**A rule ignores the controller, not the field.** `ignore_changes` is static, so it hides the field on
*every* instance of a `for_each` block, including Deployments that have no autoscaler. After a rule is
approved, `driftown guard` alerts when (a) the audit log shows a write to that field from another
identity, or (b) the live field is owned by another manager.

## Install and run

Needs Python 3.10+, `terraform`, `kubectl`, and a cluster whose API server has audit logging on.

```
python -m venv .venv && .venv\Scripts\activate
pip install -e ".[dev]"

driftown scan  --tf-dir path\to\terraform --context my-cluster
driftown rules list                 # candidates and their streaks
driftown rules show <id>            # the HCL block and the identity it relies on
driftown rules approve <id>         # records the decision; you edit the .tf yourself
driftown guard --tf-dir path\to\terraform --context my-cluster
```

`scan` exits with 1 if there is any `REAL` drift, so it can gate a pipeline. Always pass `--context`
on a machine with more than one cluster. Options: `--format json`, `--no-identity-check`,
`--audit-file` (JSON lines), `--plan-json` (a saved `terraform show -json` plan).

**Approved owners** live in [config/approved-owners.yaml](config/approved-owners.yaml). The only entry
shipped is the HPA writing `Deployment .spec.replicas` through the `scale` subresource, and its identity
is marked `verified: true` for Kubernetes v1.35.1 on Minikube. Verify an identity on your own cluster
before you trust one.

**Severity.** tfdrift has no rules for `kubernetes_*`. Its author suggested RoleBinding and ClusterRoleBinding
= CRITICAL, NetworkPolicy = HIGH, most labels and annotations = LOW. [driftown/severity.py](driftown/severity.py)
uses those and marks which rules are the author's and which are DriftOwn's own first choice.

## The testbed

`python -m testbed.setup` starts a separate Minikube profile named `driftown` (Docker driver, 3 GB, 2 CPUs) with
the audit policy in [testbed/audit-policy.yaml](testbed/audit-policy.yaml), applies the Terraform lab
(Deployments, StatefulSets, and optional RoleBindings and NetworkPolicies, in namespace `driftown-lab`) and adds HPAs
outside Terraform. Scripts always pass `--context driftown`, so another cluster is never touched.
`python -m testbed.teardown` removes it.

## Experiments

```
python -m experiments.run --rounds 13        # experiment 1: S1-S4
python -m experiments.run_ext --rounds 13    # experiment 2: S1-S7, Deployments and StatefulSets
# experiment 3: S1-S10 with CPU and memory (export the Terraform variables in the shell first)
export TF_VAR_statefulset_count=4 TF_VAR_api_count=6 TF_VAR_policy_count=2
python -u -m experiments.run_wide --rounds 13 --seed 100
python -m experiments.evaluate results/runs/<file>.json     # writes <file>-metrics.csv and -tables.md
```

Each round resets the lab, makes the changes in random order with random targets, and runs every method
on the same cluster state.

| | Scenario | Truth |
|---|---|---|
| S1 | HPA raises replicas | expected |
| S2 | person edits image, env, label, annotation or limits | real |
| S3 | person runs `kubectl scale` | real |
| S4 | person patches `scale` with `--field-manager=kube-controller-manager` | real (fake name) |
| S5 | as S4, and impersonates the HPA service account | real |
| S6 | HPA scales, then a person scales | real |
| S7 | person scales, then the HPA scales | expected |
| S8 | person scales a Deployment to 0 | real |
| S9 | person opens or moves a NetworkPolicy | real (security, HIGH) |
| S10 | person adds a subject to a RoleBinding | real (security, CRITICAL) |

| Method | What it is |
|---|---|
| B1 | plain `terraform plan -refresh-only` |
| B2 | real **tfdrift 0.5.6** with the narrowest ignore rule it can express for replicas (B2-norule = no rule; identical to B1) |
| B3 | DriftOwn without the identity check |
| B4 | full DriftOwn |
| B5 | what an approved `ignore_changes = [spec[0].replicas]` does in Terraform alone |
| B6 | B5 plus the DriftOwn guard |

Metrics are per object per round: precision, recall, F1, noise reduction `NR = 1 - A_m / A_B1`,
hidden-drift rate `HDR`, and time. `NEEDS_REVIEW` counts as an alert. Experiment 3 adds CPU time and peak
memory (psutil, every 50 ms), security recall and severity-as-expected for S9 and S10, and per-round F1
(mean, SD, worst) as a consistency measure.

## Results

Seeded, 13 rounds each, Kubernetes v1.35.1 on Minikube (tables below); v1.33.1 gave the same results. Full tables (per scenario, resources, security,
consistency) are in `results/*-tables.md`; raw runs are in `results/runs/`.

**Experiment 3 (S1-S10, 260 events: 208 real, 52 expected)**

| Method | Alerts | FP | FN | Precision | Recall | F1 | NR |
|---|---|---|---|---|---|---|---|
| B1 | 260 | 52 | 0 | 0.800 | 1.000 | 0.889 | 0.00 |
| B2 | 63 | 0 | 145 | 1.000 | 0.303 | 0.465 | 0.76 |
| B3 | 156 | 0 | 52 | 1.000 | 0.750 | 0.857 | 0.40 |
| B4 | 208 | 0 | 0 | 1.000 | 1.000 | 1.000 | 0.20 |
| B5 | 78 | 0 | 130 | 1.000 | 0.375 | 0.545 | 0.70 |
| B6 | 234 | 26 | 0 | 0.889 | 1.000 | 0.941 | 0.10 |

**Experiment 2 (S1-S7, 182 events)**

| Method | Alerts | FP | FN | Precision | Recall | F1 | NR |
|---|---|---|---|---|---|---|---|
| B1 | 182 | 52 | 0 | 0.714 | 1.000 | 0.833 | 0.00 |
| B2 | 11 | 0 | 119 | 1.000 | 0.085 | 0.156 | 0.94 |
| B3 | 78 | 0 | 52 | 1.000 | 0.600 | 0.750 | 0.57 |
| B4 | 130 | 0 | 0 | 1.000 | 1.000 | 1.000 | 0.29 |
| B5 | 26 | 0 | 104 | 1.000 | 0.200 | 0.333 | 0.86 |
| B6 | 156 | 26 | 0 | 0.833 | 1.000 | 0.909 | 0.14 |

**Experiment 1 (S1-S4, 104 events)**

| Method | Alerts | FP | FN | Precision | Recall | F1 | NR |
|---|---|---|---|---|---|---|---|
| B1 | 104 | 26 | 0 | 0.750 | 1.000 | 0.857 | 0.00 |
| B2 | 9 | 0 | 69 | 1.000 | 0.115 | 0.207 | 0.91 |
| B3 | 52 | 0 | 26 | 1.000 | 0.667 | 0.800 | 0.50 |
| B4 | 78 | 0 | 0 | 1.000 | 1.000 | 1.000 | 0.25 |
| B5 | 26 | 0 | 52 | 1.000 | 0.333 | 0.500 | 0.75 |
| B6 | 78 | 0 | 0 | 1.000 | 1.000 | 1.000 | 0.25 |

Experiments 2 and 3 were also run on Kubernetes v1.33.1 (`results/*k133*`) and gave the same pattern (B4 F1 1.000; every method's F1 matches v1.35.1).

B6 shows false alerts in S7 because of its design: the guard reports every foreign write, even if the
HPA overwrote it later, while B4 reports the final owner of the field.

The runs made with an earlier clock-time filter are kept as `results/runs/superseded-clockfilter-*`.
They were replaced because the Minikube clock is 1-2 s behind the host.

## Limits, stated plainly

* **One local cluster, small workloads.** Deployments, StatefulSets, RoleBindings and NetworkPolicies on
  Minikube, on two Kubernetes versions (v1.35.1 and v1.33.1). Nothing is claimed for scale or managed cloud clusters.
* **The scenarios are scripted and the labels are known by construction.** The numbers show how the methods
  behave on these ten scenarios. They are not a measure of real-world precision.
* **No ArgoCD or other GitOps tool, no repair step.** DriftOwn is read-only by design.
* **Only one approved owner is verified** (the HPA). Other controllers need their own identity checked.
* **Audit logs must be kept.** Here they go to the API server's stdout, which Kubernetes keeps only for the
  current and previous container. `driftown` reads both. A production setup should ship them to storage.
* **The Terraform allowance in the guard is a heuristic.** Terraform and the person share one account in
  the lab, so the guard skips writes whose User-Agent starts with `HashiCorp/`. A client can fake that.
  Give Terraform its own identity in production and list it in the rule instead.
* **tfdrift comparison.** tfdrift 0.5.6 reports the Kubernetes provider's nested blocks as one attribute
  (`spec`), so the narrowest rule that hides replicas also hides image and env drift. This is how that
  version behaves with provider `hashicorp/kubernetes` 3.6.0, not a statement about its AWS rules. tfdrift also
  has a `--blame` option that reads who last changed an AWS resource from CloudTrail; there it is information
  only. DriftOwn uses the owner, per field and on Kubernetes, to decide.
* The refresh-only plan needs `terraform` to reach the cluster, so `scan` takes a few seconds per run.

## Layout

```
driftown/      drift_reader  owner_finder  audit  approved  classifier  severity  rules  guard  report  scan  cli
config/        approved-owners.yaml
testbed/       Minikube + Terraform lab, audit policy
experiments/   scenarios*  run  run_ext  run_wide  meter  evaluate  tfdrift-b2*.yml
paper/         export_numbers.py  make_figures.py  build_paper.js  (IEEE-style paper from the result files)
tests/         about 57 tests; fixtures captured from the real cluster
results/       raw runs, metrics.csv, tables.md
```

`python -m pytest` runs the tests without a cluster.

## License

MIT, see [LICENSE](LICENSE). (tfdrift is Apache-2.0; no tfdrift code is included.)
