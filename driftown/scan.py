"""The scan pipeline: read drift, find owners, check identities, classify."""
from __future__ import annotations

import json
import time
from dataclasses import dataclass, field

from driftown import approved as approved_mod
from driftown import audit, drift_reader, owner_finder
from driftown.approved import Approved
from driftown.audit import AuditEvent
from driftown.classifier import Finding, classify
from driftown.drift_reader import DriftItem


@dataclass
class ScanResult:
    findings: list[Finding]
    seconds: float
    items: list[DriftItem] = field(default_factory=list)


def scan(tf_dir: str | None = None, context: str | None = None, approved: Approved | None = None,
         identity_check: bool = True, audit_file: str | None = None, plan_file: str | None = None,
         events: list[AuditEvent] | None = None, plan: dict | None = None) -> ScanResult:
    """Run the whole pipeline once.

    ``plan_file``/``plan`` and ``audit_file``/``events`` let a caller supply saved data
    instead of running terraform and reading the cluster's audit log.
    """
    start = time.perf_counter()
    approved = approved or approved_mod.load()
    if plan is None:
        if plan_file:
            with open(plan_file, encoding="utf-8") as fh:
                plan = json.load(fh)
        else:
            if not tf_dir:
                raise ValueError("give a Terraform directory (--tf-dir) or a saved plan (--plan-json)")
            plan = drift_reader.run_plan(tf_dir)
    items = drift_reader.read_drift(plan)

    if events is None and identity_check and items:
        events = audit.load_file(audit_file) if audit_file else audit.load_cluster(context)

    cache: dict[tuple, dict | None] = {}
    findings = []
    for item in items:
        key = item.object_key
        if key not in cache:
            cache[key] = None if item.deleted else owner_finder.fetch_object(item, context)
        findings.append(classify(item, cache[key], approved, events, identity_check))
    return ScanResult(findings, time.perf_counter() - start, items)
