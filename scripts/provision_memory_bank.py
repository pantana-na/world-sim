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


def _poll_operation(
    host: str,
    op_name: str,
    token: str,
    project: str,
    *,
    max_polls: int = 45,
    interval_sec: float = 2.0,
) -> dict[str, Any]:
    op_url = f"{host}/{op_name}"
    for _ in range(max_polls):
        time.sleep(interval_sec)
        op_resp = _request_json("GET", op_url, token, project)
        if op_resp.get("done"):
            if "error" in op_resp:
                raise RuntimeError(f"Operation failed: {json.dumps(op_resp['error'])}")
            return op_resp
    raise RuntimeError(f"Timed out waiting for operation {op_name}")


def provision_memory_bank(
    *,
    project: str,
    region: str,
    display_name: str,
    gen_model: str,
    gen_model_location: str,
    embed_model: str,
    update: bool = False,
    smoke_test: bool = False,
) -> str:
    creds, _ = google.auth.default(scopes=[_SCOPE])
    creds.refresh(google.auth.transport.requests.Request())
    token = str(creds.token)

    safe_proj = urllib.parse.quote(project, safe="")
    safe_reg = urllib.parse.quote(region, safe="")
    host = f"https://{safe_reg}-aiplatform.googleapis.com/v1beta1"
    base = f"{host}/projects/{safe_proj}/locations/{safe_reg}/reasoningEngines"
    # Note: ReasoningEngineContextSpecMemoryBankConfigGenerationConfig currently only exposes
    # `model` and `generationTriggerConfig` (no `thinkingConfig` field). `gemini-4-hydrogen` is
    # served from `global`; pointing it at a regional endpoint passes engine creation and the
    # first write, then fails on consolidation (code 5 NOT_FOUND).
    desired_gen_uri = (
        f"projects/{project}/locations/{gen_model_location}/publishers/google/models/{gen_model}"
    )
    desired_embed_uri = (
        f"projects/{project}/locations/{region}/publishers/google/models/{embed_model}"
    )

    listing = _request_json("GET", base, token, project)
    resource_name = ""
    existing_gen_uri = ""
    for item in listing.get("reasoningEngines") or []:
        if item.get("displayName") == display_name:
            resource_name = str(item.get("name") or "")
            existing_gen_uri = str(
                ((item.get("contextSpec") or {}).get("memoryBankConfig") or {})
                .get("generationConfig", {})
                .get("model")
                or ""
            )
            print(f"[INFO] Reusing existing ReasoningEngine: {resource_name}", file=sys.stderr)
            break

    if not resource_name:
        payload = {
            "displayName": display_name,
            "description": "Standalone Vertex AI Agent Engine Memory Bank for World-Sim (scoped by run_id, villager_id).",
            "contextSpec": {
                "memoryBankConfig": {
                    "generationConfig": {"model": desired_gen_uri},
                    "similaritySearchConfig": {"embeddingModel": desired_embed_uri},
                }
            },
        }
        resp = _request_json("POST", base, token, project, body=payload)
        op_name = str(resp.get("name") or "")
        if "/operations/" in op_name:
            op_resp = _poll_operation(host, op_name, token, project)
            resource_name = str((op_resp.get("response") or {}).get("name") or "")
        else:
            resource_name = op_name
        print(f"[OK] Provisioned ReasoningEngine: {resource_name}", file=sys.stderr)
    elif update and existing_gen_uri != desired_gen_uri:
        print(
            f"[INFO] Updating generationConfig.model: {existing_gen_uri or '<unset>'} -> {desired_gen_uri}",
            file=sys.stderr,
        )
        patch_resp = _request_json(
            "PATCH",
            f"{host}/{resource_name}?updateMask=contextSpec.memoryBankConfig.generationConfig.model",
            token,
            project,
            body={
                "contextSpec": {
                    "memoryBankConfig": {
                        "generationConfig": {"model": desired_gen_uri},
                    }
                }
            },
        )
        patch_op = str(patch_resp.get("name") or "")
        if "/operations/" in patch_op:
            _poll_operation(host, patch_op, token, project)
        print(f"[OK] Updated generationConfig.model on {resource_name}", file=sys.stderr)
    elif existing_gen_uri and existing_gen_uri != desired_gen_uri:
        print(
            f"[WARN] Existing generationConfig.model is {existing_gen_uri} (desired {desired_gen_uri}); "
            "pass --update to patch in place.",
            file=sys.stderr,
        )

    if smoke_test and resource_name:
        scope = {"run_id": f"smoke-test-{int(time.time())}", "villager_id": "owen-librarian"}
        created_memories: set[str] = set()
        try:
            # Write two overlapping facts so the consolidation LLM is actually invoked (the first
            # fact into an empty scope skips consolidation and would mask a missing regional model).
            facts = [
                "Day 1: Rowan asked Owen to borrow the Starlight Almanac.",
                "Day 2: Rowan returned the Starlight Almanac to Owen in good condition.",
            ]
            for idx, fact in enumerate(facts, start=1):
                gen_resp = _request_json(
                    "POST",
                    f"{host}/{resource_name}/memories:generate",
                    token,
                    project,
                    body={"scope": scope, "directMemoriesSource": {"directMemories": [{"fact": fact}]}},
                )
                gen_op = str(gen_resp.get("name") or "")
                done = _poll_operation(host, gen_op, token, project, max_polls=30) if "/operations/" in gen_op else gen_resp
                generated = (done.get("response") or {}).get("generatedMemories") or []
                for entry in generated:
                    mem_name = str((entry.get("memory") or {}).get("name") or "")
                    if mem_name and entry.get("action") != "DELETED":
                        created_memories.add(mem_name)
                actions = [str(e.get("action") or "?") for e in generated]
                print(f"[SMOKE] fact {idx}/2 completed: actions={actions}", file=sys.stderr)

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
            retrieved = ret_resp.get("retrievedMemories") or []
            for entry in retrieved:
                mem_name = str((entry.get("memory") or {}).get("name") or "")
                if mem_name:
                    created_memories.add(mem_name)
            print(f"[SMOKE] memories:retrieve returned {len(retrieved)} item(s)", file=sys.stderr)
        finally:
            for mem_name in sorted(created_memories):
                try:
                    _request_json("DELETE", f"{host}/{mem_name}", token, project)
                except RuntimeError as exc:
                    print(f"[WARN] Failed to delete smoke memory {mem_name}: {exc}", file=sys.stderr)
            if created_memories:
                print(f"[SMOKE] Cleaned up {len(created_memories)} smoke memory record(s)", file=sys.stderr)

    return resource_name


def main() -> int:
    parser = argparse.ArgumentParser(description="Provision standalone Vertex AI Agent Engine Memory Bank.")
    parser.add_argument("--project", required=True)
    parser.add_argument("--region", default="asia-southeast1")
    parser.add_argument("--display-name", default="world-sim-memory-bank-nonprod")
    parser.add_argument("--gen-model", default="gemini-4-hydrogen")
    parser.add_argument(
        "--gen-model-location",
        default="global",
        help="Vertex AI location for --gen-model (use 'global' for gemini-4-hydrogen; regional for gemini-4-argon/gemini-3.5-flash).",
    )
    parser.add_argument("--embed-model", default="text-embedding-005")
    parser.add_argument(
        "--update",
        action="store_true",
        help="Patch generationConfig.model in place if an existing ReasoningEngine differs.",
    )
    parser.add_argument("--smoke-test", action="store_true")
    args = parser.parse_args()

    name = provision_memory_bank(
        project=args.project,
        region=args.region,
        display_name=args.display_name,
        gen_model=args.gen_model,
        gen_model_location=args.gen_model_location,
        embed_model=args.embed_model,
        update=args.update,
        smoke_test=args.smoke_test,
    )
    print(name)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
