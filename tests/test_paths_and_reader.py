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
