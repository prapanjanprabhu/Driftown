terraform {
  required_version = ">= 1.6"

  required_providers {
    kubernetes = {
      source  = "hashicorp/kubernetes"
      version = ">= 2.30"
    }
  }
}

provider "kubernetes" {
  config_path = var.kubeconfig
  # A non-default workspace is named after its Minikube profile, which is also its kubeconfig context.
  config_context = terraform.workspace == "default" ? var.kube_context : terraform.workspace
}
