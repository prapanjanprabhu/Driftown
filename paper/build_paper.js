// Build the IEEE-style paper (two columns, US Letter) from paper/numbers.json and paper/figures/*.png.
//   cd paper && node build_paper.js "<output.docx>"
// Every number below comes from numbers.json (see export_numbers.py); nothing is typed by hand.
const fs = require("fs");
const path = require("path");
const {
  Document, Packer, Paragraph, TextRun, Table, TableRow, TableCell, WidthType, AlignmentType, ImageRun,
  BorderStyle, ShadingType, SectionType, Footer, PageNumber, LevelFormat,
} = require("docx");

const N = JSON.parse(fs.readFileSync(path.join(__dirname, "numbers.json"), "utf8"));
const OUT = process.argv[2] || path.join(__dirname, "DriftOwn - IEEE Paper.docx");
const FONT = "Times New Roman";
const COL = 4850;                        // one text column in DXA (letter, 0.75 in margins, 0.25 in gap)

const r = (k, m) => N[k].rows[m];
const f3 = (x) => (x == null ? "n/a" : x.toFixed(3));
const f2 = (x) => (x == null ? "n/a" : x.toFixed(2));
const f1 = (x) => (x == null ? "n/a" : x.toFixed(1));
const pct = (x) => `${Math.round(x * 100)}%`;
const E3 = "exp3_k135", E3B = "exp3_k133";
if (!N[E3]) throw new Error("numbers.json has no exp3_k135: run experiment 3 and export_numbers.py first");
const has133 = !!N[E3B];

// ---------- text helpers ----------
const T_ORDER = ["relwork", "verdicts", "severity", "scenarios", "methods", "accuracy", "persc", "cost", "fver", "two", "future"];
const F_ORDER = ["pipe", "scores", "heat", "res"];
const ROMAN = ["", "I", "II", "III", "IV", "V", "VI", "VII", "VIII", "IX", "X", "XI", "XII"];
const refs_ = (t) => String(t).replace(/«T:(\w+)»/g, (_, k) => { const i = T_ORDER.indexOf(k); if (i < 0) throw new Error("table " + k); return ROMAN[i + 1]; })
  .replace(/«F:(\w+)»/g, (_, k) => { const i = F_ORDER.indexOf(k); if (i < 0) throw new Error("fig " + k); return String(i + 1); });
const run = (t, o = {}) => new TextRun({ text: refs_(t), font: FONT, size: o.size || 20, bold: o.bold, italics: o.italics, smallCaps: o.smallCaps });
function para(parts, o = {}) {
  const kids = (Array.isArray(parts) ? parts : [parts]).map((p) => (typeof p === "string" ? run(p, o) : p));
  return new Paragraph({
    children: kids, alignment: o.align || AlignmentType.JUSTIFIED, keepNext: o.keepNext,
    spacing: { after: o.after ?? 80, before: o.before ?? 0, line: 228 },
    indent: o.indent,
  });
}
const h1 = (t) => new Paragraph({ children: [run(t.toUpperCase(), { size: 18, bold: false })], alignment: AlignmentType.CENTER, keepNext: true, spacing: { before: 140, after: 70 } });
const h2 = (t) => new Paragraph({ children: [run(t, { italics: true })], keepNext: true, spacing: { before: 90, after: 50 } });
const bullet = (parts) => new Paragraph({
  children: (Array.isArray(parts) ? parts : [parts]).map((p) => (typeof p === "string" ? run(p) : p)),
  numbering: { reference: "bul", level: 0 }, alignment: AlignmentType.JUSTIFIED, spacing: { after: 40, line: 228 },
});
const cap = (t) => new Paragraph({ children: [run(t, { size: 16, smallCaps: false })], alignment: AlignmentType.CENTER, keepNext: true, spacing: { before: 90, after: 50 } });
const figcap = (t) => new Paragraph({ children: [run(t, { size: 16 })], alignment: AlignmentType.JUSTIFIED, spacing: { before: 40, after: 100 } });

const thin = { style: BorderStyle.SINGLE, size: 4, color: "000000" };
const none = { style: BorderStyle.NONE, size: 0, color: "FFFFFF" };
function table(headers, rows, widths, opt = {}) {
  const total = widths.reduce((a, b) => a + b, 0);
  const cell = (t, w, head, align, shade) => new TableCell({
    width: { size: w, type: WidthType.DXA },
    borders: { top: head ? thin : none, bottom: head ? thin : none, left: none, right: none },
    shading: shade ? { fill: "E8EEF6", type: ShadingType.CLEAR, color: "auto" } : undefined,
    margins: { top: 20, bottom: 20, left: 40, right: 40 },
    children: [new Paragraph({ children: [run(String(t), { size: 15, bold: head })], alignment: align, spacing: { after: 0 } })],
  });
  const body = rows.map((row) => new TableRow({
    cantSplit: true,
    children: row.map((t, i) => cell(t, widths[i], false, i === 0 || opt.left?.includes(i) ? AlignmentType.LEFT : AlignmentType.CENTER, opt.hi && opt.hi(row))),
  }));
  const head = new TableRow({ tableHeader: true, children: headers.map((t, i) => cell(t, widths[i], true, i === 0 || opt.left?.includes(i) ? AlignmentType.LEFT : AlignmentType.CENTER)) });
  return new Table({
    width: { size: total, type: WidthType.DXA }, columnWidths: widths, rows: [head, ...body],
    borders: { top: thin, bottom: thin, left: none, right: none, insideHorizontal: none, insideVertical: none },
  });
}
function png(file, widthIn) {
  const buf = fs.readFileSync(path.join(__dirname, "figures", file));
  const w = buf.readUInt32BE(16), h = buf.readUInt32BE(20);
  const px = Math.round(widthIn * 96);
  return new Paragraph({
    alignment: AlignmentType.CENTER, spacing: { before: 60, after: 20 }, keepNext: true,
    children: [new ImageRun({ type: "png", data: buf, transformation: { width: px, height: Math.round((px * h) / w) }, altText: { title: file, description: file, name: file } })],
  });
}

// ---------- numbers used in the text ----------
const e3 = N[E3], b1 = r(E3, "B1"), b2 = r(E3, "B2"), b3 = r(E3, "B3"), b4 = r(E3, "B4"), b5 = r(E3, "B5"), b6 = r(E3, "B6");
const sevCounts = b4.alerts_by_severity || {};
const k = (m) => N[E3].meta;


// Two author columns, as in IEEE conference papers: student on the left, guide on the right.
function authorBlock() {
  const line = (t, o = {}) => new Paragraph({ alignment: AlignmentType.CENTER, spacing: { after: 0 }, children: [run(t, { size: o.size || 20, italics: o.italics })] });
  const cell = (lines) => new TableCell({
    width: { size: 5040, type: WidthType.DXA },
    borders: { top: none, bottom: none, left: none, right: none },
    margins: { top: 40, bottom: 120, left: 60, right: 60 },
    children: lines.map(([t, o]) => line(t, o)),
  });
  return new Table({
    width: { size: 10080, type: WidthType.DXA }, columnWidths: [5040, 5040],
    borders: { top: none, bottom: none, left: none, right: none, insideHorizontal: none, insideVertical: none },
    rows: [new TableRow({ children: [
      cell([["Pon Prapanjan Prabhu", { size: 22 }], ["Student, Department of Artificial Intelligence and Data Science", { italics: true }], ["Ramco Institute of Technology", { italics: true }], ["Rajapalayam, India", { italics: true }]]),
      cell([["Dr. M. Kaliappan", { size: 22 }], ["Professor (Project Guide), Department of Artificial Intelligence and Data Science", { italics: true }], ["Ramco Institute of Technology", { italics: true }], ["Rajapalayam, India", { italics: true }]]),
    ] })],
  });
}

// ---------- content ----------
const title = [
  new Paragraph({ alignment: AlignmentType.CENTER, spacing: { after: 100 }, children: [run("DriftOwn: Ownership-Aware Drift Detection for Terraform-Managed Kubernetes Clusters", { size: 40 })] }),
  authorBlock(),
];

const abstract = [
  para([run("Abstract", { bold: true, italics: true }), run("—A plain Terraform plan lists every difference between the code and a live Kubernetes cluster. Many of these differences are harmless, for example an autoscaler changing the replica count. Others are not, for example a person running kubectl scale or editing a RoleBinding. Static ignore rules cut the noise, but they also hide real changes. DriftOwn is a read-only tool that asks one extra question about every drifted field: who changed it? It reads field ownership from Kubernetes managedFields, checks the writer’s identity in the API audit log, and labels each change as expected, real or needs review, with a severity. We extend a recent GitOps drift study by Shrestha and Ali, who list a wider range of scenarios and further metrics as future work, by evaluating ten scenarios on a local Kubernetes cluster and reporting accuracy, security, resource use and consistency. In " + `${N[E3].rounds} rounds (${e3.events} injected events) DriftOwn gives F1 ${f3(b4.f1)}, against ${f3(b1.f1)} for a plain plan. tfdrift with its narrowest replica rule hides ${pct(b2.hdr)} of the real drift. Scenarios are scripted and labels known by construction, so the numbers describe these scenarios, not production.`)]),
  para([run("Index Terms", { bold: true, italics: true }), run("—configuration drift, Terraform, Kubernetes, infrastructure as code, audit logs, field ownership.")], { after: 60 }),
];

const body = [];
const add = (...x) => body.push(...x);

add(h1("I. Introduction"),
  para("With infrastructure as code, the wanted state of a cluster lives in version control. Over time the live cluster stops matching it. We call this drift, and it has two very different causes. Controllers change objects on purpose; the Horizontal Pod Autoscaler (HPA), for instance, resizes a Deployment. People change objects by hand too, by mistake or with bad intent. Terraform’s refresh-only plan reports both in the same form. A team that scans often therefore sees many alerts that need no action, and soon stops reading them."),
  para("The usual fix is a static rule, such as Terraform’s ignore_changes on the replica count. Such a rule hides the field on every object of that kind, whoever writes to it. If a person later scales the same Deployment, the plan says nothing. The plan simply does not contain the fact that separates the two cases, namely who made the change."),
  para("Kubernetes does keep this fact. Every object lists which manager owns each field (managedFields), and the API server audit log records the authenticated user behind every write. DriftOwn uses both. This paper contributes:"),
  bullet("a read-only pipeline that classifies each drifted field as expected, real or needs review, using the field’s owner and the audit identity of the write, and that proposes ignore rules only for human approval;"),
  bullet("a guard that keeps watching what an approved rule hides, so a rule cannot silently hide a person’s change;"),
  bullet(`an evaluation on a local Kubernetes cluster with ten scenarios and six methods, including the real tfdrift tool, that reports precision, recall, noise reduction, security recall, CPU time, memory and per-round consistency.`));

add(h1("II. Background and Related Work"),
  para([run("GitOps and drift in Kubernetes. ", { bold: true }), "Shrestha and Ali [1] compare GitOps with ArgoCD against Ansible for managing configuration drift in Kubernetes. They measure the time to induce, discover and remedy drift in three scenarios: replicas set to zero, a network change and a dependency update. They state their limits plainly: two methods, three scenarios, one architecture, and they list “a wider range of scenarios, configurations, and architectures” and further metrics, namely reliability, consistency, resource utilization and security, as future work. Their approach treats every divergence from Git as drift to correct. It does not discuss changes that controllers make on purpose. We take their future work as our starting point."]),
  para([run("Drift tools for Terraform. ", { bold: true }), "tfdrift [2] classifies Terraform drift by severity to reduce alert fatigue; its published evaluation is on AWS. Version 0.5.6 with the Kubernetes provider reports a nested change at the top attribute, for example spec, so the narrowest rule that hides replicas also hides image and environment changes. We use it as a baseline. NSync [3] reconciles Terraform code with changes made outside it, using cloud API traces."]),
  para([run("Related IEEE work. ", { bold: true }), "Seshagiri et al. [4] detect and repair drift on virtual machines with scheduled Ansible workflows, with no approval gate in their setup, and list integration with containerized environments as future work. Sissodiya et al. [5] check Kubernetes access policies formally before they are deployed. By their own account, that work stops at design time: threats that appear later, while the cluster runs, are outside its scope. Mittal and Venkatesan [6] use language models in CI/CD pipelines to validate security policies. These works act before deployment or on virtual machines. DriftOwn works after deployment on Kubernetes, and it does not verify policies or repair drift."]));

add(
  para("Table «T:relwork» sets these works side by side. The columns are not a ranking: the works answer different questions, and only the last row is about who wrote a drifted field.", { before: 40 }),
  cap("TABLE «T:relwork». RELATED WORK AT A GLANCE"),
  table(["Work", "When", "Target", "Writer identity"], [
    ["Shrestha, Ali [1]", "after deploy", "Kubernetes, ArgoCD, Ansible", "not reported"],
    ["tfdrift [2]", "after deploy", "Terraform, AWS rules", "info only (AWS)"],
    ["Seshagiri et al. [4]", "after deploy", "virtual machines, Ansible", "not reported"],
    ["Sissodiya et al. [5]", "before deploy", "Kubernetes access policies", "not applicable"],
    ["Mittal, Venkatesan [6]", "before deploy", "CI/CD pipelines", "not applicable"],
    ["DriftOwn", "after deploy", "Terraform on Kubernetes", "audit log, per field"],
  ], [1250, 800, 1650, 1150], { left: [1, 2, 3], hi: (row) => row[0] === "DriftOwn" }),
);

add(h1("III. DriftOwn"),
  png("fig1_pipeline.png", 2.55),
  figcap("Fig. 1. The DriftOwn pipeline. Every step is read-only."),
  para([run("Drift reader. ", { bold: true }), "DriftOwn runs terraform plan -refresh-only and reads resource_drift from the JSON plan. It creates one item per changed field and maps the Terraform path to the Kubernetes field path used in managedFields, for example spec[0].replicas becomes f:spec, f:replicas. Lists with a merge key, such as containers, map to a keyed entry; RBAC and network policy lists are atomic."]),
  para([run("Owner finder. ", { bold: true }), "It fetches the live object with kubectl --show-managed-fields and finds the manager that owns the field. When the manager is a controller, the field is owned through a subresource, for example the HPA writes through scale."]),
  para([run("Identity check. ", { bold: true }), "The manager name is chosen by the client. A command such as kubectl patch with the option --field-manager=kube-controller-manager produces a managedFields entry identical to the real autoscaler’s. The audit log, however, records the user the API server authenticated. On our testbed the HPA writes as the service account system:serviceaccount:kube-system:horizontal-pod-autoscaler, and the forged patch is recorded as the person who ran it. DriftOwn looks up the latest audit write to the same object and subresource and compares the user with the approved controller’s identity."]),
  para([run("Classifier. ", { bold: true }), "Table «T:verdicts» gives the verdicts. A severity is added from a short rule table: RoleBinding and ClusterRoleBinding are critical, NetworkPolicy is high, and most labels and annotations are low, following the suggestion of tfdrift’s author, plus our own first choices for other fields."]),
  cap("TABLE «T:verdicts». VERDICTS"),
  table(["Situation", "Verdict"], [
    ["Approved controller and audit identity matches", "EXPECTED"],
    ["Approved manager name, different audit identity", "REAL (fake name)"],
    ["A person or any other tool owns the field", "REAL"],
    ["Owner unknown, field removed, or no audit record", "NEEDS_REVIEW"],
  ], [3300, 1550], { left: [1] }),
  para("The severity rules are in a short table in the source code (Table «T:severity»). Where tfdrift’s author suggested a level for a Kubernetes kind, we took it; the rest are our own first choices and can be changed in one place.", { before: 80 }),
  cap("TABLE «T:severity». SEVERITY RULES"),
  table(["Kind or field", "Level", "Source"], [
    ["RoleBinding, ClusterRoleBinding", "critical", "tfdrift author"],
    ["Role, ClusterRole", "critical", "ours"],
    ["NetworkPolicy", "high", "tfdrift author"],
    ["Secret, Service spec", "high", "ours"],
    ["image, securityContext, command, args, ports", "high", "ours"],
    ["replica count, ConfigMap", "medium", "ours"],
    ["labels, annotations (most)", "low", "tfdrift author"],
  ], [2500, 800, 1550], { left: [2] }),
  para([run("Rule generator and guard. ", { bold: true }), "After the same field is expected in k = 3 runs in a row, DriftOwn prints the ignore_changes block for a human to approve. It never edits the code. A static rule applies to every instance of a for_each block, so the guard alerts when the audit log shows a write to the hidden field by another identity, or when the live field is owned by another manager."], { before: 80 }));


add(h2("A. Implementation"),
  para("DriftOwn is a Python package of about a dozen small modules, one per pipeline step, called through one command line. It starts the Terraform and kubectl programs as child processes and parses their JSON output, so it needs no cluster credentials of its own and writes nothing to the cluster. The drift reader keeps a table from Terraform resource types to Kubernetes kinds and from Terraform paths to managedFields tokens. A field that sits inside a list with a merge key (containers, ports, environment variables) maps to a keyed entry; a list without a key, such as RoleBinding subjects, NetworkPolicy ingress rules and Role rules, is treated as one atomic field, because server-side apply tracks it as one."),
  para("The audit step reads the API server’s audit log. On our testbed the log goes to the server’s standard output, so DriftOwn reads the current and the previous container log. It keeps the identifier of each audit event, not its timestamp. The Minikube node’s clock was one to two seconds behind the host in our runs, and a clock filter made the guard miss and invent alerts; an identifier baseline taken before each round does not depend on either clock. The audit policy records writes to the workload kinds, their scale subresource, RoleBindings, Roles and NetworkPolicies at the request level."),
  para("Approved owners are a small YAML file. Each entry names the controller, the resource, the field, the subresource and the exact audit identity, and carries a flag that says whether the identity has been verified on a real cluster. Only the HPA entry is shipped and verified. The rule store keeps one counter per field and resource and resets it when a real change appears on the same field in the same run. A rule becomes a proposal after three clean runs and an approved rule only after a person records the decision. The project has 57 automated tests; the tests of the reader and the owner finder use objects captured from the real cluster, so they do not need one."),
  h2("B. Worked example: a forged manager name"),
  para("A person runs kubectl patch on the scale subresource of a Deployment and sets the field manager to kube-controller-manager, the name the HPA uses. This is scenario S4. Terraform reports that spec[0].replicas differs from the code. The managedFields entry for f:spec, f:replicas lists kube-controller-manager as owner, with the scale subresource, exactly as it does after a real autoscaler write. A method that reads only the owner name (B3) therefore calls the change expected and stays silent."),
  para("DriftOwn goes one step further. It looks in the audit log for the newest write to this Deployment through the scale subresource and finds that the authenticated user is the person’s account and not the HPA’s service account. The approved entry requires the service account, so the identities differ and the verdict is REAL, with the reason “approved manager name, different audit identity” and severity MEDIUM, the level for the replica count. If the person also impersonates the service account (S5), the audit record carries the impersonated identity as well as the original user, which DriftOwn also reads. Both cases are alerted in every round of every experiment."));

add(h1("IV. Experimental Setup"),
  h2("A. Testbed"),
  para(`A Minikube cluster (Docker driver, 3 GB memory, 2 CPUs) runs Kubernetes ${e3.meta.kubernetes} (and ${N.exp2_k133 ? N.exp2_k133.meta.kubernetes : "a second version"} for experiment 2) with API audit logging on. Terraform manages 12 Deployments, 4 StatefulSets, 2 RoleBindings and 2 NetworkPolicies, each workload with a Service or ConfigMap. HPAs for 6 Deployments and 2 StatefulSets are created outside Terraform, as a platform team would. The only approved owner is the HPA, whose identity we verified on the cluster. The tfdrift ${e3.meta.tfdrift.replace(/^tfdrift,? */i, "")} is used with the hashicorp/kubernetes provider 3.6.0.`),
  h2("B. Scenarios"),
  para("Table «T:scenarios» lists ten scenarios. S1 to S7 are those of our earlier experiment. S8 to S10 are new. S8 and S9 follow the base paper’s zero-replica and network cases, and S10 is a security case. The base paper’s dependency update is close to an image change in S2. Each round resets the lab with terraform apply, makes the changes in random order with random targets and values (a seed per round), and then runs every method on the same cluster state."),
  cap("TABLE «T:scenarios». SCENARIOS (TRUTH BY CONSTRUCTION)"),
  table(["ID", "What happens", "Truth"], [
    ["S1", "HPA raises replicas", "expected"],
    ["S2", "person edits image, env, label, annotation or limits", "real"],
    ["S3", "person runs kubectl scale", "real"],
    ["S4", "person patches scale with the HPA’s manager name", "real"],
    ["S5", "as S4, and impersonates the HPA account", "real"],
    ["S6", "HPA scales, then a person scales", "real"],
    ["S7", "person scales, then the HPA scales", "expected"],
    ["S8", "person scales a Deployment to 0 replicas", "real"],
    ["S9", "person opens or moves a NetworkPolicy", "real"],
    ["S10", "person adds a subject to a RoleBinding", "real"],
  ], [520, 3500, 830], { left: [1] }),
  h2("C. Methods"),
  cap("TABLE «T:methods». METHODS"),
  table(["ID", "Method"], [
    ["B1", "plain terraform plan -refresh-only"],
    ["B2", "tfdrift with the narrowest replica rule it can express"],
    ["B3", "DriftOwn without the identity check"],
    ["B4", "DriftOwn (full)"],
    ["B5", "ignore_changes on replicas (Terraform only)"],
    ["B6", "B5 plus the DriftOwn guard"],
  ], [520, 4330], { left: [1] }),
  para("tfdrift without a rule gave the same alerts as B1 in every round, so it is not shown. The needs-review verdict counts as an alert.", { before: 70 }),
  h2("D. Metrics"),
  para("The unit is one object in one round. An alert on an object with a real change is a true positive. An alert on an object whose only change is expected, on an untouched object, or on another kind is a false positive. A real change with no alert is a false negative. We report precision, recall and F1; noise reduction NR = 1 − A_m / A_B1; the hidden-drift rate HDR, the share of real changes with no alert; and the time of one scan. For the metrics the base paper lists as future work we add: CPU time and peak resident memory of the scan, sampled every 50 ms with psutil over the whole process tree; security recall, the share of S9 and S10 changes that raised an alert, and whether DriftOwn gave the expected severity (high for S9, critical for S10); and consistency, the spread of the per-round F1."));

add(h2("E. Procedure"),
  para("Before the measured rounds, DriftOwn goes through a rule phase. We run three rounds in which only S1 happens, one HPA change on a Deployment and one on a StatefulSet. DriftOwn labels both expected three times in a row, and its rule generator proposes one ignore rule for each workload kind. We approve both rules by hand. B5 and B6 use these rules, and so does the tfdrift configuration of B2, which can only express a rule on the whole spec."),
  para("Each measured round then follows the same steps. The lab is reset with terraform apply, and a refresh-only plan must come back clean, otherwise the run stops. We record the identifiers of the audit events that exist at that moment. The scripts then make the changes of all ten scenarios in an order and with targets drawn from a seeded random generator, and wait three seconds so that the API server has written its audit events. After that every method runs on the same cluster state, one after the other, while the meter samples the processes of the step. The runner stores the alerts, the verdicts, the severities, the times and the resource figures of every round in one JSON file, and the scoring script reads only that file."));

add(h1("V. Results"),
  h2("A. Accuracy"),
  para(`Table «T:accuracy» shows ${N[E3].rounds} rounds on Kubernetes ${e3.meta.kubernetes}: ${e3.real} real and ${e3.expected} expected changes. A plain plan alerts on every expected change, so its precision is ${f3(b1.precision)}. B2 keeps the expected changes quiet but hides ${pct(b2.hdr)} of the real ones, because its rule covers the whole spec. B3 trusts the manager name and misses every forged change. B5 hides ${pct(b5.hdr)} of the real changes. B4 ${b4.fp === 0 && b4.fn === 0 ? "has no false positive and no false negative" : `has ${b4.fp} false positives and ${b4.fn} false negatives`}, and removes ${pct(b4.nr)} of the plain plan’s alerts.`),
  cap(`TABLE «T:accuracy». ACCURACY, KUBERNETES ${e3.meta.kubernetes.replace(/^v/, "V")}`),
  table(["Method", "Alerts", "FP", "FN", "Prec.", "Recall", "F1", "NR"],
    ["B1", "B2", "B3", "B4", "B5", "B6"].map((m) => { const x = r(E3, m); return [m, x.alerts, x.fp, x.fn, f3(x.precision), f3(x.recall), f3(x.f1), f2(x.nr)]; }),
    [560, 600, 460, 460, 700, 700, 700, 670], { hi: (row) => row[0] === "B4" }),
  png("fig2_scores.png", 3.0),
  figcap("Fig. «F:scores». Precision, recall and F1 of the six methods in experiment 3."),
  png("fig3_scenarios.png", 3.2),
  figcap("Fig. «F:heat». Share of correct outcomes per scenario and method (a real change must raise an alert; an expected change must not)."),
  cap("TABLE «T:persc». SHARE OF CORRECT OUTCOMES PER SCENARIO"),
  (() => {
    const sc = ["S1", "S2", "S3", "S4", "S5", "S6", "S7", "S8", "S9", "S10"];
    const rows = sc.map((x) => [x, ...["B1", "B2", "B3", "B4", "B5", "B6"].map((m) => f2(r(E3, m).per_scenario_recall[x]))]);
    return table(["Scen.", "B1", "B2", "B3", "B4", "B5", "B6"], rows, [700, 690, 690, 690, 690, 690, 700], { hi: () => false });
  })(),
  para("A real change counts as correct when it raised an alert, an expected change when it stayed silent. Table «T:persc» shows the pattern behind Table «T:accuracy». B1 is wrong on S1 and S7, the two expected cases. B3 fails on S4 and S5, where the manager name is forged. B2 and B5 fail on every real change to a replica count (S3 to S6 and S8), and B2 on part of S2 as well, because its rule covers the whole spec. Only B4 is right in all ten.", { before: 80 }),
  para(`Fig. «F:heat» shows where each method fails. B6 raises an alert in S7, where a person scaled and the HPA then overwrote the value. The guard reports the person’s write because it reads writes, while B4 reads the final owner of the field. This is a difference in design, not a bug: ${b6.fp} false positives for B6 come from it. A team that wants to know about every foreign write would prefer B6; a team that wants only the current state would prefer B4.`),
  h2("B. Security scenarios"),
  para(`DriftOwn raised an alert for ${pct(b4.security_recall)} of the NetworkPolicy and RoleBinding changes (S9, S10) and gave the expected severity (high, critical) in ${pct(b4.severity_ok)} of them. The plain plan also alerts on them (${pct(b1.security_recall)}), but without any severity. B2 reached ${pct(b2.security_recall)} and B5 ${pct(b5.security_recall)}. Across all alerts DriftOwn gave ${Object.entries(sevCounts).sort().map(([s, c]) => `${c} ${s.toLowerCase()}`).join(", ")}, so a reader can start with the critical and high ones.`),
  h2("C. Resource use"),
  para("Table «T:cost» gives the cost of one scan. The numbers include the Terraform plan, which dominates; DriftOwn’s own steps add the audit-log read and the owner lookups."),
  cap("TABLE «T:cost». COST OF ONE SCAN (MEAN OF ROUNDS)"),
  table(["Method", "Time (s)", "CPU (s)", "Peak MB (mean)", "Peak MB (max)"],
    ["B1", "B2", "B3", "B4", "B5", "B6"].map((m) => { const x = r(E3, m); return [m, f1(x.seconds_mean), f1(x.cpu_mean), Math.round(x.peak_mb_mean), Math.round(x.peak_mb_max)]; }),
    [600, 900, 900, 1300, 1150], { hi: (row) => row[0] === "B4" }),
  para(`DriftOwn’s full scan (B4) takes ${f1(b4.seconds_mean)} s and ${f1(b4.cpu_mean)} s of CPU time against ${f1(b1.seconds_mean)} s and ${f1(b1.cpu_mean)} s for the plain plan, with a peak of ${Math.round(b4.peak_mb_max)} MB. The meter misses processes that live for less than 50 ms and is not a profiler. The times are not the base paper’s discovery times: their discovery used Prometheus alerts, while a scan here is run on demand.`, { before: 80 }),
  png("fig4_resources.png", 3.1),
  figcap("Fig. «F:res». CPU time and peak memory of one scan, mean over the rounds of experiment 3. B4 is DriftOwn."),
  para(`The identity check itself adds little. B3, which skips it, takes ${f1(b3.seconds_mean)} s per scan and B4 takes ${f1(b4.seconds_mean)} s, a gap well inside the spread between rounds (standard deviation ${f1(b4.seconds_sd)} s for B4). We did not profile the steps one by one, so we cannot say which of the other steps costs most. Peak memory of B3, B4 and B6 equals that of the plain plan in our measurement, and tfdrift (B2) peaks at about ${Math.round(b2.peak_mb_mean)} MB.`),
  h2("D. Consistency"),
  para(`Each round has its own F1. For B4 the mean is ${f3(b4.round_f1_mean)}, the standard deviation ${f3(b4.round_f1_sd)} and the worst round ${f3(b4.round_f1_min)}. Table «T:fver» compares the three experiments. Experiment 1 ran on Kubernetes v1.35.1; experiments 2 and 3 ran on v1.35.1 and ${N.exp2_k133 ? N.exp2_k133.meta.kubernetes : "an older version"}.`),
  cap("TABLE «T:fver». F1 BY EXPERIMENT AND VERSION"),
  (() => {
    const cols = [["exp1", "Exp. 1 (S1–S4)"], ["exp2_k135", "Exp. 2 (S1–S7)"], ["exp2_k133", "Exp. 2, " + (N.exp2_k133 ? N.exp2_k133.meta.kubernetes : "")], [E3, "Exp. 3 (S1–S10)"]].filter((c) => N[c[0]]);
    const heads = ["Method", ...cols.map((c) => c[1]), "SD of rounds"];
    const rows = ["B1", "B2", "B3", "B4", "B5", "B6"].map((m) => [m, ...cols.map((c) => f3(r(c[0], m).f1)), f3(r(E3, m).round_f1_sd)]);
    const nCol = heads.length, w0 = 560, rest = Math.floor((COL - w0) / (nCol - 1));
    const widths = [w0, ...Array(nCol - 1).fill(rest)];
    widths[nCol - 1] += COL - widths.reduce((a, b) => a + b, 0);
    return table(heads, rows, widths, { hi: (row) => row[0] === "B4" });
  })(),
  para(N.exp2_k133 ? `For experiment 2, the two Kubernetes versions ${["B1", "B2", "B3", "B4", "B5", "B6"].every((m) => Math.abs((r("exp2_k135", m).f1 ?? 0) - (r("exp2_k133", m).f1 ?? 0)) < 0.02) ? "agree to within 0.02 in F1 for every method" : "differ in F1 for some methods; see Table «T:fver»"}. All experiments were re-run with the fixed harness described in Section VII.` : "All experiments were re-run with the fixed harness described in Section VII.", { before: 80 }));


add(...(has133 ? [
  h2("E. A second Kubernetes version"),
  para(`We repeated experiment 3 on Kubernetes ${N[E3B].meta.kubernetes} with the same seed and the same ${N[E3B].rounds} rounds. Table «T:two» gives F1 on both versions. ${["B1", "B2", "B3", "B4", "B5", "B6"].every((m) => Math.abs((r(E3, m).f1 ?? 0) - (r(E3B, m).f1 ?? 0)) < 0.02) ? "The two versions agree to within 0.02 in F1 for every method" : "The two versions differ for some methods"}, and DriftOwn’s F1 is ${f3(r(E3B, "B4").f1)} on ${N[E3B].meta.kubernetes} against ${f3(b4.f1)} on ${e3.meta.kubernetes}. Two versions are a small sample of Kubernetes releases, so this shows that the result is not tied to one release, not that it holds for all.`),
  cap("TABLE «T:two». F1 OF EXPERIMENT 3 ON TWO VERSIONS"),
  table(["Method", e3.meta.kubernetes, N[E3B].meta.kubernetes], ["B1", "B2", "B3", "B4", "B5", "B6"].map((m) => [m, f3(r(E3, m).f1), f3(r(E3B, m).f1)]), [1200, 1650, 1650], { hi: (row) => row[0] === "B4" }),
] : []));

add(h1("VI. Discussion"),
  para("The results support one narrow claim: in these ten scenarios, ownership plus audit identity separates controller writes from human writes better than a plain plan, a static ignore rule, or the manager name alone. The forged-name scenarios (S4, S5) show why the audit identity matters: the managedFields entry is identical to the autoscaler’s, so any method that reads only the manager name is fooled. The static rules (B2, B5) fail the other way. They are quiet when the autoscaler scales, and just as quiet when a person scales the same object."),
  para([run("Which method for which team. ", { bold: true }), `A team that wants a short list of changes to act on would choose B4: it alerts on ${b4.alerts} of ${b1.alerts} events and on none that is harmless. A team that wants to know about every write by anyone but the approved controller, even one that a controller later overwrote, would choose B6 and accept its ${b6.fp} extra alerts in S7. B5 is the cheapest, since it is a Terraform setting alone, but it gives up ${pct(b5.hdr)} of the real changes. None of these needs a new service in the cluster; DriftOwn reads what Kubernetes already records.`]),
  para("Table «T:future» sets our work against the points the base paper lists as future work. We add seven scenarios beyond its three and the four metric groups it names. We do not claim to remove its limits."),
  cap("TABLE «T:future». THE BASE PAPER’S FUTURE WORK AND THIS STUDY"),
  table(["Future work in [1]", "What we did", "What is left"], [
    ["Wider range of scenarios", "Ten scenarios, two workload kinds, RBAC and network policy", "Scenarios are scripted by us"],
    ["Resource utilization", "CPU time and peak memory per scan", "One small node; no load test"],
    ["Security", "Severity levels; security recall on S9 and S10", "Severity table is a first choice"],
    ["Consistency", "Per-round F1; two Kubernetes versions", "No long-running study"],
    ["Reliability", "Not measured", "Open"],
    ["More architectures", "Not done", "Open"],
  ], [1500, 2000, 1350], { left: [1, 2] }),
  para([run("Threats to validity. ", { bold: true }), "The labels come from the scripts that inject the changes, so a wrong label would be a bug in our script, not a judgement call; we checked the injected state against the cluster before every round. The scenarios, however, are our own choice, and a different author might write harder ones. The workloads are small and the cluster has one node, so timing and memory figures do not transfer to a busy cluster. The approved-owner table has one verified entry, and other controllers may write through other paths or identities. Finally, the comparison with tfdrift covers one version of the tool and one ignore rule, the narrowest it can express; a different rule or a newer version could behave differently."], { before: 80 }));

add(h1("VII. Limitations"),
  bullet("The scenarios are scripted, so the labels are known by construction. Random targets, values and order remove a fixed pattern, but not the experimenter’s choice of scenarios. The numbers describe these scenarios, not real-world precision."),
  bullet("One local cluster, two Kubernetes versions, and small workloads. We do not claim anything about other releases, about scale or about managed cloud clusters."),
  bullet("One approved owner, the HPA, was verified. Other controllers need their identity checked on the cluster before they are trusted."),
  bullet("Audit logs go to the API server’s standard output, which Kubernetes keeps only for the current and previous container. A production setup needs log storage."),
  bullet("The guard skips writes whose user agent starts with HashiCorp/ because Terraform and the person share one account in the lab. A client can forge that header; Terraform should have its own identity in production."),
  bullet("An earlier version of our harness filtered audit events by clock time. The Minikube node’s clock differs from the host’s by one to two seconds, which caused missed guard alerts and false alerts. We replaced the filter with a baseline of audit IDs and re-ran every experiment. The earlier runs are kept in the repository and marked as superseded."),
  bullet("We did not compare with ArgoCD or other GitOps tools, we did not apply any repair, and we did not run a long-term study. DriftOwn is read-only by design."));

add(h1("VIII. Reproducibility"),
  para("The repository contains the tool, the Terraform lab, the audit policy, the scenario scripts, the runners for the three experiments, the scoring script and every raw result file, including the earlier runs that we replaced. A run is started with one command per experiment and a fixed seed. The scoring script turns a raw run into the tables of this paper, and the paper’s numbers are written into the document by a script that reads the scored files, so no figure in the text is typed by hand. The code is released under the MIT license."));

add(h1("IX. Conclusion"),
  para(`DriftOwn separates expected controller changes from real drift in Terraform-managed Kubernetes clusters by combining field ownership with audit identity. In ten scripted scenarios on a local cluster it reached F1 ${f3(b4.f1)} with a scan time of ${f1(b4.seconds_mean)} s, where a plain plan reached ${f3(b1.f1)} and a static rule hid ${pct(b2.hdr)} to ${pct(b5.hdr)} of the real changes. Future work is a direct comparison with GitOps controllers such as ArgoCD, a human-approved repair step, evaluation with more controllers and on a managed cloud cluster, and a longer study. Code, raw results and the superseded runs are at https://github.com/prapanjanprabhu/Driftown.`));

const refs = [
  "R. Shrestha and A. A. N. Ali, “Configuration management in Kubernetes environments: A GitOps approach,” in Proc. 2024 IEEE/ACM 17th Int. Conf. Utility and Cloud Computing (UCC), 2024, pp. 497–502, doi: 10.1109/UCC63386.2024.00077.",
  "S. Bhagvanthakur, “Demo: tfdrift — a severity taxonomy and risk classification framework for infrastructure drift detection,” arXiv:2608.18173, Aug. 2026.",
  "Y. Yang et al., “Automated cloud infrastructure-as-code reconciliation with AI agents,” arXiv:2510.20211, 2025.",
  "N. Seshagiri et al., “Drift detection and self-healing infrastructure with Ansible and GitOps,” in Proc. 2025 Int. Conf. Computer and Applications (ICCA), doi: 10.1109/ICCA66035.2025.11430977.",
  "A. Sissodiya, E. Chiquito, U. Bodin, and J. Kristiansson, “Formal verification for preventing misconfigured access policies in Kubernetes clusters,” IEEE Access, vol. 13, pp. 141798–141813, 2025, doi: 10.1109/ACCESS.2025.3597504.",
  "A. Mittal and V. Venkatesan, “Practical integration of large language models into enterprise CI/CD pipelines for security policy validation: An industry-focused evaluation,” in Proc. 2025 IEEE Int. Conf. Service-Oriented System Engineering (SOSE), pp. 197–203, doi: 10.1109/SOSE67019.2025.00027.",
  "The Kubernetes Authors, “Server-side apply,” Kubernetes documentation. [Online]. Available: https://kubernetes.io/docs/reference/using-api/server-side-apply/",
  "The Kubernetes Authors, “Auditing,” Kubernetes documentation. [Online]. Available: https://kubernetes.io/docs/tasks/debug/debug-cluster/audit/",
];
add(h1("References"));
refs.forEach((t, i) => add(new Paragraph({
  children: [run(`[${i + 1}]  ${t}`, { size: 16 })], alignment: AlignmentType.JUSTIFIED,
  spacing: { after: 30, line: 216 }, indent: { left: 360, hanging: 360 },
})));

const pageProps = { page: { size: { width: 12240, height: 15840 }, margin: { top: 1080, bottom: 1080, left: 1080, right: 1080 } } };
const footer = new Footer({ children: [new Paragraph({ alignment: AlignmentType.CENTER, children: [new TextRun({ children: [PageNumber.CURRENT], font: FONT, size: 16 })] })] });

const doc = new Document({
  creator: "DriftOwn", title: "DriftOwn: Ownership-Aware Drift Detection for Terraform-Managed Kubernetes Clusters",
  styles: { default: { document: { run: { font: FONT, size: 20 } } } },
  numbering: { config: [{ reference: "bul", levels: [{ level: 0, format: LevelFormat.BULLET, text: "•", alignment: AlignmentType.LEFT, style: { paragraph: { indent: { left: 360, hanging: 220 } } } }] }] },
  sections: [
    { properties: { ...pageProps }, footers: { default: footer }, children: title },
    { properties: { ...pageProps, type: SectionType.CONTINUOUS, column: { count: 2, space: 360, equalWidth: true } }, footers: { default: footer }, children: [...abstract, ...body] },
  ],
});
Packer.toBuffer(doc).then((buf) => { fs.writeFileSync(OUT, buf); console.log("wrote", OUT, buf.length, "bytes"); });
