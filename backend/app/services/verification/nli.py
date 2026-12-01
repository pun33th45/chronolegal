"""NLI scorer: P(entailment), P(contradiction), P(neutral) for
(premise = passage window, hypothesis = claim) pairs.

A cross-encoder trained on SNLI/MultiNLI (default
cross-encoder/nli-deberta-v3-small) is loaded once, lazily. If it cannot
be loaded (offline, disabled), ``get_nli()`` returns None and the verifier
falls back to its lexical / key-fact method — and says so in its output.
"""

from __future__ import annotations

import threading
from typing import Protocol

from loguru import logger

from app.core.config import settings


class NLIScorer(Protocol):
    name: str

    def score(self, pairs: list[tuple[str, str]]) -> list[dict[str, float]]: ...


class CrossEncoderNLI:
    def __init__(self, model_name: str) -> None:
        from sentence_transformers import CrossEncoder

        self.name = model_name
        self.model = CrossEncoder(model_name, max_length=512)
        id2label = getattr(self.model.model.config, "id2label", None) or {}
        self.labels = [str(id2label.get(i, "")).lower() for i in range(len(id2label))] or [
            "contradiction", "entailment", "neutral"
        ]

    def score(self, pairs: list[tuple[str, str]]) -> list[dict[str, float]]:
        if not pairs:
            return []
        probs = self.model.predict(pairs, apply_softmax=True, batch_size=16, show_progress_bar=False)
        out = []
        for row in probs:
            d = {label: float(p) for label, p in zip(self.labels, row)}
            out.append({
                "entailment": d.get("entailment", 0.0),
                "contradiction": d.get("contradiction", 0.0),
                "neutral": d.get("neutral", 0.0),
            })
        return out


_lock = threading.Lock()
_instance: CrossEncoderNLI | None = None
_failed = False


def get_nli() -> NLIScorer | None:
    global _instance, _failed
    if not settings.VERIFIER_USE_NLI or _failed:
        return None
    if _instance is not None:
        return _instance
    with _lock:
        if _instance is None and not _failed:
            try:
                _instance = CrossEncoderNLI(settings.VERIFIER_NLI_MODEL)
                logger.info(f"NLI verifier loaded: {settings.VERIFIER_NLI_MODEL}")
            except Exception as exc:  # offline / missing model: lexical fallback
                _failed = True
                logger.warning(f"NLI model unavailable ({exc}); claim verification uses the lexical method")
    return _instance
