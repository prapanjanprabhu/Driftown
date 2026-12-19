"""Step 4: decide whether a drifted field is expected, real drift, or needs review.

Rules (the owner is the manager in managedFields, the identity is the
authenticated user in the audit log):

* approved controller and identity matches        -> EXPECTED
* approved name but the identity does not match   -> REAL (a fake manager name)
* a person or any other tool owns the field       -> REAL
* owner unknown, or no audit record to check it   -> NEEDS_REVIEW

With ``identity_check=False`` the audit log is not used and an approved name is
trusted. That is the "DriftOwn without the identity check" variant (B3) in the
experiments.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from driftown import audit, owner_finder, severity
from driftown.approved import Approved, ApprovedOwner
from driftown.audit import AuditEvent
from driftown.drift_reader import DriftItem
from driftown.owner_finder import Owner

EXPECTED, REAL, REVIEW = "EXPECTED", "REAL", "NEEDS_REVIEW"


@dataclass
class Finding:
    item: DriftItem
    verdict: str
    reason: str
    severity: str
    owners: list[Owner] = field(default_factory=list)
    rule: ApprovedOwner | None = None
    event: AuditEvent | None = None

    @property
    def who(self) -> str:
        if self.event:
            return self.event.user
        return self.owners[0].manager if self.owners else "unknown"

    def to_dict(self) -> dict:
        return {
            "address": self.item.address, "kind": self.item.kind, "namespace": self.item.namespace,
            "name": self.item.name, "field": self.item.field, "verdict": self.verdict,
            "severity": self.severity, "reason": self.reason,
            "owners": [o.label() for o in self.owners],
            "rule": self.rule.id if self.rule else None,
            "audit_user": self.event.user if self.event else None,
            "audit_time": self.event.time.isoformat() if self.event else None,
        }


def _audit_for(item: DriftItem, owner: Owner, events: list[AuditEvent] | None) -> AuditEvent | None:
    if not events:
        return None
    return audit.find_write(events, item.resource, item.namespace, item.name,
                            owner.subresource, near=owner.time)


def classify(item: DriftItem, obj: dict | None, approved: Approved,
             events: list[AuditEvent] | None, identity_check: bool = True) -> Finding:
    """Classify one drift item. ``obj`` is the live object, ``events`` the audit log."""
    sev = severity.severity(item)

    if item.deleted:
        return Finding(item, REVIEW, "object was deleted outside Terraform; no owner to read", sev)
    if not item.tokens:
        return Finding(item, REVIEW, f"field path could not be mapped ({item.extra.get('path_error', 'unknown')})", sev)
    if obj is None:
        return Finding(item, REVIEW, "live object not found in the cluster", sev)

    owners = owner_finder.find_owners(obj, item.tokens)
    others = [o for o in owners if not approved.is_terraform(o)]
    if not others:
        why = "only Terraform owns this field" if owners else "no field manager owns this field (it may have been removed)"
        return Finding(item, REVIEW, why, sev, owners)

    # Several owners are possible when managers set the same value. Some entries have no
    # time, so the order is not reliable: judge by an unapproved owner first (the safe side).
    unapproved = [o for o in others if approved.match(item, o) is None]
    owner = unapproved[0] if unapproved else others[-1]
    rule = approved.match(item, owner)
    event = _audit_for(item, owner, events)

    if rule is None:
        reason = f"field is owned by {owner.label()}, which is not an approved owner"
        if event:
            reason += f"; audit user is {event.user}"
        return Finding(item, REAL, reason, sev, owners, None, event)

    if not identity_check:
        return Finding(item, EXPECTED, f"owned by approved manager {owner.manager} (identity not checked)",
                       sev, owners, rule)

    if event is None:
        return Finding(item, REVIEW, f"owner {owner.manager} is approved, but no audit record was found to check the identity",
                       sev, owners, rule)
    if event.user in rule.identities:
        return Finding(item, EXPECTED, f"approved manager {owner.manager}; audit identity {event.user} matches",
                       sev, owners, rule, event)
    who = event.user + (f" (impersonating {event.impersonated})" if event.impersonated else "")
    return Finding(item, REAL, f"manager name {owner.manager} is approved, but the write came from {who}",
                   sev, owners, rule, event)
