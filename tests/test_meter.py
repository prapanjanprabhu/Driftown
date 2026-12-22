import subprocess
import sys

from experiments.meter import Meter


def test_meter_sees_child_cpu_and_memory():
    code = "x = bytearray(60*1024*1024); s = 0\nfor i in range(3_000_000): s += i\n"
    with Meter() as m:
        subprocess.run([sys.executable, "-c", code], check=True)
    assert m.peak_mb > 40            # the child held about 60 MB
    assert m.cpu_s > 0.05


def test_meter_without_children_reports_nothing_unless_self_is_included():
    with Meter() as quiet:
        sum(range(2_000_000))
    with Meter(include_self=True) as loud:
        sum(range(2_000_000))
    assert quiet.cpu_s == 0.0
    assert loud.cpu_s > 0.0 and loud.peak_mb > 10
