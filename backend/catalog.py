"""Metadata only. Never inspect row values or infer joins from column names."""
from itertools import islice, product

import networkx as nx
from pydantic import BaseModel
from sqlalchemy import inspect, text
from sqlalchemy.engine import Engine

SCHEMA = "analytics"


class Column(BaseModel):
    name: str
    type: str
    nullable: bool
    comment: str | None = None


class Index(BaseModel):
    name: str
    columns: list[str | None]
    unique: bool
    partial: bool


class Table(BaseModel):
    columns: list[Column]
    primary_key: list[str]
    indexes: list[Index]
    comment: str | None = None

    def unique(self, columns):
        keys = [self.primary_key] + [
            i.columns for i in self.indexes if i.unique and not i.partial
        ]
        return any(key and set(key).issubset(columns) for key in keys)


class Relationship(BaseModel):
    constraint: str
    child: str
    parent: str
    child_columns: list[str]
    parent_columns: list[str]
    one_to_one: bool
    nullable: bool


class Catalog(BaseModel):
    schema_name: str = SCHEMA
    tables: dict[str, Table]
    relationships: list[Relationship]


def discover(engine: Engine) -> Catalog:
    with engine.connect().execution_options(isolation_level="REPEATABLE READ") as db:
        db.execute(text("SET TRANSACTION READ ONLY"))
        names = db.scalars(text("""
            SELECT c.relname FROM pg_catalog.pg_class c
            JOIN pg_catalog.pg_namespace n ON n.oid=c.relnamespace
            WHERE n.nspname=:schema AND c.relkind IN ('r','p')
              AND NOT c.relispartition
              AND has_schema_privilege(n.oid,'USAGE')
              AND has_table_privilege(c.oid,'SELECT')
            ORDER BY c.relname
        """), {"schema": SCHEMA}).all()
        catalog = Catalog(tables={}, relationships=[])
        if not names:
            return catalog
        inspector = inspect(db)
        options = dict(schema=SCHEMA, filter_names=names)
        columns = inspector.get_multi_columns(**options)
        comments = inspector.get_multi_table_comment(**options)
        pks = inspector.get_multi_pk_constraint(**options)
        indexes = inspector.get_multi_indexes(**options)
        foreign = inspector.get_multi_foreign_keys(**options, postgresql_ignore_search_path=True)
        for name in names:
            key = SCHEMA, name
            catalog.tables[name] = Table(
                columns=[Column(name=c["name"], type=str(c["type"]), nullable=c["nullable"],
                                comment=c.get("comment")) for c in columns[key]],
                primary_key=pks[key]["constrained_columns"],
                comment=comments[key]["text"],
                indexes=[Index(name=i["name"], columns=i["column_names"], unique=i["unique"],
                               partial="postgresql_where" in i.get("dialect_options", {}))
                         for i in indexes[key]],
            )
        for name, table in catalog.tables.items():
            nullable = {c.name for c in table.columns if c.nullable}
            for fk in sorted(foreign[SCHEMA, name], key=lambda item: item["name"]):
                parent = fk["referred_table"]
                if fk["referred_schema"] != SCHEMA or parent not in catalog.tables:
                    continue
                child_cols = fk["constrained_columns"]
                catalog.relationships.append(Relationship(
                    constraint=fk["name"], child=name, parent=parent,
                    child_columns=child_cols, parent_columns=fk["referred_columns"],
                    one_to_one=table.unique(child_cols), nullable=bool(nullable.intersection(child_cols)),
                ))
        return catalog


def routes(catalog: Catalog, source: str, target: str, limit: int = 5):
    # Enumerate shortest simple table paths, preserving parallel constraints per hop.
    graph = nx.MultiGraph()
    graph.add_nodes_from(catalog.tables)
    for fk in catalog.relationships:
        graph.add_edge(fk.child, fk.parent, fk=fk)

    def candidates():
        try:
            for nodes in nx.shortest_simple_paths(nx.Graph(graph), source, target):
                hops = list(nx.utils.pairwise(nodes))
                choices = [[edge["fk"] for edge in graph[a][b].values()] for a, b in hops]
                for path in product(*choices):
                    steps = []
                    for (a, b), fk in zip(hops, path):
                        reverse = a == fk.parent
                        left, right = fk.child_columns, fk.parent_columns
                        steps.append(dict(
                            source=a, target=b, constraint=fk.constraint,
                            columns=list(zip(right, left) if reverse else zip(left, right)),
                            may_multiply_rows=reverse and not fk.one_to_one,
                            nullable_fk=fk.nullable,
                        ))
                    yield steps
        except nx.NetworkXNoPath:
            return

    paths = list(islice(candidates(), limit + 1))
    return {"paths": paths[:limit], "multiple_routes": len(paths) > 1, "truncated": len(paths) > limit}
