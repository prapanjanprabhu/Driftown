from driftown import paths


def test_replicas_path(items):
    i = items["web-01"]
    assert i.tf_field == "spec[0].replicas"
    assert i.tokens == ["f:spec", "f:replicas"]
    assert i.field == ".spec.replicas"
    assert (i.before, i.after) == ("2", "4")


def test_container_image_uses_merge_key(items):
    i = items["api-01"]
    assert i.tokens == ["f:spec", "f:template", "f:spec", "f:containers", 'k:{"name":"app"}', "f:image"]
    assert i.field == ".spec.template.spec.containers[name=app].image"


def test_label_and_env(items):
    assert items["api-02"].tokens == ["f:metadata", "f:labels", "f:owner"]
    assert items["api-03"].tokens[-2:] == ["f:env", 'k:{"name":"DEBUG"}']


def test_one_item_per_changed_field(items):
    assert sorted(items) == ["api-01", "api-02", "api-03", "web-01", "web-02", "web-03"]


def test_readable_roundtrip():
    for tokens in (["f:spec", "f:replicas"], ["f:metadata", "f:labels", "f:owner"],
                   ["f:spec", "f:containers", 'k:{"name":"app"}', "f:image"]):
        assert paths.parse_readable(paths.readable(tokens)) == tokens


def test_camel_and_tf_path():
    assert paths.camel("cluster_ip") == "clusterIP"
    assert paths.camel("revision_history_limit") == "revisionHistoryLimit"
    assert paths.tf_path_str(["spec", 0, "replicas"]) == "spec[0].replicas"


def test_rolebinding_and_networkpolicy_kinds():
    assert paths.kind_info("RoleBinding") == ("rbac.authorization.k8s.io", "rolebindings")
    assert paths.kind_info("NetworkPolicy") == ("networking.k8s.io", "networkpolicies")


def test_rolebinding_subjects_are_one_atomic_field():
    root = {"role_ref": [{"kind": "Role", "name": "reader"}],
            "subject": [{"kind": "User", "name": "dev-01"}, {"kind": "User", "name": "mallory"}]}
    assert paths.to_k8s(["subject", 1, "name"], root) == ["f:subjects"]
    assert paths.to_k8s(["role_ref", 0, "name"], root) == ["f:roleRef", "f:name"]


def test_networkpolicy_selector_and_ingress():
    root = {"spec": [{"pod_selector": [{"match_labels": {"app": "web-01"}}],
                      "ingress": [{"from": [{"pod_selector": [{"match_labels": {"app": "api-01"}}]}]}],
                      "policy_types": ["Ingress"]}]}
    assert paths.to_k8s(["spec", 0, "pod_selector", 0, "match_labels", "app"], root) == \
        ["f:spec", "f:podSelector", "f:matchLabels", "f:app"]
    assert paths.to_k8s(["spec", 0, "ingress", 0, "from", 0], root) == ["f:spec", "f:ingress"]
    assert paths.to_k8s(["spec", 0, "policy_types"], root) == ["f:spec", "f:policyTypes"]
