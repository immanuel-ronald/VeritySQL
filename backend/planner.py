"""Question-only planning. No evaluation data or database access."""
from dataclasses import dataclass
import re

from sqlglot import parse_one, exp
from business import BOOK, metrics
from retrieval import GLOSSARY, terms, retrieve, connect

NUMBERS = dict(zip("one two three four five six seven eight nine ten".split(), range(1,11)))


@dataclass(frozen=True)
class Intent:
    aggregate: str
    grouped: bool
    distinct: bool
    limit: int | None
    statuses: tuple[str, ...]
    year: int | None

    def steps(self):
        steps = []
        if self.statuses:
            steps.append("Filter status by " + ", ".join(self.statuses))
        if self.year:
            steps.append(f"Filter orders.placed >= DATE '{self.year}-01-01' AND orders.placed < DATE '{self.year+1}-01-01'")
        if self.grouped:
            steps.append("Group by requested dimension")
        if self.aggregate:
            steps.append(self.aggregate + (" DISTINCT requested key" if self.distinct else " requested measure"))
        if self.limit:
            steps.append(f"ORDER BY requested ranking and tie breaks LIMIT {self.limit}")
        return steps


def intent(question, catalog):
    q = question.lower()
    store = "orders" in catalog.tables
    statuses = tuple(re.findall(r"\b(completed|pending|cancelled|captured|failed)\b", q)) if store else ()
    years = re.findall(r"\b(?:19|20)\d\d\b", q)
    year = (int(years[0]) if store and len(years)==1 and
            re.search(r"\b(?:in|during|for)\s+" + years[0], q) and
            re.search(r"\b(?:orders?|placed|sales|sold)\b", q) else None)
    limit = None
    if re.search(r"\b(top|bottom|lowest|highest|most|least|largest|smallest|cheapest|ranked)\b", q):
        match = re.search(r"\b(?:top |bottom |first |the |which )(\d+|" + "|".join(NUMBERS) + r")\b", q)
        if match:
            n = match[1]
            limit = int(n) if n.isdigit() and len(n)<5 else NUMBERS.get(n)
    aggregate = ""
    for pattern, op in [(r"how many|\bcounts?\b|number of", "COUNT"),
                        (r"average|mean", "AVG"), (r"\b(sum|combined|units sold)\b", "SUM"),
                        (r"highest|largest|maximum", "MAX"), (r"lowest|smallest|minimum", "MIN")]:
        if re.search(pattern, q) and not (limit and op in ("MIN", "MAX")):
            aggregate = op
            break
    grouped = bool(re.search(r"\b(each|per|grouped by|for every)\b", q))
    return Intent(aggregate, grouped, "distinct" in q.split(), limit, statuses, year)


def clarification(text):
    if re.search(r"\b(best|worst|popular|successful)\b", text, re.I) and not re.search(r"\b(by|based on)\b", text, re.I):
        return "Which metric should determine the ranking?"
    if re.search(r"\b(recent|recently|lately)\b", text, re.I) and not re.search(r"\d", text):
        return "What date range should I use?"


def plan_context(text, catalog, examples):
    plan = intent(text, catalog)
    subset, info = retrieve(text, catalog, "hybrid")
    words = terms(text)
    required = {name for name in catalog.tables if words & terms(name)}
    if "orders" in catalog.tables:
        required.update(t for key in metrics(text) for t in BOOK.metrics[key].tables)
        required.update(t for t in catalog.tables if words & terms(GLOSSARY.get(t, "")))
    route = "hybrid"
    if (not required or len(catalog.tables)<=6 or info["mode"]!="hybrid"
            or not required <= subset.tables.keys()
            or not connect(catalog, sorted(required)) <= subset.tables.keys()):
        subset, route = catalog, "full"
    ranked = []
    for tables, example, sql in examples:
        if tables <= subset.tables.keys():
            other = intent(example, catalog)
            score = len(words & terms(example)) + int(plan.grouped and other.grouped)
            score += 2 * bool(plan.aggregate and plan.aggregate == other.aggregate)
            if score:
                ranked.append((score, example, sql))
    steps = plan.steps()
    for fk in subset.relationships:
        if fk.child in required and fk.parent in required:
            steps.extend(f"Join {fk.child}.{a} = {fk.parent}.{b}"
                         for a,b in zip(fk.child_columns, fk.parent_columns))
    return subset, route, steps, sorted(ranked, reverse=True)[:2]


def checks(sql, question, catalog):
    """Additional conservative shape checks after PostgreSQL preflight."""
    plan = intent(question, catalog)
    tree = parse_one(sql, read="postgres")
    issues = []
    def issue(detail):
        issues.append(dict(code="PLAN_MISMATCH", detail=detail, suggestion="Reconcile SQL with the requested operation."))
    if plan.limit:
        limit = tree.args.get("limit")
        if not tree.args.get("order") or not limit or limit.expression.sql() != str(plan.limit):
            issue(f"Expected ORDER BY and LIMIT {plan.limit}")
    if plan.grouped and tree.find(exp.AggFunc) and not (tree.find(exp.Group) or tree.find(exp.Window)):
        issue("Missing grouping for requested dimension")
    if plan.distinct and plan.aggregate == "COUNT" and not any(c.find(exp.Distinct) for c in tree.find_all(exp.Count)):
        issue("Expected COUNT(DISTINCT key)")
    filters = [node for where in tree.find_all(exp.Where) for node in where.find_all(exp.EQ)]
    for value in plan.statuses:
        if not any(isinstance(eq.left, exp.Column) and eq.left.name == "status"
                   and isinstance(eq.right, exp.Literal) and eq.right.this == value for eq in filters):
            issue(f"Expected status = '{value}' in WHERE")
    if plan.year:
        dates = {(op.key, lit.this) for where in tree.find_all(exp.Where)
                 for op in where.find_all(exp.GTE, exp.LT)
                 if isinstance(op.left, exp.Column) and op.left.name=="placed"
                 for lit in op.right.find_all(exp.Literal)}
        if not {("gte", f"{plan.year}-01-01"), ("lt", f"{plan.year+1}-01-01")} <= dates:
            issue(f"Expected half-open placement date bounds for {plan.year}")
    return issues
