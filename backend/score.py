"""Reproducible local benchmark. Network generation requires an explicit --live."""
import argparse
from collections import Counter
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
import json
import math
import os
from pathlib import Path
from time import perf_counter

import httpx

from agent import ModelError, Provider, Question, propose
from execution import reviewer, run
from guard import Rejected
from main import engine, model_settings, read_catalog, root

EVAL = root / "evaluation"


def cell(v):
    if v is None or isinstance(v, bool):
        return type(v).__name__, v
    try:
        return "number", Decimal(str(v))
    except InvalidOperation:
        return "text", v


def equivalent(rows, expected):
    # Reference cases with multiple rows specify order and tie breaks.
    return [[cell(v) for v in r] for r in rows] == [[cell(v) for v in r] for r in expected]


def sample(cases, limit):
    # Interleave controls and question families before taking repeated variants.
    controls = [c for c in cases if c["action"] != "query"]
    sql = sorted((c for c in cases if c["action"] == "query"), key=lambda c: c["id"].split("-")[-1])
    order = []
    for i, case in enumerate(sql):
        order.append(case)
        if i % 13 == 0:
            order.extend(controls[i // 13::8])
    return order[:limit]


def score(cases, gold, catalog, provider=None, mode="full", audit=False, db=None):
    db = engine if db is None else db
    outcomes = []
    for case in cases:
        start = perf_counter()
        expected = case["action"]
        item = dict(id=case["id"], expected=expected)
        try:
            if provider is None:
                action, sql = "query", case["sql"]
            else:
                proposal = propose(Question(question=case["question"]), catalog, provider, mode,
                                   reviewer(db, catalog, case["question"], mode=="planned"))
                action, sql = proposal.action, proposal.sql
                if audit:
                    item["sql"] = sql
                    item["tables"] = proposal.tables
            item["action"] = action
            if expected != action:
                item["outcome"] = "wrong_action"
            elif action != "query":
                item["outcome"] = "correct_action"
            else:
                result = run(db, catalog, sql, question=case["question"], execute=True, planned=mode=="planned")
                if not result["executed"]:
                    item["outcome"] = "held"
                    item["issues"] = [f["code"] for f in result["semantic"]["findings"]]
                elif result["truncated"]:
                    item["outcome"] = "truncated"
                elif equivalent(result["rows"], gold[case["id"]]):
                    item["outcome"] = "matched"
                else:
                    item["outcome"] = "mismatch"
        except Rejected as exc:
            if audit:
                item["reason"] = str(exc)
            item["outcome"] = "rejected"
        except ModelError as exc:
            if exc.status in (429, 503):
                raise
            item["outcome"] = "provider_error"
            if audit:
                item["reason"] = str(exc)
        if provider:
            item["route"] = getattr(provider, "route", mode)
            item["repairs"] = getattr(provider, "repairs", 0)
            item.update(getattr(provider, "usage", {}))
        item["ms"] = round(1000 * (perf_counter() - start), 2)
        outcomes.append(item)
    return summarize(outcomes, provider, mode)


def summarize(outcomes, provider, mode):
    elapsed = sorted(r["ms"] for r in outcomes)
    counts = Counter(r["outcome"] for r in outcomes)
    return dict(kind="live" if provider else "reference", mode=mode if provider else None,
                model=provider.model if provider else None, cases=len(outcomes),
                sql_cases=sum(r["expected"] == "query" for r in outcomes),
                matched=counts["matched"], counts=dict(counts),
                tokens={k:sum(r.get(k) or 0 for r in outcomes) for k in ("input_tokens","output_tokens")},
                usage_count=sum(r.get("input_tokens") is not None for r in outcomes),
                decisions_correct=sum(r.get("action") == r["expected"] for r in outcomes) if provider else None,
                p50_ms=elapsed[math.ceil(.5*len(elapsed))-1], p95_ms=elapsed[math.ceil(.95*len(elapsed))-1],
                details=outcomes)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true", help="Generate SQL using the configured model. May bill tokens.")
    parser.add_argument("--mode", choices=["full", "hybrid", "both"], default="both")
    parser.add_argument("--limit", type=int, choices=range(1, 121), metavar="1..120")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if os.getenv("VERITY_STORE") != "local":
        parser.error("Use the isolated local synthetic store (VERITY_STORE=local)")
    cases = json.loads((EVAL / "cases.json").read_text())
    gold = json.loads((EVAL / "expected.json").read_text())
    path = args.output or EVAL / ("live.json" if args.live else "reference.json")
    catalog = read_catalog()
    with httpx.Client(timeout=60, trust_env=False) as client:
        if args.live:
            try:
                provider = Provider(model_settings, client)
                batch = sample(cases, args.limit or 3)
                modes = ("full", "hybrid") if args.mode == "both" else (args.mode,)
                reports = [score(batch, gold, catalog, provider, mode) for mode in modes]
            except ModelError as e:
                parser.error(str(e))
        else:
            batch = [c for c in cases if c["action"] == "query"][:args.limit]
            reports = [score(batch, gold, catalog)]
    data = dict(measured_utc=datetime.now(timezone.utc).isoformat(), runs=reports)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=2) + "\n")
    tmp.replace(path)
    for r in reports:
        print({k:v for k,v in r.items() if k != "details"})
    if not args.live and reports[0]["matched"] != len(batch):
        raise SystemExit("Fixture mismatch")


if __name__ == "__main__":
    main()
