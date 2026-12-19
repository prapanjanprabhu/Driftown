import copy

from driftown.classifier import EXPECTED, REAL, REVIEW, classify


def run(items, objects, approved, events, name, identity=True):
    return classify(items[name], objects[name], approved, events, identity)


def test_hpa_is_expected(items, objects, approved, events):
    f = run(items, objects, approved, events, "web-01")
    assert f.verdict == EXPECTED and f.rule.id == "hpa-deployment-replicas"


def test_kubectl_scale_is_real(items, objects, approved, events):
    assert run(items, objects, approved, events, "web-02").verdict == REAL


def test_fake_manager_name_is_real_with_identity_check(items, objects, approved, events):
    f = run(items, objects, approved, events, "web-03")
    assert f.verdict == REAL and "minikube-user" in f.reason


def test_fake_manager_name_is_missed_without_identity_check(items, objects, approved, events):
    """This is the weakness the identity check fixes (B3 vs B4)."""
    assert run(items, objects, approved, events, "web-03", identity=False).verdict == EXPECTED


def test_person_changes_are_real(items, objects, approved, events):
    for name in ("api-01", "api-02", "api-03"):
        assert run(items, objects, approved, events, name).verdict == REAL


def test_approved_name_without_audit_record_needs_review(items, objects, approved):
    assert classify(items["web-01"], objects["web-01"], approved, [], True).verdict == REVIEW
    assert classify(items["web-01"], objects["web-01"], approved, None, True).verdict == REVIEW


def test_approved_name_with_wrong_subresource_is_real(items, objects, approved, events):
    obj = copy.deepcopy(objects["web-01"])
    for m in obj["metadata"]["managedFields"]:
        m.pop("subresource", None) if m["manager"] == "kube-controller-manager" and "f:replicas" in m["fieldsV1"].get("f:spec", {}) else None
    assert classify(items["web-01"], obj, approved, events, False).verdict == REAL


def test_missing_object_and_unmapped_path_need_review(items, approved, events):
    assert classify(items["web-01"], None, approved, events).verdict == REVIEW
    bad = copy.copy(items["web-01"]); bad.tokens = []
    assert classify(bad, {}, approved, events).verdict == REVIEW


def test_removed_field_needs_review(items, objects, approved, events):
    obj = copy.deepcopy(objects["api-02"])
    obj["metadata"]["managedFields"] = [m for m in obj["metadata"]["managedFields"] if m["manager"] != "kubectl-label"]
    assert classify(items["api-02"], obj, approved, events).verdict == REVIEW


def test_unapproved_owner_wins_over_approved_one(items, objects, approved, events):
    obj = copy.deepcopy(objects["web-01"])
    extra = copy.deepcopy(obj["metadata"]["managedFields"][0]); extra["manager"] = "someone"
    obj["metadata"]["managedFields"].append(extra)
    assert classify(items["web-01"], obj, approved, events).verdict == REAL


def test_hpa_impersonation_is_real(items, objects, approved, events):
    """An admin who impersonates the HPA is recorded as the admin, so the fake name is still caught."""
    import dataclasses
    imp = dataclasses.replace(next(e for e in events if e.name == "web-01" and e.subresource == "scale"),
                              user="minikube-user", impersonated="system:serviceaccount:kube-system:horizontal-pod-autoscaler")
    f = classify(items["web-01"], objects["web-01"], approved, [imp])
    assert f.verdict == REAL and "impersonating" in f.reason
