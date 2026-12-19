"""Start the DriftOwn testbed.

1. Minikube with the API audit log turned on.
2. Terraform creates the test workloads.
3. HPAs are added for the web Deployments, outside Terraform.

Run from the repository root:  python -m testbed.setup
"""
from __future__ import annotations

import argparse
import os
import shutil
import subprocess
from pathlib import Path

from driftown.shell import run
from testbed import lab


def install_policy() -> Path:
    # Minikube copies everything under $MINIKUBE_HOME/files into the node at start.
    home = Path(os.environ.get("MINIKUBE_HOME", Path.home() / ".minikube"))
    dest = home / "files" / "etc" / "ssl" / "certs" / "audit-policy.yaml"
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(lab.POLICY, dest)
    return dest


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--driver", default="docker")
    ap.add_argument("--memory", default="3072", help="MB of RAM for Minikube")
    ap.add_argument("--cpus", default="2")
    ap.add_argument("--kubernetes-version", default=None)
    ap.add_argument("--skip-start", action="store_true", help="use the Minikube cluster that is already running")
    a = ap.parse_args(argv)

    if not a.skip_start:
        print("[1/4] Installing the audit policy:", install_policy())
        print("[2/4] Starting Minikube with audit logging (this can take a few minutes)")
        cmd = ["minikube", "start", "-p", lab.PROFILE, f"--driver={a.driver}", f"--memory={a.memory}", f"--cpus={a.cpus}",
               "--extra-config=apiserver.audit-policy-file=/etc/ssl/certs/audit-policy.yaml",
               "--extra-config=apiserver.audit-log-path=-"]
        if a.kubernetes_version:
            cmd.append(f"--kubernetes-version={a.kubernetes_version}")
        run(cmd)
    lab.wait_for_api()

    print("[3/4] Creating the workloads with Terraform")
    lab.terraform("init", "-input=false", "-no-color")
    if lab.PROFILE != "driftown":      # a second cluster keeps its own Terraform state in its own workspace
        env = {k: v for k, v in os.environ.items() if k != "TF_WORKSPACE"}
        subprocess.run(["terraform", f"-chdir={lab.TF_DIR}", "workspace", "new", lab.PROFILE],
                       env=env, capture_output=True, text=True)
    lab.apply()
    out = lab.outputs()

    print("[4/4] Adding HPAs for", ", ".join(out["web_deployments"]))
    manifest = lab.hpa_manifest(out["web_deployments"], out["namespace"], int(out["base_replicas"]))
    lab.kubectl("apply", "-f", "-", input=manifest)

    logs = lab.kubectl("logs", "-n", "kube-system", "-l", "component=kube-apiserver", "--tail=-1")
    if '"audit.k8s.io/v1"' not in logs:
        print("WARNING: no audit events found in the API server log. Check the audit flags.")
        return 1
    print("Testbed ready. Namespace:", out["namespace"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
