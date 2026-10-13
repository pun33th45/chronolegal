"""The labelled question set.

Format (see dataset.example.json):

{
  "name": "chronolegal-retrieval-v1",
  "version": "1",
  "description": "optional",
  "questions": [
    {
      "id": "q01",
      "question": "What safeguards must police follow when arresting a person?",
      "relevant_passage_ids": ["<case_id>__chunk_115", "<case_id>__chunk_116"],
      "case_id": null,          // optional: limit both systems to one judgment
      "notes": "optional, e.g. who verified the labels"
    }
  ]
}

Relevant passage IDs are the Chroma IDs "<case_id>__chunk_<n>" (list them with
`run_retrieval_benchmark.py --list-passages`). Labels must be verified by a
person; this module only checks that they are well-formed and exist.
"""

import hashlib
import json
import re
from dataclasses import dataclass, field
from pathlib import Path

PASSAGE_ID = re.compile(r"^.+__chunk_\d+$")


class DatasetError(ValueError):
    pass


@dataclass(frozen=True)
class Question:
    id: str
    question: str
    relevant_passage_ids: tuple[str, ...]
    case_id: str | None = None
    notes: str | None = None


@dataclass(frozen=True)
class Dataset:
    name: str
    version: str
    questions: tuple[Question, ...]
    sha256: str
    description: str | None = None
    path: str | None = field(default=None, compare=False)


def parse_dataset(raw: bytes, path: str | None = None) -> Dataset:
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as e:
        raise DatasetError(f"not valid JSON: {e}") from e
    if not isinstance(data, dict) or not isinstance(data.get("questions"), list):
        raise DatasetError('expected an object with a "questions" list')

    problems: list[str] = []
    questions: list[Question] = []
    seen: set[str] = set()
    for i, q in enumerate(data["questions"]):
        where = f"questions[{i}]"
        if not isinstance(q, dict):
            problems.append(f"{where}: not an object"); continue
        qid = str(q.get("id") or "").strip()
        text = str(q.get("question") or "").strip()
        rel = q.get("relevant_passage_ids")
        if not qid:
            problems.append(f"{where}: missing id")
        elif qid in seen:
            problems.append(f"{where}: duplicate id {qid!r}")
        seen.add(qid)
        if not text:
            problems.append(f"{where} ({qid}): missing question text")
        if not isinstance(rel, list) or not rel:
            problems.append(f"{where} ({qid}): relevant_passage_ids must be a non-empty list")
            rel = []
        bad = [r for r in rel if not isinstance(r, str) or not PASSAGE_ID.match(r)]
        if bad:
            problems.append(f"{where} ({qid}): not passage IDs of the form <case_id>__chunk_<n>: {bad[:3]}")
        if len(set(rel)) != len(rel):
            problems.append(f"{where} ({qid}): duplicate relevant_passage_ids")
        case_id = q.get("case_id") or None
        if case_id and any(isinstance(r, str) and not r.startswith(f"{case_id}__chunk_") for r in rel):
            problems.append(f"{where} ({qid}): relevant passages outside its case_id {case_id!r}")
        questions.append(Question(qid, text, tuple(r for r in rel if isinstance(r, str)), case_id, q.get("notes")))

    if not questions:
        problems.append("no questions")
    if problems:
        raise DatasetError("invalid dataset:\n  " + "\n  ".join(problems))
    return Dataset(
        name=str(data.get("name") or "unnamed"),
        version=str(data.get("version") or ""),
        description=data.get("description"),
        questions=tuple(questions),
        sha256=hashlib.sha256(raw).hexdigest(),
        path=path,
    )


def load_dataset(path: str | Path) -> Dataset:
    p = Path(path)
    return parse_dataset(p.read_bytes(), str(p))


def check_against_corpus(dataset: Dataset, passage_ids: set[str]) -> None:
    """Every labelled passage (and case_id) must exist in the corpus being
    evaluated — otherwise recall could never reach 1 and results mislead."""
    missing = sorted({pid for q in dataset.questions for pid in q.relevant_passage_ids} - passage_ids)
    cases = {pid.rsplit("__chunk_", 1)[0] for pid in passage_ids}
    unknown_cases = sorted({q.case_id for q in dataset.questions if q.case_id and q.case_id not in cases})
    problems = []
    if missing:
        problems.append(f"{len(missing)} labelled passage ID(s) not in the corpus, e.g. {missing[:5]}")
    if unknown_cases:
        problems.append(f"case_id(s) not in the corpus: {unknown_cases}")
    if problems:
        raise DatasetError("dataset does not match the corpus:\n  " + "\n  ".join(problems))
