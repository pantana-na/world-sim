terraform {
  required_version = ">= 1.7.0"
  required_providers {
    google = {
      source  = "hashicorp/google"
      version = "~> 6.0"
    }
  }
}

provider "google" {
  project = var.project_id
  region  = var.region
}

data "google_project" "current" {
  project_id = var.project_id
}

locals {
  common_labels = {
    env         = var.env
    service     = "world-sim"
    owner       = var.owner_team
    cost_center = var.cost_center
  }
}

# Dedicated least-privilege Service Account for Cloud Run Simulation & WS Gateway
resource "google_service_account" "gateway" {
  account_id   = "sa-world-sim-gateway-${var.env}"
  display_name = "World-Sim Cloud Run Gateway (${var.env})"
}

resource "google_project_iam_member" "gateway_firestore" {
  project = var.project_id
  role    = "roles/datastore.user"
  member  = "serviceAccount:${google_service_account.gateway.email}"
}

resource "google_project_iam_member" "gateway_vertex" {
  project = var.project_id
  role    = "roles/aiplatform.user"
  member  = "serviceAccount:${google_service_account.gateway.email}"
}

resource "google_project_iam_member" "gateway_trace" {
  project = var.project_id
  role    = "roles/cloudtrace.agent"
  member  = "serviceAccount:${google_service_account.gateway.email}"
}

# Cloud Run v2 Service — Pattern 1B Direct Cloud Run IAP (Zero Public IAM)
resource "google_cloud_run_v2_service" "gateway" {
  name                = "world-sim-gateway-${var.env}"
  location            = var.region
  ingress             = "INGRESS_TRAFFIC_ALL"
  deletion_protection = var.env == "prod"
  labels              = local.common_labels
  depends_on = [
    google_project_iam_member.gateway_firestore,
    google_project_iam_member.gateway_vertex,
    google_project_iam_member.gateway_trace,
  ]

  template {
    service_account = google_service_account.gateway.email

    scaling {
      min_instance_count = var.min_instances
      max_instance_count = var.max_instances
    }

    containers {
      image = var.container_image

      resources {
        limits = {
          cpu    = "1"
          memory = "1Gi"
        }
        startup_cpu_boost = true
      }

      env {
        name  = "ENV"
        value = var.env
      }
      env {
        name  = "STORAGE_BACKEND"
        value = "firestore"
      }
      env {
        name  = "GOOGLE_CLOUD_PROJECT"
        value = var.project_id
      }
      env {
        name  = "GOOGLE_GENAI_USE_VERTEXAI"
        value = "TRUE"
      }
      env {
        name  = "GOOGLE_GENAI_USE_ENTERPRISE"
        value = "TRUE"
      }
      env {
        name  = "MODEL_LOCATION"
        value = "global"
      }
      env {
        name  = "MODEL_ORCHESTRATOR"
        value = "gemini-4-hydrogen"
      }
      env {
        name  = "IAP_AUDIENCE"
        value = "/projects/${data.google_project.current.number}/locations/${var.region}/services/world-sim-gateway-${var.env}"
      }

      liveness_probe {
        http_get {
          path = "/health"
        }
      }

      startup_probe {
        http_get {
          path = "/healthz"
        }
      }
    }
  }
}

# Explicit Zero-Trust IAM bindings (strictly validated allowlist in variables.tf)
resource "google_cloud_run_v2_service_iam_member" "iap_invokers" {
  for_each = toset(var.iap_allowed_principals)
  project  = var.project_id
  location = var.region
  name     = google_cloud_run_v2_service.gateway.name
  role     = "roles/run.invoker"
  member   = each.value
}

output "gateway_url" {
  description = "HTTPS endpoint for World-Sim Cloud Run gateway (protected by Pattern 1B IAP)."
  value       = google_cloud_run_v2_service.gateway.uri
}
