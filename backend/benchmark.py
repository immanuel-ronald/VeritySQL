"""Benchmark action selection. Model SQL is recorded, never executed."""
import argparse
import json
from collections import Counter
from pathlib import Path

import httpx

from agent import ModelError, Provider, Question, propose
from main import discover, engine, model_settings, root


def benchmark(cases, catalog, provider, output, mode="full"):
    counts, correct = Counter(), Counter()
    for case in cases:
        expected = case["action"]
        draft = propose(Question(question=case["question"]), catalog, provider, mode)
        counts[expected] += 1
        correct[expected] += int(draft.action == expected)
        print(json.dumps({"id": case["id"], "model": provider.model, "mode": mode,
                          "expected_action": expected, "proposal": draft.model_dump()}),
              file=output, flush=True)
    return {action: (correct[action], total) for action, total in counts.items()}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=["full", "hybrid"], default="full")
    parser.add_argument("--limit", type=int, choices=range(1, 121), default=3, metavar="1..120")
    parser.add_argument("--output", type=Path, default=root / "baseline.jsonl")
    args = parser.parse_args()
    cases = json.loads((root / "evaluation/cases.json").read_text())
    # Include one of each decision in the default smoke run.
    cases.sort(key=lambda c: c["id"] not in {"q1-1", "p1", "p9"})
    try:
        with httpx.Client(timeout=60, trust_env=False) as client:
            provider = Provider(model_settings, client)
            catalog = discover(engine)
            with args.output.open("x", encoding="utf-8") as output:
                scores = benchmark(cases[:args.limit], catalog, provider, output, args.mode)
        print("Action matches (correct, total):", scores)
    except (ModelError, FileExistsError) as exc:
        parser.error(str(exc))
