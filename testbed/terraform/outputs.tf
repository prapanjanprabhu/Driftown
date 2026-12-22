output "namespace" {
  value = kubernetes_namespace_v1.lab.metadata[0].name
}

output "web_deployments" {
  description = "Deployments that get an HPA."
  value       = sort(tolist(local.web))
}

output "api_deployments" {
  value = sort(tolist(local.api))
}

output "base_replicas" {
  value = var.base_replicas
}

output "statefulsets" {
  value = sort(tolist(local.db))
}

output "rolebindings" {
  value = sort([for k in local.pol : "rb-${k}"])
}

output "networkpolicies" {
  value = sort([for k in local.pol : "np-${k}"])
}
