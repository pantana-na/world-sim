#!/usr/bin/env python3
"""Idempotently provision a standalone Vertex AI Agent Engine Memory Bank resource (v2.28).

Example:
  .venv/bin/python scripts/provision_memory_bank.py \\
      --project world-sim-np-202612 --region asia-southeast1 \\
      --display-name world-sim-memory-bank-nonprod
"""

from __future__ import annotations

import argparse
import json
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

import google.auth
import google.auth.transport.requests

_SCOPE = "https://www.googleapis.com/auth/cloud-platform"


def _request_json(
    method: str,
    url: str,
    token: str,
    project: str,
    body: dict[str, Any] | None = None,
    timeout: float = 30.0,
) -> dict[str, Any]:
    if not url.startswith("https://"):
        raise ValueError(f"Refusing non-HTTPS URL: {url}")
    headers = {
        "Authorization": f"Bearer {token}",
        "x-goog-user-project": project,
    }
    data: bytes | None = None
    if body is not None:
        data = json.dumps(body).encode("utf-8")
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=headers, method=method)  # noqa: S310
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310
            raw = resp.read().decode("utf-8")
            return json.loads(raw) if raw.strip() else {}
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", "ignore")
        raise RuntimeError(f"HTTP {exc.code} on {method} {url}: {detail}") from exc


def provision_memory_bank(
    *,
    project: str,
    region: str,
    display_name: str,
    gen_model: str,
    embed_model: str,
    smoke_test: bool = False,
) -> str:
    creds, _ = google.auth.default(scopes=[_SCOPE])
    creds.refresh(google.auth.transport.requests.Request())
    token = str(creds.token)

    safe_proj = urllib.parse.quote(project, safe="")
    safe_reg = urllib.parse.quote(region, safe="")
    host = f"https://{safe_reg}-aiplatform.googleapis.com/v1beta1"
    base = f"{host}/projects/{safe_proj}/locations/{safe_reg}/reasoningEngines"

    listing = _request_json("GET", base, token, project)
    resource_name = ""
    for item in listing.get("reasoningEngines") or []:
        if item.get("displayName") == display_name:
            resource_name = str(item.get("name") or "")
            print(f"[INFO] Reusing existing ReasoningEngine: {resource_name}", file=sys.stderr)
            break

    if not resource_name:
        payload = {
            "displayName": display_name,
            "description": "Standalone Vertex AI Agent Engine Memory Bank for World-Sim (scoped by run_id, villager_id).",
            "contextSpec": {
                "memoryBankConfig": {
                    "generationConfig": {
                        "model": f"projects/{project}/locations/{region}/publishers/google/models/{gen_model}"
                    },
                    "similaritySearchConfig": {
                        "embeddingModel": f"projects/{project}/locations/{region}/publishers/google/models/{embed_model}"
                    },
                }
            },
        }
        resp = _request_json("POST", base, token, project, body=payload)
        op_name = str(resp.get("name") or "")
        if "/operations/" in op_name:
            op_url = f"{host}/{op_name}"
            for _ in range(45):
                time.sleep(2)
                op_resp = _request_json("GET", op_url, token, project)
                if op_resp.get("done"):
                    if "error" in op_resp:
                        raise RuntimeError(f"Operation failed: {json.dumps(op_resp['error'])}")
                    resource_name = str((op_resp.get("response") or {}).get("name") or "")
                    break
            if not resource_name:
                raise RuntimeError(f"Timed out waiting for operation {op_name}")
        else:
            resource_name = op_name
        print(f"[OK] Provisioned ReasoningEngine: {resource_name}", file=sys.stderr)

    if smoke_test and resource_name:
        scope = {"run_id": "smoke-test", "villager_id": "owen-librarian"}
        gen_resp = _request_json(
            "POST",
            f"{host}/{resource_name}/memories:generate",
            token,
            project,
            body={
                "scope": scope,
                "directMemoriesSource": {
                    "directMemories": [
                        {"fact": "Day 1: Rowan asked Owen about the Starlight Almanac."}
                    ]
                },
            },
        )
        print(f"[SMOKE] memories:generate accepted: {gen_resp.get('name', 'ok')}", file=sys.stderr)
        ret_resp = _request_json(
            "POST",
            f"{host}/{resource_name}/memories:retrieve",
            token,
            project,
            body={
                "scope": scope,
                "similaritySearchParams": {"searchQuery": "Starlight Almanac", "topK": 3},
            },
        )
        print(f"[SMOKE] memories:retrieve returned {len(ret_resp.get('retrievedMemories') or [])} item(s)", file=sys.stderr)

    return resource_name


def main() -> int:
    parser = argparse.ArgumentParser(description="Provision standalone Vertex AI Agent Engine Memory Bank.")
    parser.add_argument("--project", required=True)
    parser.add_argument("--region", default="asia-southeast1")
    parser.add_argument("--display-name", default="world-sim-memory-bank-nonprod")
    parser.add_argument("--gen-model", default="gemini-3.5-flash")
    parser.add_argument("--embed-model", default="text-embedding-005")
    parser.add_argument("--smoke-test", action="store_true")
    args = parser.parse_args()

    name = provision_memory_bank(
        project=args.project,
        region=args.region,
        display_name=args.display_name,
        gen_model=args.gen_model,
        embed_model=args.embed_model,
        smoke_test=args.smoke_test,
    )
    print(name)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
