"""Fixed overview reports for the two-year synthetic store."""
import json
from pathlib import Path

from execution import run, Unavailable

ROOT = Path(__file__).resolve().parents[1]
PERIODS = {"2025": ("2025-01-01", "2026-01-01", "2024-01-01"),
           "H1 2025": ("2025-01-01", "2025-07-01", "2024-01-01"),
           "H2 2025": ("2025-07-01", "2026-01-01", "2024-07-01")}


def reports(engine, catalog, period):
    start, end, previous = PERIODS[period]
    def rows(sql):
        result = run(engine, catalog, sql, execute=True)
        if not result["executed"] or result["truncated"]:
            raise Unavailable("Incomplete report")
        return result["rows"]

    metrics = "sum(total), count(*), count(distinct customer_id), round(avg(total),2)"
    filters = f"""from orders where status='completed' and
        ((placed >= '{start}' and placed < '{end}') or
         (placed >= '{previous}' and placed < date '{previous}' + interval '{12 if period=='2025' else 6} months'))"""
    by_year = rows(f"select extract(year from placed), {metrics} {filters} group by 1 order by 1")
    monthly = rows(f"""select extract(year from placed), extract(month from placed), {metrics}
                       {filters} group by 1,2 order by 1,2""")
    units = rows(f"""select c.name, sum(i.quantity) from order_items i
                     join orders o on i.order_id=o.id join products p on i.product_id=p.id
                     join categories c on c.id=p.category_id where o.status='completed'
                     and o.placed >= '{start}' and o.placed < '{end}'
                     group by c.name order by 2 desc, 1""")
    if len(by_year) != 2 or len(monthly) != (24 if period == "2025" else 12) or not units:
        raise Unavailable("Incomplete report")
    return dict(totals=by_year, monthly=monthly, categories=units)


def evaluation():
    def load(name):
        return json.loads((ROOT / f"evaluation/{name}.json").read_text())
    output = dict(retrieval=load("retrieval"), semantic=load("semantic_results"),
                  business=load("business_results"))
    for name in ("reference", "live"):
        if (ROOT / f"evaluation/{name}.json").is_file():
            output[name] = load(name)
    output["fresh"] = []
    for size in ("3b", "1.5b"):
        names = [f"fresh-{mode}-{size}" for mode in ("controls", "planned")]
        if all((ROOT / f"evaluation/{name}.json").is_file() for name in names):
            controls, planned = map(load, names)
            if controls["fixture_hash"] == planned["fixture_hash"]:
                output["fresh"].extend(controls["runs"] + planned["runs"])
    return output


if __name__ == "__main__":
    import os
    if os.getenv("VERITY_STORE") != "local":
        raise SystemExit("Snapshots are only for the local synthetic store")
    from main import engine, read_catalog
    catalog = read_catalog()
    snapshot = {period: reports(engine, catalog, period) for period in PERIODS}
    (ROOT / "frontend/app/store.json").write_text(json.dumps(snapshot, indent=2) + "\n")
