"""Execute only the trusted, reviewed reference queries. Never run model output here."""
import argparse
import json
from decimal import Decimal

from store import ROOT, connect

EVAL = ROOT / "evaluation"
GOLD = EVAL / "expected.json"


def verify(db):
    def scalar(sql):
        return db.execute(sql).fetchone()[0]

    def check(sql, expected):
        actual = scalar(sql)
        if actual != expected:
            raise ValueError(f"{sql}: expected {expected}, got {actual}")

    for table, size in {"customers": 10000, "orders": 50000, "order_items": 150000}.items():
        check(f"select count(*) from {table}", size)
    check("show transaction_read_only", "on")
    check("select count(*) from pg_tables where schemaname='analytics'", 15)
    check("""select count(*) from orders o left join coupons c on c.id=o.coupon_id
          where total is distinct from (select round(sum(unit_price*quantity)*(100-coalesce(c.pct,0))/100,2)
          from order_items where order_id=o.id)""", 0)
    check("""select count(*) from orders o left join
          (select order_id,sum(amount) amt from payments where status='captured' group by 1) p
          on p.order_id=o.id where coalesce(amt,0) <> case when o.status in ('completed','shipped')
          then total else 0 end""", 0)
    check("""select count(*) from payments p join
          (select payment_id,sum(amount) amt from refunds group by 1) r on r.payment_id=p.id
          where p.status<>'captured' or r.amt>p.amount""", 0)
    gross = scalar("select sum(total) from orders where status='completed'")
    inflated = scalar("select sum(total) from orders o join order_items i on i.order_id=o.id where status='completed'")
    if inflated <= gross:
        raise ValueError("Missing join fan-out")
    print(f"Completed INR {gross:,}, incorrect item join INR {inflated:,}")
    return gross


def results(db):
    db.execute("set search_path=analytics")
    gross = verify(db)
    cases = json.loads((EVAL / "cases.json").read_text())
    answers = {}
    for case in cases:
        if case["action"] != "query":
            continue
        rows = db.execute(case["sql"]).fetchall()
        if not rows or any(value is None for row in rows for value in row):
            raise ValueError(case["id"])
        answers[case["id"]] = [[str(v) if isinstance(v, Decimal) else v for v in row] for row in rows]
    if len(answers) != 104 or len({c["id"] for c in cases}) != 120:
        raise ValueError("Unexpected case count")
    def total(n):
        return sum(Decimal(answers[f"q{n}-{i}"][0][0]) for i in range(1, 5))
    if total(14) != gross or total(15) != gross - total(17):
        raise ValueError("Revenue reconciliation failed")
    return answers


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--compose", action="store_true")
    parser.add_argument("--snapshot", action="store_true")
    args = parser.parse_args()
    with connect(compose=args.compose) as db, db.transaction():
        answers = results(db)
    if args.snapshot:
        GOLD.write_text(json.dumps(answers, indent=2) + "\n")
        print("Saved", len(answers), "reference answers")
    else:
        expected = json.loads(GOLD.read_text())
        errors = [k for k in answers.keys() | expected.keys() if answers.get(k) != expected.get(k)]
        if errors:
            raise SystemExit(f"Different results: {sorted(errors)}")
        print("104/104 SQL reference results matched")
