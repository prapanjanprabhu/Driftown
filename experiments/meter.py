"""Measure the CPU time and peak memory of one step, including the programs it starts.

    with Meter(include_self=False) as m:
        run_terraform_plan()
    m.cpu_s, m.peak_mb

The meter samples the process tree every 50 ms with psutil. Two limits, both small for the
steps measured here (seconds long):

* a program that starts and ends between two samples is missed;
* CPU time of a program that ends is the last value seen, so up to one sample interval is lost.

``include_self=True`` also counts this Python process (its CPU time over the step and its whole
resident memory). Use it for DriftOwn's own code; use ``False`` for programs the harness only
starts, such as terraform or tfdrift.
"""
from __future__ import annotations

import os
import threading
import time

import psutil

INTERVAL = 0.05


class Meter:
    def __init__(self, include_self: bool = False) -> None:
        self.include_self = include_self
        self.cpu_s = 0.0
        self.peak_mb = 0.0
        self._me = psutil.Process(os.getpid())
        self._stop = threading.Event()
        self._cpu: dict[int, float] = {}
        self._thread: threading.Thread | None = None

    def _sample(self) -> None:
        rss = 0
        procs = list(self._me.children(recursive=True))
        if self.include_self:
            procs.append(self._me)
        for p in procs:
            try:
                t = p.cpu_times()
                rss += p.memory_info().rss
                if p.pid != self._me.pid:
                    self._cpu[p.pid] = max(self._cpu.get(p.pid, 0.0), t.user + t.system)
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                continue
        self.peak_mb = max(self.peak_mb, rss / 1048576)

    def _loop(self) -> None:
        while not self._stop.is_set():
            self._sample()
            time.sleep(INTERVAL)

    def __enter__(self) -> "Meter":
        t = self._me.cpu_times()
        self._self_start = t.user + t.system
        self._thread = threading.Thread(target=self._loop, daemon=True)
        self._thread.start()
        return self

    def __exit__(self, *exc) -> None:
        self._sample()
        self._stop.set()
        if self._thread:
            self._thread.join()
        total = sum(self._cpu.values())
        if self.include_self:
            t = self._me.cpu_times()
            total += (t.user + t.system) - self._self_start
        self.cpu_s = total
