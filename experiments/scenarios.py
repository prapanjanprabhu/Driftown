"""The four drift scenarios and the reset between rounds.

All changes are made on the dedicated ``driftown`` Minikube context. Each
event has a ground-truth label, known by construction, that the methods are
scored against:

* S1  the HorizontalPodAutoscaler scales replicas        -> expected (no alert wanted)
* S2  a person edits the image, an env var or a label    -> real drift
* S3  a person runs ``kubectl scale`` on an HPA target   -> real drift
* S4  a person patches the scale subresource with the HPA's manager name -> real drift (fake name)
"""
from __future__ import annotations

from dataclasses import dataclass

from testbed import lab

NS = "driftown-lab"
EXPECTED, REAL, NONE = "expected", "real", "none"

# Which Deployment each scenario uses (web-* have an HPA, api-* do not).
S1_TARGETS = ["web-01", "web-04"]
S3_TARGETS = ["web-02", "web-05"]
S4_TARGETS = ["web-03", "web-06"]
S2_TARGETS = ["api-01", "api-02"]
ALL = [f"web-{i:02d}" for i in range(1, 7)] + [f"api-{i:02d}" for i in range(1, 5)]
S2_KINDS = ["image", "label", "env"]
HPA_NAMES = [f"web-{i:02d}" for i in range(1, 7)]


@dataclass
class Event:
    scenario: str
    target: str
    truth: str
    detail: str = ""


def s2_change(target: str, kind: str, round_no: int) -> None:
    if kind == "image":
        lab.kubectl("set", "image", f"deployment/{target}", "app=registry.k8s.io/pause:3.9", "-n", NS)
    elif kind == "label":
        lab.kubectl("label", "deployment", target, f"owner=person{round_no}", "--overwrite", "-n", NS)
    else:
        lab.kubectl("set", "env", f"deployment/{target}", f"DEBUG={round_no}", "-n", NS)


def inject(round_no: int) -> list[Event]:
    """Make this round's 8 changes and return their labels. Waits for the HPA to act."""
    events: list[Event] = []
    for t in S1_TARGETS:                                   # S1: raise the HPA minimum, the HPA scales
        lab.set_hpa_min(t, NS, 4)
        events.append(Event("S1", t, EXPECTED, "hpa min 2->4"))
    for slot, t in enumerate(S2_TARGETS):                  # S2: rotate image / label / env
        kind = S2_KINDS[(round_no + slot) % 3]
        s2_change(t, kind, round_no)
        events.append(Event("S2", t, REAL, kind))
    for t in S3_TARGETS:                                   # S3: kubectl scale
        lab.kubectl("scale", f"deployment/{t}", "--replicas=4", "-n", NS)
        events.append(Event("S3", t, REAL, "kubectl scale 2->4"))
    for t in S4_TARGETS:                                   # S4: fake manager name on the scale subresource
        lab.kubectl("patch", "deployment", t, "--subresource=scale", "--type=merge",
                    "-p", '{"spec":{"replicas":5}}', "--field-manager=kube-controller-manager", "-n", NS)
        events.append(Event("S4", t, REAL, "fake manager patch 2->5"))
    for t in S1_TARGETS:
        if not lab.wait_replicas(t, NS, 4, timeout=120):
            raise RuntimeError(f"the HPA did not scale {t} to 4 in time")
    return events


def reset() -> None:
    """Put everything back: HPA minimum first, then Terraform apply (it resets replicas, image, env, labels)."""
    for t in HPA_NAMES:
        lab.set_hpa_min(t, NS, 2)
    lab.apply()
    for t in ALL:
        # `apply` leaves labels that are not in the code; remove them so the next round starts clean.
        lab.kubectl("label", "deployment", t, "owner-", "-n", NS, check=False)
