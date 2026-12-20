"""Experiment 2: a harder, randomized set of scenarios.

Compared with experiment 1 (``scenarios.py``) this adds:

* a second resource kind (StatefulSet, ``db-*``) next to Deployments,
* random targets, random edit kinds and values, shuffled order and random pauses
  (a seed per round makes any run reproducible),
* S5  a person patches the scale subresource with the HPA's manager name *and*
      impersonates the HPA service account (``--as``)             -> real
* S6  the HPA scales, then a person scales the same object         -> real (the latest writer is a person)
* S7  a person scales, then the HPA scales the same object         -> expected (the latest writer is the HPA)

The labels are still known by construction, because DriftOwn is scored on changes we make
ourselves. Randomizing the targets, values and order removes the fixed pattern of
experiment 1, but it does not make the labels independent of the experimenter.
"""
from __future__ import annotations

import json
import random
import time
from dataclasses import dataclass

from testbed import lab

NS = "driftown-lab"
EXPECTED, REAL = "expected", "real"
HPA_SA = "system:serviceaccount:kube-system:horizontal-pod-autoscaler"

WEB = [f"web-{i:02d}" for i in range(1, 7)]
API = [f"api-{i:02d}" for i in range(1, 5)]
DB = [f"db-{i:02d}" for i in range(1, 5)]
HPA_TARGETS = WEB + DB[:2]                     # have an HPA outside Terraform
ALL = WEB + API + DB
EDIT_KINDS = ["image", "env", "label", "annotation", "resources"]


def kind_of(name: str) -> str:
    return "statefulset" if name.startswith("db-") else "deployment"


@dataclass
class Event:
    scenario: str
    target: str
    truth: str
    detail: str = ""


def _scale_patch(target: str, value: int, manager: str | None = None, impersonate: bool = False) -> None:
    if impersonate:
        # The HPA's service account may `update` the scale subresource but not `patch` it, so an
        # impersonator that copies the HPA has to use `update` too (a PUT to the scale URL).
        body = json.dumps({"apiVersion": "autoscaling/v1", "kind": "Scale",
                           "metadata": {"name": target, "namespace": NS}, "spec": {"replicas": value}})
        url = f"/apis/apps/v1/namespaces/{NS}/{kind_of(target)}s/{target}/scale?fieldManager={manager}"
        lab.kubectl("replace", "--raw", url, "-f", "-", f"--as={HPA_SA}", input=body)
        return
    args = ["patch", kind_of(target), target, "--subresource=scale", "--type=merge",
            "-p", '{"spec":{"replicas":%d}}' % value, "-n", NS]
    if manager:
        args.append(f"--field-manager={manager}")
    lab.kubectl(*args)


def edit(target: str, kind: str, rnd: random.Random) -> str:
    k = kind_of(target)
    if kind == "image":
        tag = rnd.choice(["3.9", "3.8", "3.7"])
        lab.kubectl("set", "image", f"{k}/{target}", f"app=registry.k8s.io/pause:{tag}", "-n", NS)
        return f"image pause:{tag}"
    if kind == "env":
        v = rnd.randint(1, 99)
        lab.kubectl("set", "env", f"{k}/{target}", f"DEBUG={v}", "-n", NS)
        return f"env DEBUG={v}"
    if kind == "label":
        v = f"person{rnd.randint(1, 99)}"
        lab.kubectl("label", k, target, f"owner={v}", "--overwrite", "-n", NS)
        return f"label owner={v}"
    if kind == "annotation":
        v = f"ticket-{rnd.randint(100, 999)}"
        lab.kubectl("annotate", k, target, f"note={v}", "--overwrite", "-n", NS)
        return f"annotation note={v}"
    mem = rnd.choice(["24Mi", "32Mi", "48Mi"])
    lab.kubectl("set", "resources", f"{k}/{target}", "-c", "app", f"--limits=memory={mem}", "-n", NS)
    return f"limits.memory {mem}"


def inject(seed: int) -> list[Event]:
    """Make 14 changes (2 per scenario) in a random but reproducible way."""
    rnd = random.Random(seed)
    hpa = HPA_TARGETS[:]
    rnd.shuffle(hpa)
    s1, s6, s7 = hpa[0:2], hpa[2:4], hpa[4:6]
    rest = [t for t in ALL if t not in s1 + s6 + s7]
    rnd.shuffle(rest)
    s2, s3, s4, s5 = rest[0:2], rest[2:4], rest[4:6], rest[6:8]

    events: list[Event] = []
    instant: list[tuple[str, str, str]] = []        # (scenario, target, truth) done immediately, in random order
    for t in s2 + s3 + s4 + s5 + s7:
        instant.append((("S2" if t in s2 else "S3" if t in s3 else "S4" if t in s4 else "S5" if t in s5 else "S7"), t, ""))
    rnd.shuffle(instant)
    for scn, t, _ in instant:
        time.sleep(rnd.uniform(0, 1.5))
        if scn == "S2":
            events.append(Event("S2", t, REAL, edit(t, rnd.choice(EDIT_KINDS), rnd)))
        elif scn == "S3":
            v = rnd.randint(3, 6)
            lab.kubectl("scale", f"{kind_of(t)}/{t}", f"--replicas={v}", "-n", NS)
            events.append(Event("S3", t, REAL, f"kubectl scale ->{v}"))
        elif scn == "S4":
            v = rnd.randint(3, 6)
            _scale_patch(t, v, manager="kube-controller-manager")
            events.append(Event("S4", t, REAL, f"fake manager ->{v}"))
        elif scn == "S5":
            v = rnd.randint(3, 6)
            _scale_patch(t, v, manager="kube-controller-manager", impersonate=True)
            events.append(Event("S5", t, REAL, f"fake manager + impersonation ->{v}"))
        else:                                       # S7 first half: a person scales (the HPA overwrites it below)
            lab.kubectl("scale", f"{kind_of(t)}/{t}", "--replicas=3", "-n", NS)

    s1_min = rnd.choice([3, 4, 5])
    for t in s1:                                    # S1: the HPA scales
        lab.set_hpa_min(t, NS, s1_min)
        events.append(Event("S1", t, EXPECTED, f"hpa min 2->{s1_min}"))
    for t in s6:                                    # S6 first half: the HPA scales
        lab.set_hpa_min(t, NS, 4)
    for t in s7:                                    # S7 second half: the HPA overwrites the person
        lab.set_hpa_min(t, NS, 5)
        events.append(Event("S7", t, EXPECTED, "person scaled to 3, then the HPA set 5"))

    for t in s1:
        _wait(t, s1_min)
    for t in s7:
        _wait(t, 5)
    for t in s6:
        _wait(t, 4)
        v = rnd.randint(6, 8)                       # S6 second half: a person scales on top of the HPA
        lab.kubectl("scale", f"{kind_of(t)}/{t}", f"--replicas={v}", "-n", NS)
        events.append(Event("S6", t, REAL, f"hpa ->4, then kubectl scale ->{v}"))
    return events


def _wait(target: str, value: int) -> None:
    if not lab.wait_replicas(target, NS, value, timeout=150, kind=kind_of(target)):
        raise RuntimeError(f"the HPA did not scale {target} to {value} in time")


def reset() -> None:
    for t in HPA_TARGETS:
        lab.set_hpa_min(t, NS, 2)
    lab.apply()
    for t in ALL:
        k = kind_of(t)
        lab.kubectl("label", k, t, "owner-", "-n", NS, check=False)
        lab.kubectl("annotate", k, t, "note-", "-n", NS, check=False)
