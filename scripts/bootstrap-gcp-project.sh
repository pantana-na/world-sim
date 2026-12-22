#!/usr/bin/env bash
# ==============================================================================
# Dedicated New GCP Project Bootstrapper for World-Sim
# Creates a brand-new GCP project, links billing, enables required APIs, and
# creates the regional Artifact Registry repository in asia-southeast1.
#
# Usage:
#   ./scripts/bootstrap-gcp-project.sh --project world-sim-nonprod-001 --billing <BILLING_ID> [--region asia-southeast1] [--dry-run]
# ==============================================================================
set -euo pipefail

PROJECT_ID=""
BILLING_ACCOUNT=""
REGION="asia-southeast1"
DRY_RUN=false

while [[ $# -gt 0 ]]; do
  case "$1" in
    --project) PROJECT_ID="$2"; shift 2 ;;
    --billing) BILLING_ACCOUNT="$2"; shift 2 ;;
    --region) REGION="$2"; shift 2 ;;
    --dry-run) DRY_RUN=true; shift ;;
    -h|--help)
      echo "Usage: $0 --project <NEW_PROJECT_ID> --billing <BILLING_ACCOUNT_ID> [--region asia-southeast1] [--dry-run]"
      exit 0
      ;;
    *) echo "Unknown argument: $1" >&2; exit 1 ;;
  esac
done

if [[ -z "${PROJECT_ID}" || -z "${BILLING_ACCOUNT}" ]]; then
  echo "Error: --project and --billing are required." >&2
  exit 1
fi

APIS=(
  run.googleapis.com
  aiplatform.googleapis.com
  firestore.googleapis.com
  artifactregistry.googleapis.com
  cloudbuild.googleapis.com
  secretmanager.googleapis.com
  iap.googleapis.com
  dlp.googleapis.com
  modelarmor.googleapis.com
  monitoring.googleapis.com
  cloudtrace.googleapis.com
  logging.googleapis.com
  config.googleapis.com
  iamcredentials.googleapis.com
  containerscanning.googleapis.com
)

run_cmd() {
  if [[ "${DRY_RUN}" == "true" ]]; then
    echo "[DRY-RUN] $*"
  else
    "$@"
  fi
}

DISPLAY_NAME="${PROJECT_ID:0:30}"
echo "=== Bootstrapping New GCP Project: ${PROJECT_ID} (${REGION}) ==="
run_cmd gcloud projects create "${PROJECT_ID}" --name="${DISPLAY_NAME}"
run_cmd gcloud billing projects link "${PROJECT_ID}" --billing-account="${BILLING_ACCOUNT}"
run_cmd gcloud services enable "${APIS[@]}" --project="${PROJECT_ID}"
run_cmd gcloud artifacts repositories create world-sim \
  --repository-format=docker \
  --location="${REGION}" \
  --project="${PROJECT_ID}" \
  --description="World-Sim SLSA L3 container images"
run_cmd gcloud firestore databases create \
  --location="${REGION}" \
  --type=firestore-native \
  --project="${PROJECT_ID}"

echo "[OK] Bootstrap complete for ${PROJECT_ID}. Next: run Terraform Infrastructure Manager under terraform/."
