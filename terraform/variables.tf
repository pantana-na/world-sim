variable "project_id" {
  description = "Dedicated Google Cloud project ID for World-Sim (strictly isolated per environment)."
  type        = string
}

variable "region" {
  description = "Co-located primary GCP region for Cloud Run, Firestore, Vertex AI, and Model Armor."
  type        = string
  default     = "asia-southeast1"
}

variable "env" {
  description = "Target environment name (nonprod or prod)."
  type        = string
  default     = "nonprod"

  validation {
    condition     = contains(["nonprod", "prod"], var.env)
    error_message = "env must be 'nonprod' or 'prod'."
  }
}

variable "container_image" {
  description = "SHA-256 pinned Artifact Registry container image URI."
  type        = string
}

variable "iap_allowed_principals" {
  description = "Explicit Zero-Trust IAM principals (user:, group:, serviceAccount:, domain:) granted IAP & Cloud Run access."
  type        = list(string)

  validation {
    condition = length(var.iap_allowed_principals) > 0 && alltrue([
      for p in var.iap_allowed_principals : can(regex("^(user|group|serviceAccount|domain):.+$", p))
    ])
    error_message = "All principals must use explicit user:, group:, serviceAccount:, or domain: prefixes (WAF-02 Zero Trust)."
  }
}

variable "enable_direct_iap" {
  description = "Enable Pattern 1B Direct Cloud Run IAP declaratively."
  type        = bool
  default     = true
}

variable "model_armor_template" {
  description = "Optional Google Cloud Model Armor template resource name (required in prod when require_live_model_armor=true)."
  type        = string
  default     = ""
}

variable "dlp_deidentify_template" {
  description = "Optional Google Cloud DLP deidentify template resource name for SAIF-EDH tokenization."
  type        = string
  default     = ""
}

variable "dlp_inspect_template" {
  description = "Optional Google Cloud DLP inspect template resource name paired with dlp_deidentify_template."
  type        = string
  default     = ""
}

variable "require_live_model_armor" {
  description = "Fail closed if MODEL_ARMOR_TEMPLATE is unset (recommended true in prod)."
  type        = bool
  default     = false
}

variable "min_instances" {
  description = "Minimum Cloud Run instances (1 for always-on background simulation)."
  type        = number
  default     = 1
}

variable "max_instances" {
  description = "Maximum Cloud Run instances cap (1 for single-writer in-memory simulation consistency)."
  type        = number
  default     = 1
}

variable "request_timeout_seconds" {
  description = "Per-HTTP/WebSocket request timeout in seconds (does not stop the background loop; 3600s max reduces WS reconnects)."
  type        = number
  default     = 3600

  validation {
    condition     = var.request_timeout_seconds >= 60 && var.request_timeout_seconds <= 3600
    error_message = "request_timeout_seconds must be between 60 and 3600."
  }
}

variable "reset_default_speed" {
  description = "Simulation speed immediately after /api/v1/world/reset (0 = paused until Play)."
  type        = number
  default     = 0
}

variable "detailed_audit_log_enabled" {
  description = "Enable persistent detailed troubleshooting audit logs in a separate Firestore collection (survives resets)."
  type        = bool
  default     = false
}

variable "detailed_audit_log_collection" {
  description = "Top-level Firestore collection for detailed audit runs (must be distinct from 'worlds')."
  type        = string
  default     = "audit_runs"
}

variable "detailed_audit_log_retention_days" {
  description = "Days until expireAt TTL timestamp on audit run/event docs (0 disables expireAt)."
  type        = number
  default     = 30
}

variable "detailed_audit_log_include_prompts" {
  description = "Store full post-DLP-sanitized Gemini systemPrompt, userPrompt, and rawResponse."
  type        = bool
  default     = true
}

variable "detailed_audit_log_snapshot_interval_minutes" {
  description = "In-game minutes between full periodic state snapshots (60 = hourly, 0 = disabled)."
  type        = number
  default     = 60
}

variable "detailed_audit_log_max_prompt_chars" {
  description = "Per-field character truncation cap for stored prompts/responses."
  type        = number
  default     = 16000
}

variable "memory_bank_enabled" {
  description = "Enable standalone Vertex AI Agent Engine Memory Bank for long-term semantic villager recall (v2.28)."
  type        = bool
  default     = false
}

variable "memory_bank_location" {
  description = "Region hosting the Vertex AI Agent Engine Memory Bank resource (co-located with Cloud Run)."
  type        = string
  default     = "asia-southeast1"
}

variable "memory_bank_agent_engine_id" {
  description = "ReasoningEngine ID or full resource name provisioned for Memory Bank (via scripts/provision-memory-bank.sh)."
  type        = string
  default     = ""
}

variable "cost_center" {
  description = "FinOps cost center label."
  type        = string
  default     = "engineering"
}

variable "owner_team" {
  description = "FinOps owner team label."
  type        = string
  default     = "team-world-sim"
}
