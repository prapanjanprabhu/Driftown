from driftown import audit

HPA = "system:serviceaccount:kube-system:horizontal-pod-autoscaler"


def find(events, name, sub, near=None):
    return audit.find_write(events, "deployments", "driftown-lab", name, sub, near=near)


def test_parse_skips_log_noise(events):
    assert len(events) == 18
    assert audit.parse_lines(["I1219 12:24:42 options.go:263] hello", "{not json", ""]) == []


def test_hpa_write_identity(events):
    assert find(events, "web-01", "scale").user == HPA


def test_person_write_identity(events):
    assert find(events, "web-03", "scale").user == "minikube-user"   # the faked manager name
    assert find(events, "web-02", "scale").user == "minikube-user"


def test_subresource_must_match(events):
    assert find(events, "web-01", None).verb == "create"   # Terraform's create, not the HPA write


def test_nothing_found(events):
    assert find(events, "web-04", "scale") is None


def test_near_time_window(events):
    ev = find(events, "web-02", "scale")
    assert find(events, "web-02", "scale", near="2026-12-18T12:32:36Z").audit_id == ev.audit_id
    assert find(events, "web-02", "scale", near="2026-12-18T14:00:00Z") is None


def test_parse_time_formats():
    a = audit.parse_time("2026-12-18T12:32:48.941457Z")
    b = audit.parse_time("2026-12-18T12:32:48Z")
    assert 0.9 < (a - b).total_seconds() < 1.0


def test_impersonation_is_recorded_and_user_stays_the_real_caller():
    line = ('{"kind":"Event","apiVersion":"audit.k8s.io/v1","stage":"ResponseComplete","auditID":"i1","verb":"patch",'
            '"user":{"username":"minikube-user"},"impersonatedUser":{"username":"' + HPA + '"},'
            '"userAgent":"kubectl.exe/v1","objectRef":{"resource":"deployments","namespace":"n","name":"d","subresource":"scale"},'
            '"responseStatus":{"code":200},"stageTimestamp":"2026-12-19T10:00:00.000000Z"}')
    (ev,) = audit.parse_lines([line])
    assert ev.user == "minikube-user" and ev.impersonated == HPA
    assert "impersonating" in ev.short()
