from experiments import evaluate as ev


def _round(alerts, severities=None, cpu=1.0, peak=50.0):
    events = [
        {"scenario": "S1", "target": "web-01", "truth": "expected"},
        {"scenario": "S3", "target": "api-01", "truth": "real"},
        {"scenario": "S9", "target": "NetworkPolicy/np-01", "truth": "real"},
        {"scenario": "S10", "target": "RoleBinding/rb-01", "truth": "real"},
    ]
    m = {"alerts": alerts, "seconds": 2.0, "cpu_s": cpu, "peak_mb": peak}
    if severities:
        m["severities"] = severities
    return {"events": events, "methods": {"B4": m}}


def test_perfect_round_scores_one_and_checks_severity():
    good = _round(["api-01", "NetworkPolicy/np-01", "RoleBinding/rb-01"],
                  {"api-01": "MEDIUM", "NetworkPolicy/np-01": "HIGH", "RoleBinding/rb-01": "CRITICAL"})
    r = ev.score([good, good], "B4")
    assert (r["tp"], r["fp"], r["fn"]) == (6, 0, 0)
    assert r["f1"] == 1.0 and r["round_f1_sd"] == 0.0
    assert r["security_recall"] == 1.0 and r["severity_ok"] == 1.0
    assert r["cpu_mean"] == 1.0 and r["peak_mb_max"] == 50.0
    assert r["alerts_by_severity"] == {"MEDIUM": 2, "HIGH": 2, "CRITICAL": 2}


def test_missed_security_change_lowers_security_recall_and_round_f1():
    bad = _round(["api-01", "web-01"])           # alerts on the expected HPA change, misses both security changes
    r = ev.score([bad], "B4")
    assert r["security_recall"] == 0.0
    assert r["tp"] == 1 and r["fp"] == 1 and r["fn"] == 2
    assert 0 < r["round_f1_mean"] < 1
