from catalog import Catalog, Table
from planner import checks, intent, clarification, plan_context
from agent import EXAMPLES

schema = Catalog(tables={"orders": Table(columns=[], indexes=[], primary_key=["id"])}, relationships=[])


def test_plan_checks():
    q = "How many distinct customers placed completed orders in 2025?"
    assert len(checks("SELECT count(*) FROM orders", q, schema)) == 3
    assert not checks("""SELECT count(DISTINCT customer_id) FROM orders WHERE status='completed'
        AND placed >= DATE '2025-01-01' AND placed < DATE '2026-01-01'""", q, schema)
    assert checks("SELECT id FROM orders LIMIT 3", "Which three orders have the largest totals?", schema)
    assert not intent("Orders costing over 2025", schema).year


def test_clarify():
    assert clarification("Who is the best employee?")
    assert not clarification("Best products by volume")
    assert clarification("Recent shipments")


def test_example_ranking_and_small_schema():
    _, route, steps, examples = plan_context("Count orders per employee", schema, EXAMPLES)
    assert route == "full" and len(examples)==1 and steps
    assert not plan_context("Show timestamps", schema, EXAMPLES)[-1]
