"""Shared store vocabulary and conservative checks of requested metric shapes."""
import re
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field
from sqlglot import exp, parse_one
from sqlglot.optimizer.scope import traverse_scope

from semantic import conjuncts


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Metric(Strict):
    aliases: list[str] = Field(min_length=1)
    definition: str
    calculation: Literal["average", "total", "net", "merchandise"]
    tables: list[str] = Field(min_length=1)
    status: str | None = None


class Knowledge(Strict):
    rules: list[str]
    cities: dict[str, list[str]]
    metrics: dict[str, Metric]


BOOK = Knowledge.model_validate(yaml.safe_load(Path(__file__).with_name("business.yaml").read_text()))
PROMPT = "\n".join(BOOK.rules + [
    f"{', '.join(m.aliases)}: {m.definition} Required order status: {m.status or 'as requested'}."
    for m in BOOK.metrics.values()
])


def phrase(text, value):
    return re.search(r"(?<!\w)" + re.escape(value) + r"(?!\w)", text, re.I)


def metrics(text):
    # Prefer longer phrases so average completed order value has a single meaning.
    found = []
    for alias, key in sorted(((a, k) for k, m in BOOK.metrics.items() for a in m.aliases),
                             key=lambda p: -len(p[0])):
        match = phrase(text, alias)
        if match:
            text = re.sub(match.re, " ", text)
            if key not in found:
                found.append(key)
    return found


def is_field(node, table, name, sources, catalog):
    if not isinstance(node, exp.Column) or node.name != name:
        return False
    if node.table:
        return sources.get(node.table) == table
    return [t for t in sources.values() if t in catalog.tables and
            any(c.name == name for c in catalog.tables[t].columns)] == [table]


def check_metric(sql, question, catalog):
    keys = metrics(question)
    issues = []

    def flag(code, detail, suggestion):
        issues.append(dict(code=code, detail=detail, suggestion=suggestion))

    if not keys:
        if re.search(r"\b(revenue|sales)\b", question, re.I):
            flag("AMBIGUOUS_METRIC", "Revenue definition missing.", "Choose gross or net revenue.")
        return keys, issues
    root = list(traverse_scope(parse_one(sql, read="postgres")))[-1]
    # Follow single-source presentation layers (ranking, ordering and filtering).
    # Do not search unrelated CTEs for evidence that a metric was computed.
    while len(root.selected_sources) == 1:
        child = next(iter(root.selected_sources.values()))[1]
        if not hasattr(child, "selected_sources"):
            break
        root = child
    sources = {a: t.name for a, (_, t) in root.selected_sources.items() if isinstance(t, exp.Table)}
    select = root.expression
    where = select.args.get("where")
    terms = list(conjuncts(where.this)) if where else []
    for join in select.args.get("joins", []):
        if not join.side and join.kind in ("", "INNER"):
            terms.extend(conjuncts(join.args.get("on")))

    def field(node, table, name):
        return is_field(node, table, name, sources, catalog)

    for key in keys:
        metric = BOOK.metrics[key]
        status = metric.status or ("completed" if phrase(question, "completed") else None)
        if status and not any(
            field(a, "orders", "status") and isinstance(b, exp.Literal) and b.is_string and b.this == status
            for term in terms if isinstance(term, exp.EQ)
            for a, b in [(term.left, term.right), (term.right, term.left)]
        ):
            flag("MISSING_STATUS", f"{key} requires order status {status}.",
                 f"Apply orders.status = '{status}' where the metric is computed.")
        kind = exp.Avg if metric.calculation == "average" else exp.Sum
        args = [agg.this.unnest() for projection in select.expressions for agg in projection.find_all(kind)
                if agg.find_ancestor(exp.Select) is select]
        if metric.calculation == "merchandise":
            if not any(field(a, "order_items", "quantity") and field(b, "order_items", "unit_price")
                       for arg in args if isinstance(arg, exp.Mul)
                       for a, b in [(arg.left, arg.right), (arg.right, arg.left)]):
                flag("HISTORICAL_PRICE", "Sale-time line value not verified.", metric.definition)
        elif metric.calculation == "net":
            if not any(isinstance(arg, exp.Sub) and field(arg.left, "orders", "total")
                       and refund_join(select, root, arg.right, sources, catalog) for arg in args):
                flag("NET_FORMULA", "Could not verify refund subtraction by order.", metric.definition)
        elif not any(field(arg, "orders", "total") for arg in args):
            flag("METRIC_EXPRESSION", f"Could not verify {key}.", metric.definition)
    return keys, issues


def refund_join(select, root, deduction, sources, catalog):
    if not isinstance(deduction, exp.Coalesce) or not isinstance(deduction.this, exp.Column):
        return False
    if len(deduction.expressions) != 1 or deduction.expressions[0].sql() != "0":
        return False
    col = deduction.this
    for join in select.args.get("joins", []):
        if join.side != "LEFT" or join.this.alias_or_name != col.table:
            continue
        child = root.sources.get(col.table)
        if not hasattr(child, "selected_sources"):
            continue
        origin = {a: t.name for a, (_, t) in child.selected_sources.items() if isinstance(t, exp.Table)}
        inner = child.expression
        group = inner.args.get("group")
        if not group or len(group.expressions) != 1 or not is_field(
                group.expressions[0], "payments", "order_id", origin, catalog):
            continue
        outputs = {p.alias_or_name: p.unalias() for p in inner.expressions}
        amount = outputs.get(col.name)
        if not isinstance(amount, exp.Sum) or not is_field(amount.this, "refunds", "amount", origin, catalog):
            continue
        for term in conjuncts(join.args.get("on")):
            if isinstance(term, exp.EQ):
                for a, b in [(term.left, term.right), (term.right, term.left)]:
                    if (is_field(a, "orders", "id", sources, catalog) and isinstance(b, exp.Column)
                            and b.table == col.table and is_field(outputs.get(b.name), "payments",
                                                                  "order_id", origin, catalog)):
                        return True
    return False
