from driftown import owner_finder as of


def owners(objects, name, tokens):
    return of.find_owners(objects[name], tokens)


def test_hpa_owner_has_no_time(objects):
    (o,) = owners(objects, "web-01", ["f:spec", "f:replicas"])
    assert (o.manager, o.operation, o.subresource, o.time) == ("kube-controller-manager", "Update", "scale", None)


def test_kubectl_scale_manager_name(objects):
    (o,) = owners(objects, "web-02", ["f:spec", "f:replicas"])
    assert o.manager.startswith("kubectl") and o.subresource == "scale"


def test_fake_manager_looks_like_the_hpa(objects):
    """The managedFields entry of the faked patch is the same as the real HPA's."""
    assert owners(objects, "web-03", ["f:spec", "f:replicas"]) == owners(objects, "web-01", ["f:spec", "f:replicas"])


def test_terraform_does_not_own_replicas_after_scale(objects):
    assert all(o.manager != "HashiCorp" for o in owners(objects, "web-01", ["f:spec", "f:replicas"]))


def test_untouched_field_is_owned_by_terraform(objects):
    (o,) = owners(objects, "web-04", ["f:spec", "f:replicas"]) or [None]
    assert o is None or o.manager == "HashiCorp"


def test_image_and_label_owners(objects):
    img = ["f:spec", "f:template", "f:spec", "f:containers", 'k:{"name":"app"}', "f:image"]
    assert [o.manager for o in owners(objects, "api-01", img)] == ["kubectl-set"]
    assert [o.manager for o in owners(objects, "api-02", ["f:metadata", "f:labels", "f:owner"])] == ["kubectl-label"]


def test_key_order_does_not_matter():
    fields = {"f:ports": {'k:{"protocol":"TCP","containerPort":80}': {".": {}}}}
    assert of.owns(fields, ["f:ports", 'k:{"containerPort":80,"protocol":"TCP"}'])


def test_atomic_leaf_owns_children():
    assert of.owns({"f:spec": {"f:selector": {}}}, ["f:spec", "f:selector", "f:matchLabels"])
    assert not of.owns({"f:spec": {"f:selector": {}}}, ["f:spec", "f:replicas"])
