variable "kubeconfig" {
  description = "Path to the kubeconfig file."
  type        = string
  default     = "~/.kube/config"
}

variable "kube_context" {
  description = "kubeconfig context of the test cluster."
  type        = string
  default     = "driftown"
}

variable "namespace" {
  description = "Namespace for the test workloads."
  type        = string
  default     = "driftown-lab"
}

variable "web_count" {
  description = "Number of web Deployments. Each one gets an HPA outside Terraform."
  type        = number
  default     = 6
}

variable "api_count" {
  description = "Number of api Deployments, without an HPA."
  type        = number
  default     = 4
}

variable "base_replicas" {
  description = "Replicas set by Terraform, also the HPA minimum."
  type        = number
  default     = 2
}

variable "image" {
  description = "Container image. The pause image keeps the cluster small enough for a laptop."
  type        = string
  default     = "registry.k8s.io/pause:3.10"
}

variable "statefulset_count" {
  description = "Number of StatefulSets (db-01...). 0 keeps the lab Deployment-only; experiment 2 sets 4."
  type        = number
  default     = 0
}

variable "policy_count" {
  description = "Number of RoleBindings (rb-01...) and NetworkPolicies (np-01...). 0 keeps the lab free of them; experiment 3 sets 2."
  type        = number
  default     = 0
}
