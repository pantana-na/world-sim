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
  description = "Explicit Zero-Trust IAM principals (user:, group:, serviceAccount:, domain:) granted Cloud Run invoker."
  type        = list(string)

  validation {
    condition = length(var.iap_allowed_principals) > 0 && alltrue([
      for p in var.iap_allowed_principals : can(regex("^(user|group|serviceAccount|domain):.+$", p))
    ])
    error_message = "All principals must use explicit user:, group:, serviceAccount:, or domain: prefixes (WAF-02 Zero Trust)."
  }
}

variable "min_instances" {
  description = "Minimum Cloud Run instances (0 for nonprod scale-to-zero, >=1 for prod)."
  type        = number
  default     = 0
}

variable "max_instances" {
  description = "Maximum Cloud Run instances cap (SAIF-DMS)."
  type        = number
  default     = 3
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
