"""Offline controls only. Do not pass API or model input to the fixture runner."""
import argparse
import json

from execution import run
from guard import validate
from main import engine, read_catalog, root

DIRECTORY = root / "evaluation"


def measure(business=False):
    catalog = read_catalog()
    cases = json.loads((DIRECTORY / "semantic_cases.json").read_text())
    controls = json.loads((DIRECTORY / "cases.json").read_text())
    results = []
    with engine.connect() as db, db.begin():
        db.exec_driver_sql("SET TRANSACTION READ ONLY")
        db.exec_driver_sql("SET LOCAL statement_timeout = '5s'")
        if db.exec_driver_sql("SELECT current_user").scalar_one() != "verity_reader":
            raise RuntimeError("Use the restricted fixture reader")
        for case in cases:
            pair = {"id": case["id"], "expected": case["expected"]}
            for label in ("correct", "flawed"):
                sql = case[label]
                review = run(engine, catalog, sql, question=case["question"] if business else None)["semantic"]
                pair[label] = [issue["code"] for issue in review["findings"]]
                # Trusted, versioned controls intentionally include wrong queries.
                canonical, _ = validate(sql, catalog)
                value = db.exec_driver_sql(canonical.replace("%", "%%")).scalar_one()
                pair[label + "_value"] = str(value)
            if pair["correct_value"] == pair["flawed_value"]:
                raise ValueError(f"Indistinguishable fixture: {case['id']}")
            results.append(pair)
    flagged = []
    for case in controls:
        if case["action"] == "query" and run(engine, catalog, case["sql"],
                                             question=case["question"] if business else None)["semantic"]["findings"]:
            flagged.append(case["id"])
    total = sum(c["action"] == "query" for c in controls)
    tp = sum(bool(r["flawed"]) for r in results)
    fp = sum(bool(r["correct"]) for r in results)
    return dict(pairs=len(results), detected=tp, missed=[r["id"] for r in results if not r["flawed"]],
                detection_rate=tp / len(results), false_positives=fp, false_positive_rate=fp / len(results),
                reference_count=total, reference_flags=flagged, details=results)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--business", action="store_true")
    enabled = parser.parse_args().business
    report = measure(enabled)
    name = "business_results.json" if enabled else "semantic_results.json"
    (DIRECTORY / name).write_text(json.dumps(report, indent=2) + "\n")
    print({k: v for k, v in report.items() if k != "details"})
