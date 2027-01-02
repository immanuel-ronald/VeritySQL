"""Restrict proposals to a small PostgreSQL reporting dialect."""
from pglast.enums import A_Expr_Kind
from pglast import ast, parse_sql, Error
from pglast.stream import RawStream
from pglast.visitors import Visitor
from sqlglot import parse_one, exp
from sqlglot.errors import SqlglotError
from sqlglot.optimizer.scope import traverse_scope

from catalog import Catalog, SCHEMA

MAX_SQL = 12000
NODES = frozenset("""
RawStmt SelectStmt ResTarget ColumnRef String Integer Float Boolean A_Const A_Expr
A_Star Alias BoolExpr BooleanTest CaseExpr CaseWhen CoalesceExpr CommonTableExpr
FuncCall JoinExpr NullTest RangeSubselect RangeVar SortBy SubLink TypeCast TypeName
WindowDef WithClause MinMaxExpr
""".split())
FUNCTIONS = frozenset("""
count sum avg min max round abs ceil floor lower upper length date_trunc date_part
extract row_number rank dense_rank lag lead first_value last_value bool_and bool_or
""".split())
TYPES = frozenset("int2 int4 int8 numeric float4 float8 date timestamp timestamptz text bool interval".split())
OPERATORS = frozenset("= <> < > <= >= + - * / % ~~ !~~ ~~* !~~*".split())
# Explicit projections for the synthetic store. Only expose reporting columns,
# even for whole-row references, aliases and wildcard projections.
PROJECTIONS = {
    "customers": ("id", "joined"),
    "reviews": ("id", "item_id", "rating"),
}


class Rejected(ValueError):
    pass


def require(ok, reason="Unsupported SQL construct"):
    if not ok:
        raise Rejected(reason)


def check_name(parts, allowed):
    names = tuple(p.sval for p in parts)
    require(names[:-1] in ((), ("pg_catalog",)) and names[-1] in allowed,
            "Function or type outside reporting policy")


class CteNames(Visitor):
    def __init__(self):
        self.names = set()

    def visit_CommonTableExpr(self, ancestors, node):
        self.names.add(node.ctename)


class Project(Visitor):
    def visit_RangeVar(self, ancestors, node):
        if node.schemaname == SCHEMA and node.relname in PROJECTIONS:
            columns = ", ".join(PROJECTIONS[node.relname])
            return ast.RangeSubselect(
                subquery=parse_sql(f"SELECT {columns} FROM analytics.{node.relname}")[0].stmt,
                alias=node.alias or ast.Alias(aliasname=node.relname),
            )


class Policy(Visitor):
    def __init__(self, catalog):
        self.catalog = catalog
        self.ctes = set()
        self.tables = set()
        self.count = 0
        self.relations = 0

    def visit(self, ancestors, node):
        self.count += 1
        require(self.count <= 1500, "Query too complex")
        require(type(node).__name__ in NODES)
        if isinstance(node, ast.SelectStmt):
            require(not node.intoClause and not node.lockingClause and not node.valuesLists)
            require(len(node.fromClause or ()) <= 1, "Use explicit joins")
        elif isinstance(node, ast.JoinExpr):
            require(node.quals is not None or node.usingClause, "Join condition required")
        elif isinstance(node, ast.WithClause):
            require(not node.recursive)
        elif isinstance(node, ast.FuncCall):
            check_name(node.funcname, FUNCTIONS)
        elif isinstance(node, ast.TypeName):
            check_name(node.names, TYPES)
            require(not node.arrayBounds and not node.setof and not node.typmods)
        elif isinstance(node, ast.A_Expr):
            if node.kind in (A_Expr_Kind.AEXPR_BETWEEN, A_Expr_Kind.AEXPR_NOT_BETWEEN):
                require(len(node.rexpr) == 2)
            else:
                require(not node.name or (len(node.name) == 1 and node.name[0].sval in OPERATORS))
        elif isinstance(node, ast.SortBy):
            require(not node.useOp)
        elif isinstance(node, ast.SubLink):
            require(not node.operName or (len(node.operName) == 1 and node.operName[0].sval in OPERATORS))
        elif isinstance(node, ast.RangeVar):
            self.relations += 1
            require(self.relations <= 20, "Too many relations")
            require(node.catalogname is None and node.schemaname in (None, SCHEMA),
                    "Only analytics tables are permitted")
            if node.schemaname is None and node.relname in self.ctes:
                return
            require(node.relname in self.catalog.tables, "Table unavailable")
            self.tables.add(node.relname)
            node.schemaname = SCHEMA


def validate(sql: str, catalog: Catalog) -> tuple[str, list[str]]:
    require(0 < len(sql) <= MAX_SQL and "\x00" not in sql, "Invalid SQL length or encoding")
    try:
        statements = parse_sql(sql)
        require(len(statements) == 1 and isinstance(statements[0].stmt, ast.SelectStmt),
                "Provide one SELECT statement")
        policy = Policy(catalog)
        names = CteNames()
        names(statements)
        policy.ctes = names.names
        policy(statements)
        require(policy.tables, "At least one readable table is required")
        # Render the checked tree, discarding comments and statement delimiters.
        # Do this once, after validating user nodes. The replacement SQL is constant.
        Project()(statements)
        canonical = RawStream()(statements)
        tree = parse_one(canonical, read="postgres")
        physical = set()
        for scope in traverse_scope(tree):
            for _, source in scope.selected_sources.values():
                if isinstance(source, exp.Table):
                    require(source.db == SCHEMA and not source.catalog, "Unresolved table or CTE")
                    physical.add(source.name)
        require(physical == policy.tables, "Unresolved table or CTE")
        return canonical, sorted(physical)
    except Rejected:
        raise
    except (Error, SqlglotError, ValueError, TypeError, IndexError, KeyError, AttributeError,
            RecursionError, NotImplementedError):
        raise Rejected("Invalid or unsupported PostgreSQL query") from None
