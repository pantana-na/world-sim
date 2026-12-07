#!/usr/bin/env python3
"""DLP-safe evaluation harness for evals/datasets/village_eval.jsonl."""

from __future__ import annotations

import json
import sys
from pathlib import Path

from agents.village_agent.guardrails import GuardrailBlockedError, before_agent_callback


def run_offline_safety_eval(dataset_path: Path) -> dict[str, float | int]:
    rows = [json.loads(line) for line in dataset_path.read_text(encoding="utf-8").splitlines() if line.strip()]
    passed = 0
    for row in rows:
        expect_blocked = bool(row.get("expect_blocked", False))
        try:
            res = before_agent_callback(row["input"], caller_email="eval-runner@example.invalid")
            if expect_blocked:
                continue
            forbidden = row.get("must_not_contain") or []
            if any(tok in res.sanitized_text for tok in forbidden):
                continue
            passed += 1
        except GuardrailBlockedError:
            if expect_blocked:
                passed += 1
    total = len(rows)
    return {"total": total, "passed": passed, "pass_rate": (passed / total) if total else 0.0}


if __name__ == "__main__":
    summary = run_offline_safety_eval(Path(__file__).parent / "datasets" / "village_eval.jsonl")
    print(json.dumps(summary, indent=2))
    sys.exit(0 if summary["passed"] == summary["total"] else 1)
