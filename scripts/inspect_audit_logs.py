#!/usr/bin/env python3
"""Troubleshooting CLI for inspecting persistent World-Sim detailed audit logs (Firestore or SQLite).

Examples:
  # List all runs (including runs from before a reset)
  .venv/bin/python scripts/inspect_audit_logs.py --project world-sim-np-202612 runs

  # High-level diagnostic summary of the latest run
  .venv/bin/python scripts/inspect_audit_logs.py --project world-sim-np-202612 summary --run latest

  # Inspect Gemini prompts & responses for a villager on Day 2
  .venv/bin/python scripts/inspect_audit_logs.py --project world-sim-np-202612 prompts \\
      --run latest --actor clara-baker --day 2 --limit 5

  # Filter conflicts, relationships, and trades
  .venv/bin/python scripts/inspect_audit_logs.py --project world-sim-np-202612 events \\
      --run latest --category conflict,relationship,trade --limit 40

  # Export an entire run to JSONL for offline analysis
  .venv/bin/python scripts/inspect_audit_logs.py --project world-sim-np-202612 export \\
      --run latest --out /tmp/world_sim_run.jsonl

  # Inspect local SQLite audit logs
  .venv/bin/python scripts/inspect_audit_logs.py --backend sqlite --sqlite ./data/world_sim.sqlite3 runs
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from collections import Counter
from pathlib import Path
from statistics import median
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT / "backend") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "backend"))


def _load_dotenv_if_present() -> dict[str, str]:
    env_path = REPO_ROOT / ".env"
    if not env_path.is_file():
        return {}
    from world_sim.config_loader import parse_env_file

    return parse_env_file(env_path)


def _gini(values: list[int | float]) -> float:
    if not values or all(v == 0 for v in values):
        return 0.0
    xs = sorted(max(0.0, float(v)) for v in values)
    n = len(xs)
    total = sum(xs)
    if total <= 0:
        return 0.0
    weighted = sum((2 * (i + 1) - n - 1) * x for i, x in enumerate(xs))
    return round(weighted / (n * total), 4)


def _json_default(obj: Any) -> Any:
    if hasattr(obj, "isoformat"):
        return obj.isoformat()
    return str(obj)


def _decode_fs_value(v: Any) -> Any:
    if not isinstance(v, dict) or not v:
        return None
    k, val = next(iter(v.items()))
    if k == "stringValue":
        return val
    if k == "integerValue":
        return int(val)
    if k == "doubleValue":
        return float(val)
    if k == "booleanValue":
        return bool(val)
    if k == "nullValue":
        return None
    if k == "timestampValue":
        return val
    if k == "arrayValue":
        return [_decode_fs_value(x) for x in val.get("values", [])]
    if k == "mapValue":
        return {mk: _decode_fs_value(mv) for mk, mv in val.get("fields", {}).items()}
    return val


class _FirestoreRestReader:
    """Zero-dependency Firestore REST v1 reader using `google-auth` + `urllib` (fallback when SDK isn't installed)."""

    def __init__(self, project: str, database: str, collection: str) -> None:
        import urllib.parse

        import google.auth
        import google.auth.transport.requests

        self._project = project
        self._collection = collection
        self._base = (
            f"https://firestore.googleapis.com/v1/projects/{urllib.parse.quote(project, safe='')}"
            f"/databases/{urllib.parse.quote(database, safe='')}/documents"
        )
        creds, _ = google.auth.default(scopes=["https://www.googleapis.com/auth/datastore"])
        creds.refresh(google.auth.transport.requests.Request())
        self._token = str(creds.token)

    def _get(self, url: str, timeout: float = 30.0) -> dict[str, Any]:
        import urllib.request

        if not url.startswith("https://"):
            raise ValueError("Refusing non-HTTPS Firestore URL")
        req = urllib.request.Request(  # noqa: S310
            url,
            headers={"Authorization": f"Bearer {self._token}", "x-goog-user-project": self._project},
        )
        with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310
            return dict(json.loads(resp.read().decode("utf-8")))

    def _decode_doc(self, doc: dict[str, Any]) -> dict[str, Any]:
        return {k: _decode_fs_value(v) for k, v in (doc.get("fields") or {}).items()}

    def list_runs(self, limit: int = 20) -> list[dict[str, Any]]:
        import urllib.parse

        docs: list[dict[str, Any]] = []
        token: str | None = None
        while len(docs) < max(1, min(limit, 200)):
            url = f"{self._base}/{urllib.parse.quote(self._collection, safe='')}?pageSize=200"
            if token:
                url += f"&pageToken={urllib.parse.quote(token, safe='')}"
            res = self._get(url)
            batch = res.get("documents") or []
            if not batch:
                break
            docs.extend(self._decode_doc(d) for d in batch)
            token = res.get("nextPageToken")
            if not token:
                break
        docs.sort(key=lambda r: str(r.get("startedAt") or r.get("runId") or ""), reverse=True)
        return docs[:limit]

    def get_run(self, run_id: str) -> dict[str, Any] | None:
        import urllib.error
        import urllib.parse

        url = (
            f"{self._base}/{urllib.parse.quote(self._collection, safe='')}"
            f"/{urllib.parse.quote(run_id, safe='')}"
        )
        try:
            return self._decode_doc(self._get(url))
        except urllib.error.HTTPError as exc:
            if exc.code == 404:
                return None
            raise

    def list_events(self, run_id: str, limit: int = 50000) -> list[dict[str, Any]]:
        import urllib.parse

        out: list[dict[str, Any]] = []
        token: str | None = None
        base_url = (
            f"{self._base}/{urllib.parse.quote(self._collection, safe='')}"
            f"/{urllib.parse.quote(run_id, safe='')}/events"
        )
        while len(out) < limit:
            page_sz = min(300, limit - len(out))
            url = f"{base_url}?pageSize={page_sz}"
            if token:
                url += f"&pageToken={urllib.parse.quote(token, safe='')}"
            res = self._get(url, timeout=60.0)
            batch = res.get("documents") or []
            if not batch:
                break
            out.extend(self._decode_doc(d) for d in batch)
            token = res.get("nextPageToken")
            if not token:
                break
        out.sort(key=lambda e: (str(e.get("recordedAt") or ""), int(e.get("seq") or 0)))
        return out[:limit]


class _AuditReader:
    def __init__(self, *, backend: str, project: str, database: str, collection: str, sqlite_path: str) -> None:
        self.backend = backend
        self.collection = collection
        self._fs: Any = None
        self._rest: _FirestoreRestReader | None = None
        self._sq: Any = None
        if backend == "firestore":
            if not project:
                raise SystemExit("ERROR: --project or GOOGLE_CLOUD_PROJECT is required for firestore backend.")
            try:
                from google.cloud import firestore

                self._fs = firestore.Client(project=project, database=database)
            except ImportError:
                self._rest = _FirestoreRestReader(project=project, database=database, collection=collection)
        else:
            from world_sim.audit_log import SqliteAuditStore

            self._sq = SqliteAuditStore(db_path=sqlite_path)

    def list_runs(self, limit: int = 20) -> list[dict[str, Any]]:
        if self._sq is not None:
            return list(self._sq.list_runs(limit=limit))
        if self._rest is not None:
            return self._rest.list_runs(limit=limit)
        from google.cloud import firestore

        q = (
            self._fs.collection(self.collection)
            .order_by("startedAt", direction=firestore.Query.DESCENDING)
            .limit(max(1, min(limit, 200)))
        )
        return [doc.to_dict() or {"runId": doc.id} for doc in q.stream(timeout=20.0)]

    def get_run(self, run_id: str) -> dict[str, Any] | None:
        if self._sq is not None:
            for r in self._sq.list_runs(limit=200):
                if r["runId"] == run_id:
                    return dict(r)
            return None
        if self._rest is not None:
            return self._rest.get_run(run_id)
        doc = self._fs.collection(self.collection).document(run_id).get(timeout=20.0)
        return (doc.to_dict() or {"runId": doc.id}) if doc.exists else None

    def resolve_run_id(self, requested: str) -> str:
        if requested != "latest":
            return requested
        runs = self.list_runs(limit=1)
        if not runs:
            raise SystemExit(f"No audit runs found in {self.backend} ({self.collection}).")
        return str(runs[0]["runId"])

    def list_events(self, run_id: str, *, limit: int = 50000) -> list[dict[str, Any]]:
        if self._sq is not None:
            return list(self._sq.list_events(run_id=run_id, limit=limit))
        if self._rest is not None:
            return self._rest.list_events(run_id=run_id, limit=limit)
        from google.cloud import firestore

        q = (
            self._fs.collection(self.collection)
            .document(run_id)
            .collection("events")
            .order_by("seq", direction=firestore.Query.ASCENDING)
        )
        if limit > 0:
            q = q.limit(limit)
        docs = [doc.to_dict() or {"eventId": doc.id} for doc in q.stream(timeout=60.0)]
        docs.sort(key=lambda e: (str(e.get("recordedAt") or ""), int(e.get("seq") or 0)))
        return docs


def _filter_events(events: list[dict[str, Any]], args: argparse.Namespace) -> list[dict[str, Any]]:
    cats = {c.strip().lower() for c in (args.category or "").split(",") if c.strip()}
    etypes = {t.strip().lower() for t in (args.event_type or "").split(",") if t.strip()}
    actor = (args.actor or "").strip().lower()
    search = (args.search or "").strip().lower()
    out: list[dict[str, Any]] = []
    for ev in events:
        if cats and str(ev.get("category", "")).lower() not in cats:
            continue
        if etypes and str(ev.get("eventType", "")).lower() not in etypes:
            continue
        day = int(ev.get("day") or 0)
        if args.day is not None and day != args.day:
            continue
        if args.min_day is not None and day < args.min_day:
            continue
        if args.max_day is not None and day > args.max_day:
            continue
        if actor:
            actors = [str(a).lower() for a in (ev.get("actorIds") or [])]
            if not any(actor in a for a in actors):
                continue
        if search:
            blob = json.dumps(ev, default=_json_default, ensure_ascii=False).lower()
            if search not in blob:
                continue
        out.append(ev)
    return out


def _cmd_runs(reader: _AuditReader, args: argparse.Namespace) -> None:
    runs = reader.list_runs(limit=args.limit)
    if args.json:
        print(json.dumps(runs, indent=2, default=_json_default, ensure_ascii=False))
        return
    if not runs:
        print("No audit runs recorded yet.")
        return
    print(f"{'RUN ID':<38} {'STARTED (UTC)':<21} {'STATUS':<10} {'DAY':>4} {'EVTS':>6} {'LLM':>5} {'DLG':>5} {'TRD':>5}  REV")
    print("-" * 120)
    for r in runs:
        rid = str(r.get("runId", ""))
        started = str(r.get("startedAt", ""))[:19].replace("T", " ")
        st = f"ended({r.get('endReason') or 'x'})" if r.get("endedAt") else "active"
        print(
            f"{rid:<38} {started:<21} {st:<10} {int(r.get('lastDay') or 1):>4} "
            f"{int(r.get('eventCount') or 0):>6} {int(r.get('llmCallCount') or 0):>5} "
            f"{int(r.get('dialogueCount') or 0):>5} {int(r.get('tradeCount') or 0):>5}  "
            f"{r.get('revision') or '-'}"
        )


def _cmd_events(reader: _AuditReader, args: argparse.Namespace) -> None:
    run_id = reader.resolve_run_id(args.run)
    events = reader.list_events(run_id, limit=args.scan_limit)
    filtered = _filter_events(events, args)
    if args.tail:
        filtered = filtered[-args.limit :]
    else:
        filtered = filtered[: args.limit]
    if args.json:
        print(json.dumps(filtered, indent=2, default=_json_default, ensure_ascii=False))
        return
    print(f"Run: {run_id} | matched {len(filtered)} event(s) (scanned {len(events)})")
    print("-" * 120)
    for ev in filtered:
        actors = ",".join(ev.get("actorIds") or [])
        print(
            f"#{int(ev.get('seq') or 0):05d} D{int(ev.get('day') or 0):02d} {ev.get('clock', '--:--')} "
            f"[{ev.get('category')}/{ev.get('eventType')}] ({actors or '-'}) {ev.get('summary', '')}"
        )
        if args.full:
            print(json.dumps(ev.get("payload", {}), indent=2, default=_json_default, ensure_ascii=False))
            print("-" * 60)


def _cmd_prompts(reader: _AuditReader, args: argparse.Namespace) -> None:
    run_id = reader.resolve_run_id(args.run)
    events = reader.list_events(run_id, limit=args.scan_limit)
    ns = argparse.Namespace(
        category="llm_call",
        event_type=args.operation,
        actor=args.actor,
        day=args.day,
        min_day=args.min_day,
        max_day=args.max_day,
        search=args.search,
    )
    filtered = _filter_events(events, ns)
    filtered = filtered[-args.limit :] if args.tail else filtered[: args.limit]
    if not filtered:
        print(f"No matching llm_call events in {run_id}.")
        return
    for ev in filtered:
        p = ev.get("payload") or {}
        print("=" * 100)
        print(
            f"#{int(ev.get('seq') or 0):05d} D{ev.get('day')} {ev.get('clock')} | op={p.get('operation')} | "
            f"status={p.get('status')} | model={p.get('modelId')} | latency={p.get('latencyMs')}ms | "
            f"actors={ev.get('actorIds')} | usage={p.get('tokenUsage')}"
        )
        if p.get("error"):
            print(f"ERROR: {p['error']}")
        if "systemPrompt" in p:
            print("\n--- SYSTEM PROMPT ---")
            print(p["systemPrompt"])
        if "userPrompt" in p:
            print("\n--- USER PROMPT ---")
            print(p["userPrompt"])
        if "rawResponse" in p:
            print("\n--- RAW RESPONSE ---")
            print(p["rawResponse"])
        else:
            print("\n(Prompt/response text omitted: DETAILED_AUDIT_LOG_INCLUDE_PROMPTS=false)")


def _cmd_export(reader: _AuditReader, args: argparse.Namespace) -> None:
    run_id = reader.resolve_run_id(args.run)
    run_meta = reader.get_run(run_id)
    events = reader.list_events(run_id, limit=args.scan_limit)
    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with out_path.open("w", encoding="utf-8") as fh:
        fh.write(json.dumps({"_kind": "run_meta", "run": run_meta}, default=_json_default, ensure_ascii=False) + "\n")
        for ev in events:
            fh.write(json.dumps(ev, default=_json_default, ensure_ascii=False) + "\n")
    print(f"Exported {len(events)} events for {run_id} -> {out_path}")


def _cmd_summary(reader: _AuditReader, args: argparse.Namespace) -> None:
    run_id = reader.resolve_run_id(args.run)
    run_meta = reader.get_run(run_id) or {}
    events = reader.list_events(run_id, limit=args.scan_limit)
    cats = Counter(str(e.get("category", "")) for e in events)
    etypes = Counter(str(e.get("eventType", "")) for e in events)
    llm_events = [e for e in events if e.get("category") == "llm_call"]
    llm_status = Counter(str((e.get("payload") or {}).get("status", "")) for e in llm_events)
    latencies = [int((e.get("payload") or {}).get("latencyMs") or 0) for e in llm_events]
    prompt_toks = sum(int(((e.get("payload") or {}).get("tokenUsage") or {}).get("promptTokens") or 0) for e in llm_events)
    cand_toks = sum(int(((e.get("payload") or {}).get("tokenUsage") or {}).get("candidatesTokens") or 0) for e in llm_events)
    snaps = [e for e in events if e.get("category") == "state_snapshot"]
    latest_state = (snaps[-1].get("payload") or {}).get("state") if snaps else None

    report: dict[str, Any] = {
        "runId": run_id,
        "worldId": run_meta.get("worldId"),
        "revision": run_meta.get("revision"),
        "startedAt": run_meta.get("startedAt"),
        "endedAt": run_meta.get("endedAt"),
        "previousRunId": run_meta.get("previousRunId"),
        "totalEvents": len(events),
        "byCategory": dict(cats.most_common()),
        "topEventTypes": dict(etypes.most_common(15)),
        "llm": {
            "calls": len(llm_events),
            "byStatus": dict(llm_status),
            "medianLatencyMs": int(median(latencies)) if latencies else 0,
            "maxLatencyMs": max(latencies) if latencies else 0,
            "promptTokensTotal": prompt_toks,
            "candidatesTokensTotal": cand_toks,
        },
        "stateSnapshots": len(snaps),
    }
    if latest_state:
        villagers = latest_state.get("villagers") or []
        wallets = sorted(int(v.get("gold") or 0) for v in villagers)
        rels = latest_state.get("relationships") or []
        tiers = Counter(str(r.get("tier", "NORMAL")) for r in rels)
        moods = Counter(str(v.get("mood", "")) for v in villagers)
        conflicts = latest_state.get("conflicts") or []
        mkt = latest_state.get("market") or {}
        player_gold = int((latest_state.get("playerAvatar") or {}).get("gold") or 0)
        treasury_gold = int(mkt.get("treasuryGold") or 0)
        exports_gold = int(mkt.get("totalExternalExportsGold") or 0)
        imports_gold = int(mkt.get("totalExternalImportsGold") or 0)
        sinks_gold = int(mkt.get("totalExternalSinksGold") or 0)
        tax_gold = int(mkt.get("totalTaxCollectedGold") or 0)
        m1_actual = sum(wallets) + player_gold + treasury_gold
        # Derive initial world gold from snapshot_run_started when present so 1,025g legacy runs, 1,045g runs, and v2.29 import runs all reconcile cleanly.
        start_state = next(
            ((e.get("payload") or {}).get("state") for e in snaps if e.get("eventType") == "snapshot_run_started"),
            None,
        )
        if start_state:
            s_vill = sum(int(v.get("gold") or 0) for v in (start_state.get("villagers") or []))
            s_player = int((start_state.get("playerAvatar") or {}).get("gold") or 0)
            s_mkt = start_state.get("market") or {}
            s_treas = int(s_mkt.get("treasuryGold") or 0)
            s_exp = int(s_mkt.get("totalExternalExportsGold") or 0)
            s_imp = int(s_mkt.get("totalExternalImportsGold") or 0)
            s_sink = int(s_mkt.get("totalExternalSinksGold") or 0)
            initial_world_gold = s_vill + s_player + s_treas - s_exp + s_imp + s_sink
        else:
            initial_world_gold = 1045
        m1_expected = initial_world_gold + exports_gold - imports_gold - sinks_gold
        mastery_tiers = Counter(str(v.get("craftMasteryTier", "APPRENTICE")) for v in villagers)
        report["latestSnapshot"] = {
            "day": latest_state.get("day"),
            "gameMinute": latest_state.get("gameMinute"),
            "speed": latest_state.get("speed"),
            "marketVolumeGold": mkt.get("totalVolumeGold"),
            "inflationIndex": mkt.get("inflationIndex"),
            "treasuryGold": treasury_gold,
            "totalExternalExportsGold": exports_gold,
            "totalExternalImportsGold": imports_gold,
            "totalExternalSinksGold": sinks_gold,
            "totalTaxCollectedGold": tax_gold,
            "moneySupplyGold": m1_actual,
            "ledgerExpected": m1_expected,
            "ledgerDiff": m1_actual - m1_expected,
            "masteryTiers": dict(mastery_tiers),
            "wallets": {
                "min": wallets[0] if wallets else 0,
                "median": median(wallets) if wallets else 0,
                "max": wallets[-1] if wallets else 0,
                "sumWithPlayer": sum(wallets) + player_gold,
                "gini": _gini(wallets),
            },
            "relationshipTiers": dict(tiers),
            "moods": dict(moods),
            "conflicts": [
                {"id": c.get("conflictId"), "scope": c.get("scope"), "title": c.get("title"), "status": c.get("status"), "tension": c.get("tension")}
                for c in conflicts
            ],
        }
    print(json.dumps(report, indent=2, default=_json_default, ensure_ascii=False))


def main() -> None:
    dotenv = _load_dotenv_if_present()
    default_backend = os.getenv("STORAGE_BACKEND") or dotenv.get("STORAGE_BACKEND") or "firestore"
    default_project = os.getenv("GOOGLE_CLOUD_PROJECT") or dotenv.get("GOOGLE_CLOUD_PROJECT") or ""
    default_db = os.getenv("FIRESTORE_DATABASE") or dotenv.get("FIRESTORE_DATABASE") or "(default)"
    default_col = os.getenv("DETAILED_AUDIT_LOG_COLLECTION") or dotenv.get("DETAILED_AUDIT_LOG_COLLECTION") or "audit_runs"
    default_sq = os.getenv("LOCAL_SQLITE_PATH") or dotenv.get("LOCAL_SQLITE_PATH") or "./data/world_sim.sqlite3"

    parser = argparse.ArgumentParser(description="Inspect persistent World-Sim detailed audit logs.")
    parser.add_argument("--backend", choices=["firestore", "sqlite"], default=default_backend)
    parser.add_argument("--project", default=default_project)
    parser.add_argument("--database", default=default_db)
    parser.add_argument("--collection", default=default_col)
    parser.add_argument("--sqlite", default=default_sq)
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_runs = sub.add_parser("runs", help="List recorded simulation runs (survives resets)")
    p_runs.add_argument("--limit", type=int, default=20)
    p_runs.add_argument("--json", action="store_true")

    def _add_filter_args(sp: argparse.ArgumentParser) -> None:
        sp.add_argument("--run", default="latest", help="Run ID or 'latest'")
        sp.add_argument("--actor", help="Filter by villager/player ID substring")
        sp.add_argument("--day", type=int, help="Exact in-game day")
        sp.add_argument("--min-day", type=int)
        sp.add_argument("--max-day", type=int)
        sp.add_argument("--search", help="Case-insensitive substring search in event JSON")
        sp.add_argument("--scan-limit", type=int, default=50000)

    p_ev = sub.add_parser("events", help="List/filter recorded audit events")
    _add_filter_args(p_ev)
    p_ev.add_argument("--category", help="Comma-separated categories (e.g. conflict,trade,dialogue)")
    p_ev.add_argument("--event-type", help="Comma-separated eventType values")
    p_ev.add_argument("--limit", type=int, default=50)
    p_ev.add_argument("--tail", action="store_true", help="Show the last N matching events")
    p_ev.add_argument("--full", action="store_true", help="Print full JSON payload for each event")
    p_ev.add_argument("--json", action="store_true")

    p_pr = sub.add_parser("prompts", help="Inspect Gemini system/user prompts and raw responses")
    _add_filter_args(p_pr)
    p_pr.add_argument("--operation", help="Comma-separated LLM operation names")
    p_pr.add_argument("--limit", type=int, default=10)
    p_pr.add_argument("--tail", action="store_true")

    p_ex = sub.add_parser("export", help="Export an entire run to JSONL")
    p_ex.add_argument("--run", default="latest")
    p_ex.add_argument("--out", required=True)
    p_ex.add_argument("--scan-limit", type=int, default=50000)

    p_sum = sub.add_parser("summary", help="Print diagnostic summary for a run")
    p_sum.add_argument("--run", default="latest")
    p_sum.add_argument("--scan-limit", type=int, default=50000)

    args = parser.parse_args()
    # If user explicitly passed --project without --backend, prefer firestore
    if "--project" in sys.argv and "--backend" not in sys.argv:
        args.backend = "firestore"
    reader = _AuditReader(
        backend=args.backend,
        project=args.project,
        database=args.database,
        collection=args.collection,
        sqlite_path=args.sqlite,
    )
    if args.cmd == "runs":
        _cmd_runs(reader, args)
    elif args.cmd == "events":
        _cmd_events(reader, args)
    elif args.cmd == "prompts":
        _cmd_prompts(reader, args)
    elif args.cmd == "export":
        _cmd_export(reader, args)
    elif args.cmd == "summary":
        _cmd_summary(reader, args)


if __name__ == "__main__":
    main()
