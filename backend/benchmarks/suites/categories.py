"""Query categories for the robustness suite, assigned by fixed rules from the
question text and its relevance labels only — never from any system's results.
The assignment is written once (categories.json beside the dataset, with the
rules and a hash) before a suite run uses it, and runs refuse an assignment
whose dataset hash no longer matches. A question may be in several categories.

Rules (version CATEGORY_RULES_VERSION):
  keyword_heavy     lexical overlap >  the dataset's median overlap
  paraphrased       lexical overlap <= the dataset's median overlap
                    (overlap = share of the question's content words, i.e.
                    lowercase [a-z0-9]+ tokens of 3+ characters that are not
                    stopwords, which occur in the text of its labelled
                    relevant passages; a median split keeps both groups
                    populated without choosing a threshold after the fact)
  legal_principle   the question asks for a principle, holding, test or
                    interpretation (PRINCIPLE_PATTERN below)
  multi_passage     more than 5 labelled relevant passages (more than a top-5
                    evidence set can hold)
  insufficient_evidence  the separate unsupported-question set: questions
                    whose subject post-dates every judgment in the corpus
"""

import hashlib
import json
import re
import statistics
from datetime import datetime, timezone
from pathlib import Path

CATEGORY_RULES_VERSION = "1"
CATEGORIES = ("keyword_heavy", "paraphrased", "legal_principle", "multi_passage", "insufficient_evidence")
MULTI_PASSAGE_MIN = 6
PRINCIPLE_PATTERN = re.compile(
    r"\b(principle|principles|doctrine|held|hold|holding|ratio|test|tests|interpret\w*|"
    r"constitutional(ly)?|valid(ity)?|law laid down|standard|requirement|requirements)\b",
    re.IGNORECASE,
)
STOPWORDS = frozenset(
    "the and for are was were what which who whom whose why how did does does not that this these those with "
    "from into onto under over about against between their there them they its his her has have had been being "
    "any all each other such than then when where while also only same some most more much many very can could "
    "should would will shall may might must per upon court courts supreme case cases judgment judgments".split()
)


def content_words(text: str) -> set[str]:
    return {t for t in re.findall(r"[a-z0-9]+", text.lower()) if len(t) >= 3 and t not in STOPWORDS}


def lexical_overlap(question: str, passages: list[str]) -> float:
    words = content_words(question)
    if not words:
        return 0.0
    vocab = set()
    for p in passages:
        vocab |= content_words(p)
    return len(words & vocab) / len(words)


def assign(dataset, passage_text: dict[str, str]) -> dict:
    """Categories for every labelled question. `passage_text` maps passage id
    to text (the labelled passages must all be present)."""
    overlaps = {}
    for q in dataset.questions:
        missing = [pid for pid in q.relevant_passage_ids if pid not in passage_text]
        if missing:
            raise ValueError(f"{q.id}: labelled passages not in the corpus: {missing[:3]}")
        overlaps[q.id] = lexical_overlap(q.question, [passage_text[p] for p in q.relevant_passage_ids])
    median = statistics.median(overlaps.values())
    out = {}
    for q in dataset.questions:
        cats = ["keyword_heavy" if overlaps[q.id] > median else "paraphrased"]
        if PRINCIPLE_PATTERN.search(q.question):
            cats.append("legal_principle")
        if len(q.relevant_passage_ids) >= MULTI_PASSAGE_MIN:
            cats.append("multi_passage")
        out[q.id] = {"categories": cats, "lexical_overlap": round(overlaps[q.id], 4),
                     "relevant_passages": len(q.relevant_passage_ids)}
    return {"median_overlap": round(median, 4), "questions": out}


def build_record(dataset, passage_text: dict[str, str], unsupported: list[dict]) -> dict:
    result = assign(dataset, passage_text)
    return {
        "rules_version": CATEGORY_RULES_VERSION,
        "rules": __doc__.split("Rules (version CATEGORY_RULES_VERSION):", 1)[1].strip(),
        "created_at": datetime.now(timezone.utc).isoformat(),
        "dataset": {"name": dataset.name, "version": dataset.version, "sha256": dataset.sha256},
        "median_overlap": result["median_overlap"],
        "questions": result["questions"],
        "insufficient_evidence": [u["id"] for u in unsupported],
        "note": "Assigned by the rules above before any suite run; never edited after seeing results.",
    }


def save_record(path: Path, record: dict) -> str:
    raw = json.dumps(record, indent=1, ensure_ascii=False).encode("utf-8")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(raw)
    return hashlib.sha256(raw).hexdigest()


def load_record(path: Path, dataset) -> tuple[dict, str]:
    raw = path.read_bytes()
    record = json.loads(raw)
    if (record.get("dataset") or {}).get("sha256") != dataset.sha256:
        raise ValueError("categories.json was assigned for a different version of the dataset")
    return record, hashlib.sha256(raw).hexdigest()


# ─── Unsupported questions ───────────────────────────────────────────────────

def load_unsupported(path: Path) -> tuple[list[dict], str | None]:
    """[{id, question, reason, absent_terms}] and the file's sha256, or ([], None)."""
    if not path.is_file():
        return [], None
    raw = path.read_bytes()
    data = json.loads(raw)
    items = data.get("questions") if isinstance(data, dict) else None
    if not isinstance(items, list):
        raise ValueError("unsupported_questions.json needs a 'questions' list")
    for u in items:
        if not u.get("id") or not u.get("question") or not isinstance(u.get("absent_terms"), list):
            raise ValueError(f"unsupported question needs id, question and absent_terms: {u}")
    return items, hashlib.sha256(raw).hexdigest()


def check_absent(unsupported: list[dict], corpus_documents: list[str]) -> dict[str, list[str]]:
    """For each unsupported question, the absent_terms that DO occur in the
    corpus (case-insensitive). A question with any hit is not used: the corpus
    might support it after all."""
    text = "\n".join(corpus_documents).lower()
    return {u["id"]: [t for t in u["absent_terms"] if t.lower() in text] for u in unsupported}
