"""Conservative, scope-local checks over guarded PostgreSQL, never raw user SQL."""
from dataclasses import dataclass
from itertools import combinations

import networkx as nx
from sqlglot import exp, parse_one
from sqlglot.optimizer.scope import traverse_scope


@dataclass
class Source:
    # Output field -> physical (table, column), or None for computed fields.
    fields: dict
    keys: list

    def unique(self, columns):
        return any(key and key <= columns for key in self.keys)


def physical(table, name):
    keys = [set(table.primary_key)]
    keys.extend(set(i.columns) for i in table.indexes if i.unique and not i.partial)
    return Source({c.name: (name, c.name) for c in table.columns}, keys)


def resolve(column, sources):
    if not isinstance(column, exp.Column):
        return None
    if column.table:
        return column.table if column.table in sources else None
    matches = [a for a, src in sources.items() if column.name in src.fields]
    return matches[0] if len(matches) == 1 else None


def projected(select, sources):
    fields = {}
    rename = {}
    for item in select.expressions:
        col = item.unalias()
        alias = resolve(col, sources)
        if isinstance(col, exp.Star) and len(sources) == 1:
            fields.update(next(iter(sources.values())).fields)
        elif alias:
            fields[item.alias_or_name] = sources[alias].fields.get(col.name)
            rename[col.name] = item.alias_or_name
        elif item.alias_or_name:
            fields[item.alias_or_name] = None
    keys = []
    group = select.args.get("group")
    if group and group.expressions and all(isinstance(c, exp.Column) for c in group.expressions):
        if all(c.name in rename for c in group.expressions):
            keys.append({rename[c.name] for c in group.expressions})
    elif len(sources) == 1 and not group:
        for key in next(iter(sources.values())).keys:
            if key <= rename.keys():
                keys.append({rename[c] for c in key})
            elif any(isinstance(i, exp.Star) for i in select.expressions):
                keys.append(key)
    if select.args.get("distinct") and len(fields) == len(select.expressions):
        keys.append(set(fields))
    return Source(fields, keys)


def conjuncts(expr):
    if expr is None:
        return
    expr = expr.unnest()
    if isinstance(expr, exp.And):
        yield from conjuncts(expr.left)
        yield from conjuncts(expr.right)
    else:
        yield expr


def relationship(catalog, left, right, pairs):
    origins = {(left.fields.get(a), right.fields.get(b)) for a, b in pairs}
    if any(a is None or b is None for a, b in origins):
        return "unknown"
    partial = False
    for fk in catalog.relationships:
        expected = {((fk.child, a), (fk.parent, b))
                    for a, b in zip(fk.child_columns, fk.parent_columns)}
        for oriented in (origins, {(b, a) for a, b in origins}):
            overlap = expected & oriented
            if expected <= oriented:
                return "matched"
            if overlap:
                if catalog.tables[fk.parent].unique({b[1] for _, b in overlap}):
                    return "unique_subset"
                partial = True
    return "partial" if partial else "unrecognized"


def verify(sql, catalog):
    issues, joins, outputs = [], [], {}

    def flag(code, detail, suggestion):
        finding = dict(code=code, detail=detail, suggestion=suggestion)
        if finding not in issues:
            issues.append(finding)

    for scope in traverse_scope(parse_one(sql, read="postgres")):
        select = scope.expression
        if not isinstance(select, exp.Select):
            outputs[id(scope)] = Source({}, [])
            continue
        sources = {}
        for alias, (_, source) in scope.selected_sources.items():
            sources[alias] = (physical(catalog.tables[source.name], source.name)
                              if isinstance(source, exp.Table) else outputs[id(source)])
        outputs[id(scope)] = projected(select, sources)
        graph = nx.DiGraph()
        graph.add_nodes_from(sources)
        base = select.args.get("from_")
        if not base or base.this.alias_or_name not in sources:
            continue
        first = base.this.alias_or_name
        seen = [first]
        for join in select.args.get("joins", []):
            target = join.this.alias_or_name
            if target not in sources:
                flag("UNRESOLVED_JOIN", "Cannot resolve joined source.", "Use explicit table aliases.")
                continue
            links = {}
            for term in conjuncts(join.args.get("on")):
                if not isinstance(term, exp.EQ):
                    continue
                for a, b in [(term.left, term.right), (term.right, term.left)]:
                    alias = resolve(a, sources)
                    if alias in seen and resolve(b, sources) == target:
                        links.setdefault(alias, set()).add((a.name, b.name))
            for col in join.args.get("using") or []:
                owners = [a for a in seen if col.name in sources[a].fields]
                if len(owners) == 1:
                    links.setdefault(owners[0], set()).add((col.name, col.name))
            if not links:
                flag("MISSING_JOIN_KEY", f"No direct equality connects {target} to earlier tables.",
                     "Join both sides on their declared keys.")
            for left, pairs in links.items():
                a, b = sources[left], sources[target]
                match = relationship(catalog, a, b, pairs)
                left_unique = a.unique({x for x, _ in pairs})
                right_unique = b.unique({y for _, y in pairs})
                joins.append(dict(left=left, right=target, columns=sorted(pairs), match=match,
                                  left_unique=left_unique, right_unique=right_unique))
                if right_unique:
                    graph.add_edge(left, target)
                if left_unique:
                    graph.add_edge(target, left)
                if match != "matched" and match != "unique_subset":
                    code = {"partial": "PARTIAL_KEY", "unknown": "UNRESOLVED_JOIN",
                            "unrecognized": "UNDECLARED_JOIN"}[match]
                    flag(code, f"{left} → {target} uses {sorted(pairs)}.",
                         "Check the complete foreign key or confirm the intended relationship.")
            seen.append(target)

        # A directed edge means one source row can match at most one destination row.
        for agg in select.find_all(exp.Sum, exp.Avg, exp.Count):
            if agg.find_ancestor(exp.Select) is not select:
                continue
            if isinstance(agg.this, exp.Distinct):
                if not isinstance(agg, exp.Count):
                    flag("DISTINCT_VALUE", agg.sql(), "Deduplicate by entity key, not equal amounts.")
                continue
            owners = {resolve(c, sources) for c in agg.find_all(exp.Column)
                      if c.find_ancestor(exp.Select) is select}
            owners.discard(None)
            if not owners and isinstance(agg, exp.Count):
                # HAVING COUNT(*) filters group size, not a projected entity count.
                if agg.find_ancestor(exp.Having):
                    continue
                owners = {first}
            if isinstance(agg.this, exp.Mul):
                # Quantity times a lookup price is a line-level expression.
                owners = {a for a in owners if not any(
                    a in nx.descendants(graph, b) and b not in nx.descendants(graph, a)
                    for b in owners if b != a)}
            for owner in sorted(owners):
                repeated = set(sources) - {owner} - nx.descendants(graph, owner)
                if repeated:
                    flag("FANOUT", f"{agg.sql()} may repeat {owner} rows through {sorted(repeated)}.",
                         "Pre-aggregate each child by its parent key, use EXISTS, or count distinct IDs.")
        if any(isinstance(a, exp.AggFunc) and a.find_ancestor(exp.Select) is select
               for a in select.walk()):
            for a, b in combinations(sources, 2):
                if not nx.has_path(graph, a, b) and not nx.has_path(graph, b, a):
                    if any(nx.has_path(graph, a, p) and nx.has_path(graph, b, p) for p in sources):
                        flag("SIBLING_FANOUT", f"{a} and {b} can multiply each other.",
                             "Summarize each branch independently before joining.")
    return dict(status="review" if issues else "no_issue_detected", findings=issues, joins=joins)


def check_rows(report):
    rows = report["rows"]
    notes = []
    if not rows:
        notes.append("No rows returned. Check filters and inner joins.")
    elif all(value is None for row in rows for value in row):
        notes.append("All returned values are NULL. Check for missing input rows.")
    if report["truncated"]:
        notes.append("Result truncated. Do not compute totals from this preview.")
    return notes
