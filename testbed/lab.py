"""Shared helpers for the Minikube testbed."""
from __future__ import annotations

import os
import time
from pathlib import Path

from driftown.shell import CommandError, run, run_json

ROOT = Path(__file__).resolve().parent.parent
TF_DIR = ROOT / "testbed" / "terraform"
POLICY = ROOT / "testbed" / "audit-policy.yaml"
# Own Minikube profile, so an existing cluster is never touched. A second cluster (for example a
# different Kubernetes version) is selected with DRIFTOWN_PROFILE; it gets its own Terraform
# workspace, so the two clusters never share state.
PROFILE = os.environ.get("DRIFTOWN_PROFILE", "driftown")
CONTEXT = PROFILE
if PROFILE != "driftown":
    os.environ["TF_WORKSPACE"] = PROFILE        # the workspace name is also the kubeconfig context


def kubectl(*args: str, input: str | None = None, check: bool = True) -> str:
    # Always pin the context so the scripts never touch another cluster.
    return run(["kubectl", "--context", CONTEXT, *args], input=input, check=check)


def terraform(*args: str) -> str:
    return run(["terraform", f"-chdir={TF_DIR}", *args])


def outputs() -> dict:
    raw = run_json(["terraform", f"-chdir={TF_DIR}", "output", "-json"])
    return {k: v["value"] for k, v in raw.items()}


def apply() -> None:
    """Bring every Terraform-managed object back to the code."""
    terraform("apply", "-auto-approve", "-input=false", "-no-color")


def wait_for_api(timeout: float = 180) -> None:
    end = time.time() + timeout
    while True:
        try:
            if kubectl("get", "--raw=/readyz").strip() == "ok":
                return
        except CommandError:
            pass
        if time.time() > end:
            raise TimeoutError("the Kubernetes API did not become ready")
        time.sleep(3)


def hpa_manifest(names: list[str], namespace: str, min_replicas: int, max_replicas: int = 10,
                 kind: str = "Deployment") -> str:
    docs = []
    for name in names:
        docs.append(f"""apiVersion: autoscaling/v2
kind: HorizontalPodAutoscaler
metadata:
  name: {name}
  namespace: {namespace}
  labels:
    app: {name}
spec:
  scaleTargetRef:
    apiVersion: apps/v1
    kind: {kind}
    name: {name}
  minReplicas: {min_replicas}
  maxReplicas: {max_replicas}
  metrics:
    - type: Resource
      resource:
        name: cpu
        target:
          type: Utilization
          averageUtilization: 80
""")
    return "---\n".join(docs)


def set_hpa_min(name: str, namespace: str, minimum: int) -> None:
    kubectl("patch", "hpa", name, "-n", namespace, "--type=merge",
            "-p", '{"spec":{"minReplicas":%d}}' % minimum)


def replicas(name: str, namespace: str, kind: str = "deployment") -> int:
    return int(kubectl("get", kind, name, "-n", namespace, "-o", "jsonpath={.spec.replicas}"))


def wait_replicas(name: str, namespace: str, expected: int, timeout: float = 90, kind: str = "deployment") -> bool:
    end = time.time() + timeout
    while time.time() < end:
        if replicas(name, namespace, kind) == expected:
            return True
        time.sleep(2)
    return False
