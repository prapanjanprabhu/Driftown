"""Severity of a drifted Kubernetes field: CRITICAL, HIGH, MEDIUM or LOW.

tfdrift (the base paper) has no rules for the ``kubernetes_*`` provider. Its
author suggested three: RoleBinding and ClusterRoleBinding are CRITICAL,
NetworkPolicy is HIGH, and most labels and annotations are LOW. Those are
marked ``author`` below. The other rules are DriftOwn's own first choice and
are meant to be reviewed, not taken as a standard.

Rules are checked in order and the first match wins.
"""
from __future__ import annotations

from driftown import paths
from driftown.drift_reader import DriftItem

CRITICAL, HIGH, MEDIUM, LOW = "CRITICAL", "HIGH", "MEDIUM", "LOW"
ORDER = {CRITICAL: 3, HIGH: 2, MEDIUM: 1, LOW: 0}

# (kind or "*", field prefix or "", severity, who chose it)
RULES: list[tuple[str, str, str, str]] = [
    ("RoleBinding", "", CRITICAL, "author"),
    ("ClusterRoleBinding", "", CRITICAL, "author"),
    ("NetworkPolicy", "", HIGH, "author"),
    ("Role", "", CRITICAL, "driftown"),
    ("ClusterRole", "", CRITICAL, "driftown"),
    ("Secret", "", HIGH, "driftown"),
    ("*", ".metadata.labels", LOW, "author"),
    ("*", ".metadata.annotations", LOW, "author"),
    ("*", ".spec.template.metadata", LOW, "author"),
    ("*", ".spec.template.spec.containers[name=", MEDIUM, "driftown"),  # refined below
    ("*", ".spec.replicas", MEDIUM, "driftown"),
    ("Service", ".spec", HIGH, "driftown"),
    ("ConfigMap", "", MEDIUM, "driftown"),
]

# Container fields that change what runs or how much privilege it has.
HIGH_CONTAINER_FIELDS = (".image", ".securityContext", ".command", ".args", ".ports")


def severity_of(kind: str, field: str) -> str:
    """Severity for one drifted field, given as a readable path such as ``.spec.replicas``."""
    if kind in ("Deployment", "StatefulSet", "DaemonSet") and ".containers[" in field:
        tail = field.split("]", 1)[1] if "]" in field else ""
        if tail.startswith(HIGH_CONTAINER_FIELDS):
            return HIGH
    for rule_kind, prefix, sev, _ in RULES:
        if rule_kind in ("*", kind) and field.startswith(prefix):
            return sev
    return MEDIUM


def severity(item: DriftItem) -> str:
    if item.deleted:
        return HIGH
    return severity_of(item.kind, paths.readable(item.tokens))
