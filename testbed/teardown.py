"""Remove the test workloads and stop Minikube.

Run from the repository root:  python -m testbed.teardown [--delete-cluster]
"""
from __future__ import annotations

import argparse

from driftown.shell import run
from testbed import lab


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--delete-cluster", action="store_true", help="delete the Minikube cluster instead of stopping it")
    a = ap.parse_args(argv)
    lab.terraform("destroy", "-auto-approve", "-input=false", "-no-color")
    run(["minikube", "delete" if a.delete_cluster else "stop", "-p", lab.PROFILE])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
