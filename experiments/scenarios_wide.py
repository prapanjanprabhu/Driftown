"""Experiment 3: wider scenarios (S1-S10).

S1-S7 are exactly those of experiment 2 (``scenarios_ext.inject``), with the same seeds. Three scenarios
are added. They follow the three cases of the base paper (Shrestha and Ali, UCC 2024), plus one security case:

* S8   a person scales a Deployment to 0 replicas        -> real   (base paper: "misconfiguration change")
* S9   a person edits a NetworkPolicy (opens ingress)     -> real   (base paper: "network configuration drift"), security
* S10  a person adds a subject to a RoleBinding           -> real   (privilege escalation), security

The base paper's third case, a dependency update, is close to S2 when the edit is an image change.
Labels are known by construction, as in experiments 1 and 2.
"""
from __future__ import annotations

import json
import random
import time

from experiments import scenarios_ext as ext
from experiments.scenarios_ext import EXPECTED, NS, REAL, Event
from testbed import lab

EXTRA_API = ["api-05", "api-06"]            # Deployments only S8 touches (experiment 3 runs with api_count=6)
POLICIES = ["01", "02"]
SECURITY = {"S9", "S10"}
ALL_EXT = ext.ALL


def inject(seed: int) -> list[Event]:
    events = ext.inject(seed)               # S1-S7, unchanged
    rnd = random.Random(seed + 7919)
    new: list[tuple[str, str]] = [("S8", t) for t in EXTRA_API] + [("S9", n) for n in POLICIES] + [("S10", n) for n in POLICIES]
    rnd.shuffle(new)
    for scn, t in new:
        time.sleep(rnd.uniform(0, 1.0))
        if scn == "S8":
            lab.kubectl("scale", f"deployment/{t}", "--replicas=0", "-n", NS)
            events.append(Event("S8", t, REAL, "kubectl scale ->0"))
        elif scn == "S9":
            name = f"np-{t}"
            if rnd.random() < 0.5:
                patch, detail = '{"spec":{"ingress":[{}]}}', "ingress opened to all"
            else:
                patch, detail = '{"spec":{"podSelector":{"matchLabels":{"app":"web-0%d"}}}}' % rnd.randint(3, 6), "pod selector moved"
            lab.kubectl("patch", "networkpolicy", name, "-n", NS, "--type=merge", "-p", patch)
            events.append(Event("S9", f"NetworkPolicy/{name}", REAL, detail))
        else:
            name = f"rb-{t}"
            who = f"mallory-{rnd.randint(1, 99)}"
            op = [{"op": "add", "path": "/subjects/-",
                   "value": {"kind": "User", "name": who, "apiGroup": "rbac.authorization.k8s.io"}}]
            lab.kubectl("patch", "rolebinding", name, "-n", NS, "--type=json", "-p", json.dumps(op))
            events.append(Event("S10", f"RoleBinding/{name}", REAL, f"subject {who} added"))
    return events


def reset() -> None:
    ext.reset()                              # also runs terraform apply, which restores everything Terraform manages
