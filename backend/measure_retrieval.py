"""Offline retrieval quality, using reference SQL only as scoring labels."""
import json
import os

import tiktoken

from agent import context
from guard import validate
from main import read_catalog, root
from retrieval import retrieve
from setup_retrieval import TOKEN_CACHE


def measure(cases, catalog):
    os.environ["TIKTOKEN_CACHE_DIR"] = str(TOKEN_CACHE)
    tokenizer = tiktoken.get_encoding("o200k_base")
    labels = [(c, set(validate(c["sql"], catalog)[1])) for c in cases if c["action"] == "query"]
    results = {}
    for mode in ("full", "lexical", "ranked", "hybrid"):
        tokens = hits = total = fallbacks = 0
        missing = {}
        for case, required in labels:
            subset, trace = retrieve(case["question"], catalog, mode)
            tokens += len(tokenizer.encode_ordinary(json.dumps(context(subset))))
            hits += len(required.intersection(subset.tables))
            total += len(required)
            if trace["mode"] != mode:
                fallbacks += 1
            if diff := required.difference(subset.tables):
                missing[case["id"]] = sorted(diff)
        results[mode] = dict(questions=len(labels), complete=len(labels)-len(missing),
                             table_recall=round(hits/total, 4), mean_schema_tokens=round(tokens/len(labels), 1),
                             fallbacks=fallbacks, missing=missing)
    return results


if __name__ == "__main__":
    cases = json.loads((root / "evaluation/cases.json").read_text())
    report = measure(cases, read_catalog())
    print(json.dumps(report, indent=2))
    (root / "evaluation/retrieval.json").write_text(json.dumps(report, indent=2) + "\n")
