from driftown import classifier
from driftown.classifier import Finding
from driftown.rules import RuleStore, block_of, candidate_id


def expected(items, objects, approved, events, name="web-01"):
    return classifier.classify(items[name], objects[name], approved, events)


def real(items, objects, approved, events, name="web-03"):
    return classifier.classify(items[name], objects[name], approved, events)


def test_block_of():
    assert block_of('kubernetes_deployment_v1.app["web-01"]') == "kubernetes_deployment_v1.app"
    assert candidate_id('kubernetes_deployment_v1.app["web-01"]', "spec[0].replicas") == \
        "kubernetes_deployment_v1.app::spec[0].replicas"


def test_proposal_after_k_expected_runs(tmp_path, items, objects, approved, events):
    store = RuleStore(tmp_path)
    f = expected(items, objects, approved, events)
    assert store.record_run([f], k=3) == [] and store.record_run([f], k=3) == []
    (new,) = store.record_run([f], k=3)
    assert new.status == "proposed" and new.streak == 3
    assert "ignore_changes = [spec[0].replicas]" in new.hcl()
    assert store.record_run([f], k=3) == []            # proposed once


def test_real_drift_resets_the_streak(tmp_path, items, objects, approved, events):
    store = RuleStore(tmp_path)
    good = expected(items, objects, approved, events)
    bad = real(items, objects, approved, events)       # same block and field, another instance
    store.record_run([good]); store.record_run([good])
    store.record_run([good, bad])                       # a bad instance in the run: not counted, streak reset
    assert store.candidates[candidate_id(good.item.address, good.item.tf_field)].streak == 0
    assert store.record_run([good]) == []


def test_other_verdicts_never_count(tmp_path, items, objects, approved, events):
    store = RuleStore(tmp_path)
    for _ in range(5):
        store.record_run([real(items, objects, approved, events)])
    assert not store.candidates


def test_approve_flow_and_persistence(tmp_path, items, objects, approved, events):
    store = RuleStore(tmp_path)
    f = expected(items, objects, approved, events)
    for _ in range(3):
        store.record_run([f])
    cid = candidate_id(f.item.address, f.item.tf_field)
    store.decide(cid, True)
    again = RuleStore(tmp_path)
    assert again.candidates[cid].status == "approved"
    assert again.by_status("approved")[0].identities == list(f.rule.identities)


def test_cannot_approve_unproposed(tmp_path, items, objects, approved, events):
    store = RuleStore(tmp_path)
    f = expected(items, objects, approved, events)
    store.record_run([f])
    import pytest
    with pytest.raises(ValueError):
        store.decide(candidate_id(f.item.address, f.item.tf_field), True)
