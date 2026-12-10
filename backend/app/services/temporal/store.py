"""Persistence of per-judgment temporal graphs.

Graphs are derived data — rebuildable at any time from the indexed
passages — so they are stored as JSON files under TEMPORAL_DATA_DIR
(one file per case id) rather than in PostgreSQL: no schema migration,
nothing written to the shared database. A stored graph built by an older
extractor version is rebuilt automatically.
"""

from __future__ import annotations

import asyncio
import json
import re
from pathlib import Path
from typing import Any

from loguru import logger

from app.core.config import settings
from app.services.temporal.case_graph import CASE_GRAPH_VERSION
from app.services.temporal.event_extractor import EXTRACTOR_VERSION, extract_events
from app.services.temporal.knowledge_graph import GRAPH_SCHEMA_VERSION, build_graph_document

_locks: dict[str, asyncio.Lock] = {}
_SAFE_ID = re.compile(r"^[A-Za-z0-9_.\-]{1,200}$")


def _dir() -> Path:
    path = Path(settings.TEMPORAL_DATA_DIR)
    path.mkdir(parents=True, exist_ok=True)
    return path


def graph_path(case_id: str) -> Path:
    if not _SAFE_ID.match(case_id or "") or ".." in case_id:
        raise ValueError("invalid case id")
    return _dir() / f"{case_id}.json"


def load(case_id: str) -> dict[str, Any] | None:
    try:
        path = graph_path(case_id)
    except ValueError:
        return None
    if not path.exists():
        return None
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        logger.warning(f"Unreadable temporal graph for {case_id}: {exc}")
        return None
    if doc.get("schema_version") != GRAPH_SCHEMA_VERSION or doc.get("extractor_version") != EXTRACTOR_VERSION:
        return None
    cg = doc.get("case_graph")
    if cg is not None and cg.get("version") != CASE_GRAPH_VERSION:
        return None  # case-graph rules changed since this graph was saved: rebuild it
    return doc


def save(doc: dict[str, Any]) -> None:
    path = graph_path(doc["case_id"])
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")
    tmp.replace(path)


def delete(case_id: str) -> None:
    try:
        graph_path(case_id).unlink(missing_ok=True)
    except (ValueError, OSError) as exc:
        logger.warning(f"Could not delete temporal graph for {case_id}: {exc}")


def build_from_chunks(case_id: str, chunks: list[tuple[str, dict]]) -> dict[str, Any]:
    """Extract events and build the graph document (CPU only, no I/O)."""
    events = extract_events(case_id, chunks)
    case_name = next((m.get("case_name") for _, m in chunks if m and m.get("case_name")), case_id)
    return build_graph_document(case_id, case_name, events, chunks=chunks)


async def get_or_build(
    case_id: str,
    collection: Any = None,
    chunks: list[tuple[str, dict]] | None = None,
    force: bool = False,
) -> dict[str, Any] | None:
    """The stored graph, or a freshly built (and stored) one. None if the
    judgment has no indexed passages."""
    if not force:
        cached = load(case_id)
        if cached is not None:
            return cached
    lock = _locks.setdefault(case_id, asyncio.Lock())
    async with lock:
        if not force:
            cached = load(case_id)
            if cached is not None:
                return cached
        if chunks is None:
            if collection is None:
                return None
            from app.services.ai.compare_evidence import load_chunks

            chunks = await load_chunks(collection, case_id)
        if not chunks:
            return None
        doc = await asyncio.get_running_loop().run_in_executor(None, build_from_chunks, case_id, chunks)
        try:
            save(doc)
        except (OSError, ValueError) as exc:
            logger.warning(f"Could not store temporal graph for {case_id}: {exc}")
        return doc
