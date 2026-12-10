"""Temporal knowledge graph (NetworkX) for one judgment.

Nodes
  * event   — every extracted event (all fields, incl. source passage)
  * entity  — persons, courts, organisations named in at least one event

Edges
  * temporal relations between events (relations.build_relations), each
    with its basis (date_comparison / textual_cue) and evidence
  * INVOLVES — event -> entity

The serialisable document (``build_graph_document``) carries the events,
relations, contradictions, and a node-link form of the graph for the UI;
``to_networkx`` rebuilds the MultiDiGraph from that document.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

import networkx as nx

from app.services.temporal.event_extractor import EXTRACTOR_VERSION
from app.services.temporal.relations import (
    build_relations,
    detect_contradictions,
    relation_summary,
    same_act_conflicts,
)

GRAPH_SCHEMA_VERSION = 2  # 2: adds the typed case graph (case_graph.py)
_ENTITY_KINDS = ("persons", "courts", "organizations")


def _entity_id(kind: str, name: str) -> str:
    return f"ENT:{kind}:{name.lower()}"


def build_networkx(events: list[dict], relations: list[dict]) -> nx.MultiDiGraph:
    g = nx.MultiDiGraph()
    for e in events:
        g.add_node(
            e["event_id"], kind="event", label=e["event_label"], event_type=e["event_type"],
            date=e["event_date"], date_precision=e["date_precision"], scope=e["narrative_scope"],
            chunk_id=e["source_passage"].get("chunk_id"), confidence=e["confidence"],
        )
        for kind in _ENTITY_KINDS:
            for name in (e.get("entities") or {}).get(kind, []):
                node = _entity_id(kind, name)
                if node not in g:
                    g.add_node(node, kind="entity", entity_type=kind, label=name)
                g.add_edge(e["event_id"], node, relation="INVOLVES", basis="mention")
    for r in relations:
        g.add_edge(r["source"], r["target"], relation=r["relation"], basis=r["basis"],
                   confidence=r["confidence"], cue=r.get("cue"))
    return g


def build_graph_document(
    case_id: str, case_name: str, events: list[dict], method: str = "rule",
    chunks: list[tuple[str, dict]] | None = None,
) -> dict[str, Any]:
    # Mark acts possibly stated with two dates first, so no date order is asserted between them.
    same_act_conflicts(events)
    relations = build_relations(events)
    contradictions = detect_contradictions(events, relations)
    g = build_networkx(events, relations)
    link = nx.node_link_data(g, edges="edges")
    dated = [e for e in events if e["event_date"]]
    return {
        "schema_version": GRAPH_SCHEMA_VERSION,
        "extractor_version": EXTRACTOR_VERSION,
        "extraction_method": method,
        "case_id": case_id,
        "case_name": case_name,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "events": events,
        "relations": relations,
        "contradictions": contradictions,
        "graph": {"nodes": link["nodes"], "edges": link["edges"]},
        # Typed case graph (courts, judges, parties, orders, statutes, cited cases) — needs the passages.
        "case_graph": _case_graph(case_id, case_name, chunks, events, relations),
        "stats": {
            "events": len(events),
            "dated_events": len(dated),
            "day_precision_events": sum(1 for e in events if e["date_precision"] == "day"),
            "cited_case_events": sum(1 for e in events if e["narrative_scope"] == "cited_case"),
            "relations": relation_summary(relations),
            "entities": sum(1 for _, d in g.nodes(data=True) if d.get("kind") == "entity"),
            "contradictions": len(contradictions),
        },
    }


def _case_graph(case_id, case_name, chunks, events, relations):
    if not chunks:
        return None
    from app.services.temporal.case_graph import build_case_graph

    return build_case_graph(case_id, case_name, chunks, events, relations)


def to_networkx(document: dict[str, Any]) -> nx.MultiDiGraph:
    return nx.node_link_graph(
        {"directed": True, "multigraph": True, "graph": {}, "nodes": document["graph"]["nodes"],
         "edges": document["graph"]["edges"]},
        edges="edges",
    )
