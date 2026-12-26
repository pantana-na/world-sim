terraform {
  required_version = ">= 1.7.0"
  required_providers {
    google = {
      source  = "hashicorp/google"
      version = "~> 6.0"
    }
    google-beta = {
      source  = "hashicorp/google-beta"
      version = "~> 6.0"
    }
  }
}

provider "google" {
  project = var.project_id
  region  = var.region
}

provider "google-beta" {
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

# Materialize Google-managed IAP Service Agent for Pattern 1B Direct Cloud Run IAP
resource "google_project_service_identity" "iap" {
  provider = google-beta
  project  = var.project_id
  service  = "iap.googleapis.com"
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

# Allow Vertex AI Reasoning Engine service agent to invoke Memory Bank extraction & embedding models (v2.28)
resource "google_project_iam_member" "reasoning_engine_vertex" {
  count   = var.memory_bank_enabled ? 1 : 0
  project = var.project_id
  role    = "roles/aiplatform.user"
  member  = "serviceAccount:service-${data.google_project.current.number}@gcp-sa-aiplatform-re.iam.gserviceaccount.com"
}

resource "google_project_iam_member" "gateway_trace" {
  project = var.project_id
  role    = "roles/cloudtrace.agent"
  member  = "serviceAccount:${google_service_account.gateway.email}"
}

resource "google_project_iam_member" "gateway_modelarmor" {
  project = var.project_id
  role    = "roles/modelarmor.user"
  member  = "serviceAccount:${google_service_account.gateway.email}"
}

resource "google_project_iam_member" "gateway_dlp" {
  project = var.project_id
  role    = "roles/dlp.user"
  member  = "serviceAccount:${google_service_account.gateway.email}"
}

# Cloud Run v2 Service — Pattern 1B Direct Cloud Run IAP (Zero Public IAM)
resource "google_cloud_run_v2_service" "gateway" {
  provider            = google-beta
  name                = "world-sim-gateway-${var.env}"
  location            = var.region
  ingress             = "INGRESS_TRAFFIC_ALL"
  launch_stage        = "BETA"
  iap_enabled         = var.enable_direct_iap
  deletion_protection = var.env == "prod"
  labels              = local.common_labels
  depends_on = [
    google_project_iam_member.gateway_firestore,
    google_project_iam_member.gateway_vertex,
    google_project_iam_member.gateway_trace,
    google_project_iam_member.gateway_modelarmor,
    google_project_iam_member.gateway_dlp,
    google_project_service_identity.iap,
  ]

  template {
    service_account = google_service_account.gateway.email
    timeout         = "${var.request_timeout_seconds}s"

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
        # Always-allocated CPU (instance-based billing) so the background simulation loop
        # keeps ticking 24/7 even when zero browsers/WebSockets are connected.
        cpu_idle          = false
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
        name  = "GCP_REGION"
        value = var.region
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
        name  = "MODEL_ARMOR_TEMPLATE"
        value = var.model_armor_template
      }
      env {
        name  = "DLP_DEIDENTIFY_TEMPLATE"
        value = var.dlp_deidentify_template
      }
      env {
        name  = "DLP_INSPECT_TEMPLATE"
        value = var.dlp_inspect_template
      }
      env {
        name  = "REQUIRE_LIVE_MODEL_ARMOR"
        value = tostring(var.env == "prod" ? true : var.require_live_model_armor)
      }
      env {
        name  = "IAP_AUDIENCE"
        value = "/projects/${data.google_project.current.number}/locations/${var.region}/services/world-sim-gateway-${var.env}"
      }
      env {
        name  = "RESET_DEFAULT_SPEED"
        value = tostring(var.reset_default_speed)
      }
      env {
        name  = "DETAILED_AUDIT_LOG_ENABLED"
        value = tostring(var.detailed_audit_log_enabled)
      }
      env {
        name  = "DETAILED_AUDIT_LOG_COLLECTION"
        value = var.detailed_audit_log_collection
      }
      env {
        name  = "DETAILED_AUDIT_LOG_RETENTION_DAYS"
        value = tostring(var.detailed_audit_log_retention_days)
      }
      env {
        name  = "DETAILED_AUDIT_LOG_INCLUDE_PROMPTS"
        value = tostring(var.detailed_audit_log_include_prompts)
      }
      env {
        name  = "DETAILED_AUDIT_LOG_SNAPSHOT_INTERVAL_MINUTES"
        value = tostring(var.detailed_audit_log_snapshot_interval_minutes)
      }
      env {
        name  = "DETAILED_AUDIT_LOG_MAX_PROMPT_CHARS"
        value = tostring(var.detailed_audit_log_max_prompt_chars)
      }
      env {
        name  = "MEMORY_BANK_ENABLED"
        value = tostring(var.memory_bank_enabled)
      }
      env {
        name  = "MEMORY_BANK_LOCATION"
        value = var.memory_bank_location
      }
      env {
        name  = "MEMORY_BANK_AGENT_ENGINE_ID"
        value = var.memory_bank_agent_engine_id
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

# Allow Google IAP Service Agent to invoke the Cloud Run backend
resource "google_cloud_run_v2_service_iam_member" "iap_service_agent_invoker" {
  project  = var.project_id
  location = var.region
  name     = google_cloud_run_v2_service.gateway.name
  role     = "roles/run.invoker"
  member   = "serviceAccount:${google_project_service_identity.iap.email}"
}

# Explicit Zero-Trust IAM bindings for authenticated callers (strict allowlist in variables.tf)
resource "google_cloud_run_v2_service_iam_member" "direct_invokers" {
  for_each = toset(var.iap_allowed_principals)
  project  = var.project_id
  location = var.region
  name     = google_cloud_run_v2_service.gateway.name
  role     = "roles/run.invoker"
  member   = each.value
}

resource "google_iap_web_cloud_run_service_iam_member" "iap_accessors" {
  for_each               = var.enable_direct_iap ? toset(var.iap_allowed_principals) : toset([])
  provider               = google-beta
  project                = var.project_id
  location               = var.region
  cloud_run_service_name = google_cloud_run_v2_service.gateway.name
  role                   = "roles/iap.httpsResourceAccessor"
  member                 = each.value
}

# Dedicated least-privilege Service Account for programmatic External AI Agents (ADC signJwt -> Direct IAP)
resource "google_service_account" "agent_player" {
  account_id   = "sa-world-sim-agent-${var.env}"
  display_name = "World-Sim External AI Agent Player (${var.env})"
}

resource "google_cloud_run_v2_service_iam_member" "agent_player_invoker" {
  project  = var.project_id
  location = var.region
  name     = google_cloud_run_v2_service.gateway.name
  role     = "roles/run.invoker"
  member   = "serviceAccount:${google_service_account.agent_player.email}"
}

resource "google_iap_web_cloud_run_service_iam_member" "agent_player_iap" {
  count                  = var.enable_direct_iap ? 1 : 0
  provider               = google-beta
  project                = var.project_id
  location               = var.region
  cloud_run_service_name = google_cloud_run_v2_service.gateway.name
  role                   = "roles/iap.httpsResourceAccessor"
  member                 = "serviceAccount:${google_service_account.agent_player.email}"
}

# Allow explicit IAP principals to mint short-lived signed JWTs via ADC (zero static keys, WAF-02)
resource "google_service_account_iam_member" "agent_player_token_creators" {
  for_each           = toset(var.iap_allowed_principals)
  service_account_id = google_service_account.agent_player.name
  role               = "roles/iam.serviceAccountTokenCreator"
  member             = each.value
}

output "gateway_url" {
  description = "HTTPS endpoint for World-Sim Cloud Run gateway (protected by Pattern 1B Direct IAP)."
  value       = google_cloud_run_v2_service.gateway.uri
}

output "agent_player_service_account" {
  description = "Least-privilege Service Account for zero-key ADC signJwt programmatic IAP access."
  value       = google_service_account.agent_player.email
}
