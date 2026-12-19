from driftown import severity as s


def test_author_suggestions():
    assert s.severity_of("RoleBinding", ".subjects") == s.CRITICAL
    assert s.severity_of("ClusterRoleBinding", ".roleRef") == s.CRITICAL
    assert s.severity_of("NetworkPolicy", ".spec.ingress") == s.HIGH
    assert s.severity_of("Deployment", ".metadata.labels.owner") == s.LOW
    assert s.severity_of("Service", ".metadata.annotations.note") == s.LOW


def test_driftown_choices():
    assert s.severity_of("Deployment", ".spec.template.spec.containers[name=app].image") == s.HIGH
    assert s.severity_of("Deployment", ".spec.template.spec.containers[name=app].env[name=X]") == s.MEDIUM
    assert s.severity_of("Deployment", ".spec.replicas") == s.MEDIUM
    assert s.severity_of("Secret", ".data.key") == s.HIGH


def test_severity_of_item(items):
    assert s.severity(items["api-01"]) == s.HIGH
    assert s.severity(items["api-02"]) == s.LOW
