"""Question-only retrieval over permitted schema metadata."""
from collections import Counter
from functools import lru_cache
import math
import re

import networkx as nx
import numpy as np
from model2vec import StaticModel

from catalog import Catalog
from guard import PROJECTIONS
from setup_retrieval import MODEL

# Curated store vocabulary. Never embed rows, comments or evaluation answers.
GLOSSARY = {
    "orders": "purchase sales completed cancelled pending revenue value placed discount coupon spending",
    "order_items": "basket line merchandise units sold quantity subtotal historical discount",
    "addresses": "shipping delivery destination shipped sent location",
    "regions": "city state region Chennai Bengaluru Mumbai Pune Delhi Hyderabad Mysuru Coimbatore",
    "customers": "buyer shopper registered signup",
    "products": "product catalog merchandise item price",
    "categories": "category Books Audio Kitchen Fitness Office Garden",
    "inventory": "available availability stock warehouse",
    "suppliers": "supplier vendor manufacturer",
    "employees": "staff salesperson agent handled",
    "payments": "paid captured failed split transaction card attempt",
    "refunds": "refunded return partial reimbursement net revenue",
    "shipments": "carrier package parcel dispatch shipment delivery",
    "reviews": "rated ratings stars feedback",
    "coupons": "promotion promo voucher discount save",
}
STOP = set("the a an of in by to is and for how what who which were was many on from at with give show list top id".split())
# Item facts inherit date and transaction status from the order header.
HEADERS = {("order_items", "orders")}


def terms(text):
    words = re.findall(r"[a-z]+", text.lower())
    return {w.removesuffix("s") if not w.endswith("ss") else w for w in
            (w[:-3] + "y" if w.endswith("ies") else w for w in words if w not in STOP)}


@lru_cache(maxsize=1)
def model():
    return StaticModel.from_pretrained(str(MODEL))


def encode(texts):
    vectors = model().encode(list(texts))
    return vectors / np.maximum(np.linalg.norm(vectors, axis=1, keepdims=True), 1e-9)


@lru_cache(maxsize=8)
def index(documents):
    tokens = [terms(d) for d in documents]
    frequency = Counter(w for doc in tokens for w in doc)
    return tokens, frequency, encode(documents)


def visible(catalog):
    tables = {}
    for name, table in catalog.tables.items():
        columns = [c for c in table.columns if name not in PROJECTIONS or c.name in PROJECTIONS[name]]
        tables[name] = table.model_copy(update={"columns": columns})
    links = [fk for fk in catalog.relationships if all(
        set(keys) <= {c.name for c in tables[t].columns}
        for t, keys in [(fk.child, fk.child_columns), (fk.parent, fk.parent_columns)])]
    return Catalog(tables=tables, relationships=links)


def connect(catalog, seeds):
    graph = nx.Graph()
    graph.add_nodes_from(catalog.tables)
    graph.add_edges_from((fk.child, fk.parent) for fk in catalog.relationships)
    chosen = {seeds[0]}
    for target in seeds[1:]:
        if target in chosen:
            continue
        distances = nx.single_source_shortest_path_length(graph, target)
        candidates = chosen.intersection(distances)
        if not candidates:
            chosen.add(target)
            continue
        # Include all equally short alternatives without enumerating all paths.
        shortest = min(distances[n] for n in candidates)
        frontier = {n for n in candidates if distances[n] == shortest}
        while frontier:
            chosen.update(frontier)
            frontier = {v for u in frontier for v in graph[u] if distances[v] < distances[u]}
    return chosen


def retrieve(question: str, catalog: Catalog, mode="hybrid", k=5):
    catalog = visible(catalog)
    def full(reason):
        return catalog, {"mode": "full", "reason": reason, "seeds": [], "bridges": []}

    if mode == "full" or len(catalog.tables) <= k:
        return full("requested" if mode == "full" else "small_catalog")
    query = terms(question)
    if not query:
        return full("no_terms")
    names = sorted(catalog.tables)
    docs = tuple(" ".join([name, GLOSSARY.get(name, ""), *(c.name for c in catalog.tables[name].columns)])
                 .replace("_", " ") for name in names)
    if mode == "lexical":
        tokens = [terms(d) for d in docs]
        frequency = Counter(w for doc in tokens for w in doc)
        similarities = np.zeros(len(names))
    else:
        if not (MODEL / "model.safetensors").exists():
            return full("missing_model")
        tokens, frequency, vectors = index(docs)
        similarities = vectors @ encode([question])[0]
    scores = []
    for name, words, similarity in zip(names, tokens, similarities):
        hits = query & words
        lexical = sum(math.log((len(names)+1)/frequency[w]) for w in hits)
        if hits & terms(name):
            lexical += 1
        semantic = float(similarity)
        # Preserve rare entity matches even if the dense score favors a common noun.
        score = lexical / (lexical + 2) + 0.35 * semantic + 0.5 * any(
            frequency[w] == 1 for w in hits)
        scores.append(dict(table=name, score=round(score, 4), semantic=round(semantic, 4),
                           matches=sorted(hits)))
    scores.sort(key=lambda s: (-s["score"], s["table"]))
    if not any(s["matches"] for s in scores) and scores[0]["semantic"] < 0.4:
        return full("weak_match")
    seeds = [s["table"] for s in scores[:k]]
    selected = connect(catalog, seeds) if mode == "hybrid" else set(seeds)
    bridges = selected.difference(seeds)
    if mode == "hybrid":
        selected |= {fk.child for fk in catalog.relationships if fk.one_to_one and fk.parent in selected}
        selected |= {fk.parent for fk in catalog.relationships
                     if fk.child in selected and (fk.child, fk.parent) in HEADERS}
    links = [fk for fk in catalog.relationships if {fk.child, fk.parent} <= selected]
    tables = {}
    for name in sorted(selected):
        table = catalog.tables[name]
        keys = set(table.primary_key)
        for fk in links:
            if fk.child == name:
                keys.update(fk.child_columns)
            if fk.parent == name:
                keys.update(fk.parent_columns)
        # Keep narrow tables intact. For wide tables retain keys and matching fields.
        if len(table.columns) > 16:
            columns = [c for c in table.columns if c.name in keys or terms(c.name) & query]
            if any(c.name not in keys for c in columns):
                table = table.model_copy(update={"columns": columns})
        tables[name] = table
    return Catalog(tables=tables, relationships=links), {
        "mode": mode, "seeds": scores[:k], "bridges": sorted(bridges),
        "neighbors": sorted(selected.difference(seeds, bridges)),
    }
