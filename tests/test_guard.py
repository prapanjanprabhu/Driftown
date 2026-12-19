import pytest

from driftown import audit, guard
from driftown.classifier import classify
from driftown.rules import RuleStore, candidate_id

NS = "driftown-lab"
ALL = [(NS, n) for n in ("web-01", "web-02", "web-03", "web-04", "api-01", "api-02")]


@pytest.fixture()
def cand(tmp_path, items, objects, approved, events):
    store = RuleStore(tmp_path)
    f = classify(items["web-01"], objects["web-01"], approved, events)
    for _ in range(3):
        store.record_run([f])
    return store.decide(candidate_id(f.item.address, f.item.tf_field), True)


def test_sweep_flags_writes_by_other_identities(cand, approved, events):
    alerts = guard.sweep([cand], events, approved, set(), {cand.id: ALL})
    assert sorted(a.object for a in alerts) == [f"{NS}/web-02", f"{NS}/web-03"]
    assert all(a.kind == "foreign-write" and a.who == "minikube-user" for a in alerts)


def test_sweep_ignores_the_hpa_and_terraform(cand, approved, events):
    alerts = guard.sweep([cand], events, approved, set(), {cand.id: ALL})
    assert not any("web-01" in a.object for a in alerts)      # HPA identity
    assert not any(a.audit_id == "" for a in alerts)


def test_sweep_reports_each_write_once(cand, approved, events):
    first = guard.sweep([cand], events, approved, set(), {cand.id: ALL})
    again = guard.sweep([cand], events, approved, {a.audit_id for a in first}, {cand.id: ALL})
    assert again == []


def test_sweep_only_looks_at_guarded_instances(cand, approved, events):
    assert guard.sweep([cand], events, approved, set(), {cand.id: [(NS, "web-04")]}) == []


def test_sweep_catches_plain_patch_of_replicas(cand, approved):
    line = ('{"kind":"Event","apiVersion":"audit.k8s.io/v1","stage":"ResponseComplete","auditID":"x1",'
            '"verb":"patch","user":{"username":"mallory"},"userAgent":"curl/8","objectRef":{"resource":"deployments",'
            '"namespace":"driftown-lab","name":"web-04"},"responseStatus":{"code":200},'
            '"requestObject":{"spec":{"replicas":9}},"stageTimestamp":"2026-12-19T10:00:00.000000Z"}')
    other = line.replace('{"spec":{"replicas":9}}', '{"metadata":{"labels":{"a":"b"}}}').replace('"x1"', '"x2"')
    alerts = guard.sweep([cand], audit.parse_lines([line, other]), approved_of(), set(), {cand.id: ALL})
    assert [a.who for a in alerts] == ["mallory"] and alerts[0].audit_id == "x1"


def approved_of():
    from driftown import approved as a
    return a.load()


def test_owner_check(cand, approved, objects):
    fetch = lambda kind, ns, name: objects.get(name)
    alerts = guard.check_owners([cand], approved, {cand.id: ALL}, fetch)
    got = {a.object: a.who for a in alerts}
    assert got == {f"{NS}/web-02": "kubectl.exe"}      # web-03 has the same fake name; only the audit sweep sees it


def test_body_touches():
    assert guard.body_touches({"spec": {"replicas": 3}}, ["f:spec", "f:replicas"])
    assert not guard.body_touches({"spec": {"paused": True}}, ["f:spec", "f:replicas"])
    assert not guard.body_touches({"metadata": {}}, ["f:spec", "f:replicas"])


def test_block_instances_from_terraform_state(monkeypatch, cand):
    state = {"values": {"root_module": {"resources": [
        {"address": 'kubernetes_deployment_v1.app["web-01"]', "values": {"metadata": [{"namespace": NS, "name": "web-01"}]}},
        {"address": 'kubernetes_deployment_v1.app["api-01"]', "values": {"metadata": [{"namespace": NS, "name": "api-01"}]}},
        {"address": 'kubernetes_service_v1.svc["web-01"]', "values": {"metadata": [{"namespace": NS, "name": "web-01"}]}},
    ]}}}
    monkeypatch.setattr("driftown.shell.run_json", lambda *a, **k: state)
    got = guard.block_instances("tf", [cand])
    assert got[cand.id] == [(NS, "web-01"), (NS, "api-01")]
