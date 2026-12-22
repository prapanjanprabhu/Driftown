# Test workloads managed by Terraform. The HPAs for the web Deployments are
# created outside Terraform by testbed/setup.py, as a platform team would do.

locals {
  web  = toset([for i in range(1, var.web_count + 1) : format("web-%02d", i)])
  api  = toset([for i in range(1, var.api_count + 1) : format("api-%02d", i)])
  apps = setunion(local.web, local.api)
  db   = toset([for i in range(1, var.statefulset_count + 1) : format("db-%02d", i)])
  pol  = toset([for i in range(1, var.policy_count + 1) : format("%02d", i)])
}

resource "kubernetes_namespace_v1" "lab" {
  metadata {
    name = var.namespace
  }
}

resource "kubernetes_config_map_v1" "config" {
  for_each = local.apps

  metadata {
    name      = "${each.key}-config"
    namespace = kubernetes_namespace_v1.lab.metadata[0].name
    labels    = { app = each.key }
  }

  data = {
    LOG_LEVEL = "info"
  }
}

resource "kubernetes_deployment_v1" "app" {
  for_each = local.apps

  metadata {
    name      = each.key
    namespace = kubernetes_namespace_v1.lab.metadata[0].name
    labels = {
      app  = each.key
      tier = contains(local.web, each.key) ? "web" : "api"
    }
  }

  spec {
    replicas = var.base_replicas

    selector {
      match_labels = { app = each.key }
    }

    template {
      metadata {
        labels = { app = each.key }
      }

      spec {
        container {
          name  = "app"
          image = var.image

          env {
            name = "LOG_LEVEL"
            value_from {
              config_map_key_ref {
                name = kubernetes_config_map_v1.config[each.key].metadata[0].name
                key  = "LOG_LEVEL"
              }
            }
          }

          resources {
            requests = { cpu = "5m", memory = "8Mi" }
            limits   = { memory = "16Mi" }
          }
        }
      }
    }
  }

  wait_for_rollout = false
}

resource "kubernetes_service_v1" "svc" {
  for_each = local.apps

  metadata {
    name      = each.key
    namespace = kubernetes_namespace_v1.lab.metadata[0].name
    labels    = { app = each.key }
  }

  spec {
    selector = { app = each.key }

    port {
      port        = 80
      target_port = 8080
    }
  }
}

# Second workload kind for experiment 2. db-01 and db-02 get an HPA outside Terraform.
resource "kubernetes_stateful_set_v1" "db" {
  for_each = local.db

  metadata {
    name      = each.key
    namespace = kubernetes_namespace_v1.lab.metadata[0].name
    labels    = { app = each.key, tier = "db" }
  }

  spec {
    replicas     = var.base_replicas
    service_name = each.key

    selector {
      match_labels = { app = each.key }
    }

    template {
      metadata {
        labels = { app = each.key }
      }

      spec {
        container {
          name  = "app"
          image = var.image

          resources {
            requests = { cpu = "5m", memory = "8Mi" }
            limits   = { memory = "16Mi" }
          }
        }
      }
    }
  }

  wait_for_rollout = false
}

# Access and network policy objects for experiment 3 (security scenarios).
resource "kubernetes_role_v1" "reader" {
  count = var.policy_count > 0 ? 1 : 0

  metadata {
    name      = "reader"
    namespace = kubernetes_namespace_v1.lab.metadata[0].name
  }

  rule {
    api_groups = [""]
    resources  = ["pods"]
    verbs      = ["get", "list"]
  }
}

resource "kubernetes_role_binding_v1" "rb" {
  for_each = local.pol

  metadata {
    name      = "rb-${each.key}"
    namespace = kubernetes_namespace_v1.lab.metadata[0].name
  }

  role_ref {
    api_group = "rbac.authorization.k8s.io"
    kind      = "Role"
    name      = kubernetes_role_v1.reader[0].metadata[0].name
  }

  subject {
    kind      = "User"
    name      = "dev-${each.key}"
    api_group = "rbac.authorization.k8s.io"
  }
}

resource "kubernetes_network_policy_v1" "np" {
  for_each = local.pol

  metadata {
    name      = "np-${each.key}"
    namespace = kubernetes_namespace_v1.lab.metadata[0].name
  }

  spec {
    pod_selector {
      match_labels = { app = "web-${each.key}" }
    }

    policy_types = ["Ingress"]

    ingress {
      from {
        pod_selector {
          match_labels = { app = "api-01" }
        }
      }
    }
  }
}
