"""Paired generation benchmark on the synthetic VeritySQL fixture."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import json
import os
from time import perf_counter

import httpx
from score import EVAL, Provider, model_settings, read_catalog, sample, score, summarize
from retrieval import retrieve


def paired(runs):
    full, hybrid = [{r["id"] for r in run["details"] if r["outcome"] == "matched"} for run in runs]
    return {"both": sorted(full & hybrid), "full_only": sorted(full - hybrid),
            "hybrid_only": sorted(hybrid - full),
            "neither": sorted({r["id"] for r in runs[0]["details"] if r["expected"] == "query"} - full - hybrid)}


def compare(report):
    """Group SQL variants together when counting independent template wins."""
    runs = report["runs"]
    result = paired(runs)
    families = {}
    for arm, run in enumerate(runs):
        for row in run["details"]:
            if row["expected"] != "query":
                continue
            key = row["id"].split("-")[0]
            families.setdefault(key, [0, 0])[arm] += int(row["outcome"] == "matched")
    print("Paired SQL results:", {k:len(v) for k,v in result.items()})
    print("Matched variants by family (full, hybrid):", {k:v for k,v in families.items() if any(v)})
    for run in runs:
        print(run["mode"], "by task:")
        for expected in ("query","clarify","decline"):
            rows = [r for r in run["details"] if r["expected"] == expected]
            print(expected, {k:sum(r["outcome"] == k for r in rows)
                             for k in sorted({r["outcome"] for r in rows})})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--limit", type=int, default=120, choices=range(1,121), metavar="1..120")
    parser.add_argument("--workers", type=int, default=4, choices=range(1,5))
    parser.add_argument("--library", action="store_true", help="Use separate library holdout")
    parser.add_argument("--fresh", action="store_true")
    parser.add_argument("--planned", action="store_true")
    parser.add_argument("--hosted", action="store_true", help="Send synthetic fresh questions and schema to OpenAI")
    args = parser.parse_args()
    if args.hosted and (not args.fresh or not model_settings.openai_api_key):
        parser.error("--hosted requires --fresh and OPENAI_API_KEY")
    if args.hosted:
        model_settings.verity_provider = "openai"
        model_settings.verity_model = "gpt-5.4-mini"
        model_settings.verity_format = "verbose"
    if os.getenv("VERITY_STORE") != "local" or model_settings.verity_provider not in (["openai"] if args.hosted else ["llamacpp"]):
        parser.error("Requires local fixture and llama.cpp")
    cases = sample(json.loads((EVAL / "cases.json").read_text()), args.limit)
    gold = json.loads((EVAL / "expected.json").read_text())
    db = None
    if args.library:
        from library_fixture import fixture
        db, catalog, cases, gold = fixture()
        cases = cases[:args.limit]
    else:
        catalog = read_catalog()
    if retrieve("Count books" if args.library else "Completed orders by city", catalog)[1]["mode"] != "hybrid":
        raise RuntimeError("Retrieval model unavailable")
    if args.planned and not args.fresh or args.library and args.fresh:
        parser.error("Use --planned with --fresh only, without --library")
    if args.fresh:
        from execution import run
        from main import engine
        cases = json.loads((EVAL / "fresh.json").read_text())[:args.limit]
        gold = {}
        for c in cases:
            if c["action"] == "query":
                ref = run(engine, catalog, c["sql"], execute=True, question=c["question"])
                if not ref["executed"] or ref["truncated"]:
                    raise ValueError((c["id"], ref["semantic"]))
                gold[c["id"]] = ref["rows"]
        cases = [{k:v for k,v in c.items() if k != "sql"} for c in cases]
    modes = ("planned",) if args.planned else ("full", "hybrid")
    results = {m: [] for m in modes}
    jobs = [(c, m) for i, c in enumerate(cases) for m in (modes if i % 2 == 0 else modes[::-1])]
    name = "library" if args.library else "phase11"
    if args.fresh:
        name = "fresh-planned" if args.planned else "fresh-controls"
    from re import sub
    model = model_settings.verity_model or ""
    suffix = {f"Qwen2.5-Coder-{size}-Instruct-Q4_K_M": size.lower() for size in ("3B", "1.5B")}
    name += "-" + suffix.get(model, sub(r"[^a-zA-Z0-9._-]", "_", model))
    if args.limit != 120:
        name += "-smoke"
    if model_settings.verity_format != "compact":
        name += "-verbose"
    audit = EVAL.parent / ".tools" / (name + ".jsonl")
    with httpx.Client(timeout=180, trust_env=False) as client:
        provider = Provider(model_settings, client)
        if not args.hosted:
            models = client.get("http://127.0.0.1:8091/v1/models", headers=provider.headers).raise_for_status().json()["data"]
            if provider.model not in [m["id"] for m in models]:
                raise RuntimeError("Server model differs from VERITY_MODEL")

        def request(job):
            case, mode = job
            worker = Provider(model_settings, client)
            return score([case], gold, catalog, worker, mode, audit=True, db=db)["details"][0]

        start = perf_counter()
        with audit.open("w", encoding="utf-8") as log, ThreadPoolExecutor(args.workers) as pool:
            for n, ((case, mode), row) in enumerate(zip(jobs, pool.map(request, jobs)), 1):
                print(json.dumps({"mode": mode, **row}), file=log, flush=True)
                results[mode].append({k:v for k,v in row.items() if k not in ("sql", "tables", "reason")})
                if n % 20 == 0 or n <= 6:
                    print(n, mode, case["id"], row["outcome"], row["ms"], flush=True)
        runs = [summarize(results[m], provider, m) for m in modes]
        output = dict(measured_utc=datetime.now(timezone.utc).isoformat(), workers=args.workers,
                      prompt_format=model_settings.verity_format,
                      elapsed_seconds=round(perf_counter()-start, 2), seed=42, temperature=0,
                      runs=runs, paired=paired(runs) if not args.planned else None)
        output.update(dataset="fresh" if args.fresh else "library" if args.library else "store", max_repairs=1)
        if args.hosted:
            output.update(seed=None, temperature=None)
        if args.fresh:
            import hashlib
            output["fixture_hash"] = hashlib.sha256(json.dumps([cases, gold], sort_keys=True).encode()).hexdigest()
        path = EVAL / (name + ".json")
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(output, indent=2)+"\n")
        tmp.replace(path)
        if not args.planned:
            compare(output)
        for r in runs:
            print({k:v for k,v in r.items() if k != "details"})


if __name__ == "__main__":
    main()
