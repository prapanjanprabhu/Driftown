"""Convert Terraform attribute paths into Kubernetes field paths.

Terraform's Kubernetes provider writes nested blocks as lists (``spec[0]``) and
uses snake_case names. Kubernetes ``managedFields`` (FieldsV1) uses camelCase
names, ``f:<name>`` for fields and map keys, and ``k:{...}`` for list items that
are identified by a merge key, for example ``k:{"name":"app"}`` for a container.
"""
from __future__ import annotations

import json
from typing import Any

# Terraform resource type -> (API group, kind, plural resource name)
RESOURCE_KINDS: dict[str, tuple[str, str, str]] = {}
for _tf, _kind in {
    "deployment": ("apps", "Deployment", "deployments"),
    "stateful_set": ("apps", "StatefulSet", "statefulsets"),
    "daemon_set": ("apps", "DaemonSet", "daemonsets"),
    "daemonset": ("apps", "DaemonSet", "daemonsets"),
    "service": ("", "Service", "services"),
    "config_map": ("", "ConfigMap", "configmaps"),
    "secret": ("", "Secret", "secrets"),
    "namespace": ("", "Namespace", "namespaces"),
    "role": ("rbac.authorization.k8s.io", "Role", "roles"),
    "role_binding": ("rbac.authorization.k8s.io", "RoleBinding", "rolebindings"),
    "cluster_role_binding": ("rbac.authorization.k8s.io", "ClusterRoleBinding", "clusterrolebindings"),
    "network_policy": ("networking.k8s.io", "NetworkPolicy", "networkpolicies"),
}.items():
    RESOURCE_KINDS[f"kubernetes_{_tf}"] = _kind
    RESOURCE_KINDS[f"kubernetes_{_tf}_v1"] = _kind

# Blocks that hold several items: Kubernetes list name and the merge key of an item.
LIST_BLOCKS: dict[str, tuple[str, tuple[str, ...]]] = {
    "container": ("containers", ("name",)),
    "init_container": ("initContainers", ("name",)),
    "env": ("env", ("name",)),
    "env_from": ("envFrom", ()),
    "port": ("ports", ("containerPort", "protocol")),
    "volume": ("volumes", ("name",)),
    "volume_mount": ("volumeMounts", ("mountPath",)),
    "image_pull_secrets": ("imagePullSecrets", ("name",)),
    "toleration": ("tolerations", ()),
    # RBAC and network policy lists are atomic in managedFields: the whole list is one field.
    "subject": ("subjects", ()),
    "rule": ("rules", ()),
    "ingress": ("ingress", ()),
    "egress": ("egress", ()),
}
# Ports of a Service are keyed by port and protocol, not containerPort.
SERVICE_PORT_KEY = ("port", "protocol")

# Names that are not plain camelCase in Kubernetes.
RENAMES = {
    "cluster_ip": "clusterIP",
    "cluster_ips": "clusterIPs",
    "external_ips": "externalIPs",
    "load_balancer_ip": "loadBalancerIP",
    "host_ip": "hostIP",
    "pod_ip": "podIP",
}

# Attributes that exist only in Terraform or are set by the API server.
TF_ONLY = {"id", "timeouts", "wait_for_rollout", "wait_for_load_balancer", "wait_for", "status"}
SERVER_SET_METADATA = {"generation", "resource_version", "uid"}


def camel(name: str) -> str:
    if name in RENAMES:
        return RENAMES[name]
    head, *rest = name.split("_")
    return head + "".join(p[:1].upper() + p[1:] for p in rest)


def snake(name: str) -> str:
    out = []
    for ch in name:
        if ch.isupper():
            out.append("_" + ch.lower())
        else:
            out.append(ch)
    return "".join(out)


def is_tf_only(path: list[Any]) -> bool:
    if not path:
        return False
    if path[0] in TF_ONLY:
        return True
    return len(path) >= 3 and path[0] == "metadata" and path[2] in SERVER_SET_METADATA


def tf_path_str(path: list[Any]) -> str:
    """Render a path the way Terraform writes it, e.g. ``spec[0].replicas``."""
    out = ""
    in_map = False
    for p in path:
        if isinstance(p, int):
            out += f"[{p}]"
        elif in_map:
            out += f'["{p}"]'
        else:
            out += ("." if out else "") + str(p)
        in_map = False
    return out


def merge_key(item: dict, keys: tuple[str, ...]) -> dict:
    key = {}
    for k in keys:
        v = item.get(snake(k))
        if v is None and k == "protocol":
            v = "TCP"
        key[k] = v
    return key


def key_token(key: dict) -> str:
    return "k:" + json.dumps(key, separators=(",", ":"), sort_keys=True)


class PathError(ValueError):
    """The Terraform path does not fit the object it came from."""


def to_k8s(tf_path: list[Any], root: dict) -> list[str]:
    """Return FieldsV1 tokens such as ``['f:spec', 'f:replicas']``."""
    tokens: list[str] = []
    cur: Any = root
    state = "block"  # block: Terraform object; map: free-form map attribute
    parent_k8s = ""
    i = 0
    while i < len(tf_path):
        key = tf_path[i]
        if state == "map":
            tokens.append(f"f:{key}")
            break
        if not isinstance(cur, dict) or isinstance(key, int):
            raise PathError(f"unexpected {key!r} at {tf_path_str(tf_path[:i])}")
        val = cur.get(key)
        name = camel(key)
        if isinstance(val, list) and val and all(isinstance(x, dict) for x in val) and key not in TF_ONLY:
            if key in LIST_BLOCKS:
                k8s_name, keys = LIST_BLOCKS[key]
                if key == "port" and parent_k8s == "spec" and "containerPort" not in [camel(k) for k in val[0]]:
                    keys = SERVICE_PORT_KEY
                tokens.append(f"f:{k8s_name}")
                if i + 1 < len(tf_path) and isinstance(tf_path[i + 1], int):
                    idx = tf_path[i + 1]
                    if idx >= len(val):
                        raise PathError(f"index {idx} out of range at {tf_path_str(tf_path[:i + 1])}")
                    if not keys:
                        break  # atomic list: the whole list is one field
                    tokens.append(key_token(merge_key(val[idx], keys)))
                    cur, state, parent_k8s = val[idx], "block", k8s_name
                    i += 2
                    continue
                break
            # Single nested block, e.g. spec[0]: drop the index.
            tokens.append(f"f:{name}")
            if i + 1 < len(tf_path) and isinstance(tf_path[i + 1], int):
                i += 1
            cur, state, parent_k8s = val[0], "block", name
        elif isinstance(val, dict):
            tokens.append(f"f:{name}")
            cur, state = val, "map"
        else:
            tokens.append(f"f:{name}")
            break  # scalar, or a list of scalars (atomic)
        i += 1
    return tokens


def readable(tokens: list[str]) -> str:
    """``['f:spec','f:template','k:{"name":"app"}']`` -> ``.spec.template[name=app]``"""
    out = ""
    for t in tokens:
        if t.startswith("k:"):
            key = json.loads(t[2:])
            out += "[" + ",".join(f"{k}={v}" for k, v in key.items()) + "]"
        else:
            out += "." + t[2:]
    return out or "."


def parse_readable(field: str) -> list[str]:
    """Inverse of :func:`readable` for simple paths (fields, map keys and ``[k=v]`` items)."""
    tokens: list[str] = []
    i = 0
    while i < len(field):
        if field[i] == ".":
            j = i + 1
            while j < len(field) and field[j] not in ".[":
                j += 1
            tokens.append("f:" + field[i + 1:j])
            i = j
        elif field[i] == "[":
            j = field.index("]", i)
            key = {}
            for part in field[i + 1:j].split(","):
                k, v = part.split("=", 1)
                key[k] = int(v) if v.isdigit() else v
            tokens.append(key_token(key))
            i = j + 1
        else:
            raise PathError(f"cannot parse field {field!r}")
    return tokens


def kind_info(kind: str) -> tuple[str, str]:
    """(API group, plural resource name) for a kind such as ``Deployment``."""
    for group, k, resource in RESOURCE_KINDS.values():
        if k == kind:
            return group, resource
    raise KeyError(f"unknown kind {kind!r}")
