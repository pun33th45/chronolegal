"""Efficiency and robustness: retrieval quality and latency by query
category, at the corpus sizes the production pipeline actually supports, with
errors and timeouts counted instead of dropped.

Corpus sizes. Production retrieval has two scopes, and both are measured with
the production code path:
  * judgment — the question's own judgment only (the case_id filter that
    case-scoped chat uses), for questions whose labels all come from one
    judgment;
  * full     — every passage in the collection.
No intermediate sizes are built: restricting dense retrieval to an arbitrary
passage subset would need a vector-store filter production never uses, so it
would not measure production behaviour. With five judgments this is too
small a range for scaling conclusions, and the report says so.

Errors. Every retrieval runs under a timeout; a failure or timeout returns an
empty ranking (scored 0, never excluded) and is counted per system.
"""

import asyncio
import time
from dataclasses import replace

from benchmarks.retrieval.systems import Retrieval

DEFAULT_TIMEOUT_S = 60.0
LEVELS = ("judgment", "full")


class GuardedSystem:
    """Wraps a system: timeouts and exceptions become an empty ranking with
    details["error"], so they are scored (as misses) and counted."""

    def __init__(self, inner, timeout_s: float = DEFAULT_TIMEOUT_S) -> None:
        self.inner, self.timeout_s = inner, timeout_s
        self.name = inner.name
        self.errors: list[dict] = []

    async def retrieve(self, question, depth: int) -> Retrieval:
        t0 = time.perf_counter()
        try:
            return await asyncio.wait_for(self.inner.retrieve(question, depth), self.timeout_s)
        except asyncio.TimeoutError:
            kind, message = "timeout", f"no result within {self.timeout_s:.0f} s"
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # recorded and scored, never hidden
            kind, message = "error", f"{type(exc).__name__}: {exc}"[:300]
        ms = (time.perf_counter() - t0) * 1000
        self.errors.append({"question_id": getattr(question, "id", None), "kind": kind, "message": message})
        return Retrieval([], ms, {"error": kind, "error_message": message, "candidates": 0, "candidate_ids": []})


def judgment_of(question) -> str | None:
    """The single judgment a question's labels come from, or None when its
    labels span several judgments."""
    cases = {pid.rsplit("__chunk_", 1)[0] for pid in question.relevant_passage_ids}
    return next(iter(cases)) if len(cases) == 1 else None


def scoped_dataset(dataset):
    """The dataset at the 'judgment' level: each single-judgment question with
    case_id set to its judgment; questions spanning several are left out (and
    listed by the caller)."""
    kept = tuple(replace(q, case_id=judgment_of(q)) for q in dataset.questions if judgment_of(q))
    return replace(dataset, questions=kept)


async def timed_first_query(system, question, depth: int = 10) -> float:
    """Latency of one retrieval (used before warm-up to record cold start)."""
    t0 = time.perf_counter()
    await system.retrieve(question, depth)
    return round((time.perf_counter() - t0) * 1000, 1)
