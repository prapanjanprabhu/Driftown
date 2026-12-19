"""Small helpers for running terraform, kubectl and minikube."""
from __future__ import annotations

import json
import shutil
import subprocess
from typing import Any, Sequence


class CommandError(RuntimeError):
    """A command returned a non-zero exit code."""


def run(args: Sequence[str], cwd: str | None = None, input: str | None = None, check: bool = True) -> str:
    """Run a command and return its standard output as text."""
    exe = shutil.which(args[0]) or args[0]
    proc = subprocess.run(
        [exe, *args[1:]], cwd=cwd, input=input, capture_output=True,
        text=True, encoding="utf-8", errors="replace",
    )
    if check and proc.returncode != 0:
        detail = (proc.stderr or proc.stdout).strip()
        raise CommandError(f"{' '.join(args)} failed with code {proc.returncode}: {detail[-2000:]}")
    return proc.stdout


def run_json(args: Sequence[str], cwd: str | None = None) -> Any:
    """Run a command that prints JSON and return the parsed value."""
    return json.loads(run(args, cwd=cwd))
