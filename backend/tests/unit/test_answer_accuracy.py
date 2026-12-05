"""Phase 2 regression tests: judgment attribution, compensation questions and
claim verification (docs/research/PHASE_2_ACCURACY.md).

Each test names the observed failure it guards against. The entailment model
and the reranker are scripted fakes, so these tests check the decision logic,
not model quality; the model-level results are in the report. Fakes only: no
models, vector store, database or LLM.
"""

import pytest

from app.core.config import settings
from app.services.ai import monetary, prompt_templates
from app.services.ai.question_frames import attribution_topic
from app.services.verification.attribution import names_case, short_name
from app.services.verification.claims import extract_claims
from app.services.verification.verifier import (
    PARTIAL,
    SUPPORTED,
    UNSUPPORTED,
    EvidencePassage,
    _NEGATIVE,
    _status,
    summarise,
    verify_claims,
)
from tests.unit.test_retrieval_latency import Store, _pipeline

DKB, DKB_DATE = "D.K. Basu v. State of West Bengal", "1996-12-18"
RUDUL, RUDUL_DATE = "Rudul Sah v. State of Bihar and Another", "1983-08-01"
ARNESH, ARNESH_DATE = "Arnesh Kumar v. State of Bihar", "2014-07-02"
SAFEGUARDS = (
    "The police personnel carrying out the arrest shall prepare a memo of arrest at the time of "
    "arrest, attested by at least one witness, and the arrestee shall be told of his right to have "
    "someone informed of his arrest."
)
ORDER = (
    "As an interim measure, the State must pay to the petitioner a further sum of Rs. 30,000 "
    "(Rupees thirty-thousand) in addition to the sum of Rs. 5,000 already paid by it."
)
DETENTION = (
    "The petitioner was detained in prison for over fourteen years after his acquittal, the State "
    "offered no justification for the detention, and compensation for the detention was claimed."
)


def passage(n, text, case_name="", judgment_date=""):
    return EvidencePassage(n, text, f"case-{n}", case_name, f"case-{n}__chunk_0", judgment_date)


class RuleNLI:
    """Scripted entailment model: the first rule whose premise and hypothesis
    substrings both match gives (entailment, contradiction); else (0.01, 0.01).
    Records every premise it is shown."""

    name = "rule-nli"

    def __init__(self, *rules):
        self.rules, self.premises = rules, []

    def score(self, pairs):
        out = []
        for premise, hyp in pairs:
            self.premises.append(premise)
            ent, con = next(((e, c) for p, h, (e, c) in self.rules if p in premise and h in hyp), (0.01, 0.01))
            out.append({"entailment": ent, "contradiction": con, "neutral": max(0.0, 1 - ent - con)})
        return out


def verify(text, passages, nli):
    claims = [c for c in extract_claims(text) if c.kind == "factual"]
    return verify_claims(claims, passages, nli=nli)


# ─── Judgment attribution ────────────────────────────────────────────────────

ATTRIBUTION = (
    "The safeguards for arrest were laid down in the Supreme Court judgment D.K. Basu v. State of "
    "West Bengal, delivered on 18 December 1996 [1]."
)


def test_observed_attribution_with_name_and_date_only_in_metadata_is_supported():
    """Observed: 9 of 10 correct "D.K. Basu, 18 December 1996" answers were
    removed because the passage text does not repeat the case name or date."""
    nli = RuleNLI((f"Judgment: {DKB}, decided on 18 December 1996.", "laid down", (0.9, 0.0)))
    [r] = verify(ATTRIBUTION, [passage(1, SAFEGUARDS, DKB, DKB_DATE)], nli)
    assert r["verification_status"] == SUPPORTED
    assert r["claim_type"] == "attribution" and r["missing_facts"] == []
    assert r["attribution"]["date_check"] == "match"
    assert r["attribution"]["cases"] == [{"case_name": DKB, "judgment_date": DKB_DATE}]
    assert any(p.startswith("Judgment: D.K. Basu") for p in nli.premises)


def test_without_metadata_the_same_claim_is_still_not_supported():
    """The fix relies on trusted metadata, not on relaxed thresholds."""
    nli = RuleNLI((f"Judgment: {DKB}", "laid down", (0.9, 0.0)))
    [r] = verify(ATTRIBUTION, [passage(1, SAFEGUARDS)], nli)
    assert r["verification_status"] == UNSUPPORTED
    assert r.get("claim_type") != "attribution" and r["unsupported_reason"] == "unverifiable"
    assert {"name 'D.K. Basu'", "date '18 December 1996'"} <= set(r["missing_facts"])


def test_a_judgment_only_cited_inside_another_judgment_gets_no_metadata_support():
    """Distinguish the judgment that laid a rule down from one that discusses it."""
    cited = passage(1, "This Court in D.K. Basu laid down requirements for every arrest.", ARNESH, ARNESH_DATE)
    nli = RuleNLI(("Judgment:", "laid down", (0.9, 0.0)))
    [r] = verify(ATTRIBUTION, [cited], nli)
    assert r.get("claim_type") != "attribution"
    assert not any(p.startswith("Judgment:") for p in nli.premises)  # no header for a different judgment
    assert r["verification_status"] != SUPPORTED  # the decision date is in no passage


def test_a_decision_date_that_differs_from_the_metadata_is_a_contradiction():
    wrong = ATTRIBUTION.replace("18 December 1996", "18 December 1997")
    nli = RuleNLI((f"Judgment: {DKB}", "laid down", (0.9, 0.0)))
    [r] = verify(wrong, [passage(1, SAFEGUARDS, DKB, DKB_DATE)], nli)
    assert r["verification_status"] == UNSUPPORTED
    assert r["unsupported_reason"] == "contradicted" and r["contradicted"] is True
    assert r["attribution"]["date_check"] == "conflict"
    assert any("conflicts with the decision date" in m for m in r["missing_facts"])


def test_other_dates_in_an_attributed_claim_are_not_read_as_the_decision_date():
    """Observed while fixing: "following an order dated 30 August 1968" (the
    trial court's order) was taken for the Supreme Court's decision date."""
    claim = "In Rudul Sah v. State of Bihar, the Court noted the order dated 30 August 1968 [1]."
    nli = RuleNLI(("30 August 1968", "noted", (0.9, 0.0)))
    [r] = verify(claim, [passage(1, "On 30 August 1968 the Judge passed the order of detention.", RUDUL, RUDUL_DATE)], nli)
    assert r["attribution"]["date_check"] is None
    assert not any("conflicts" in m for m in r["missing_facts"])
    assert r.get("unsupported_reason") != "contradicted"


def test_case_names_are_matched_by_first_party_and_generic_parties_need_the_full_name():
    assert short_name(RUDUL) == "Rudul Sah"
    assert names_case("laid down in D. K. Basu's case", DKB)
    assert names_case("as held in Rudul Sah v. State of Bihar", RUDUL)
    assert not names_case("the State of Bihar argued", "State of Bihar v. Ram Kumar")
    assert names_case("in State of Bihar v. Ram Kumar the Court held", "State of Bihar v. Ram Kumar")


# ─── Negative statements ("no compensation was ordered") ─────────────────────

def test_observed_no_compensation_answer_is_removed():
    """Observed: "The Supreme Court did not order any compensation for Rudul
    Sah" was kept as partly supported; the Court ordered Rs. 30,000."""
    nli = RuleNLI(("Rs. 30,000", "did not order", (0.0, 0.95)))
    [r] = verify("The Supreme Court did not order any compensation for Rudul Sah [1].",
                 [passage(1, ORDER, RUDUL, RUDUL_DATE)], nli)
    assert r["verification_status"] == UNSUPPORTED and r["unsupported_reason"] == "contradicted"


def test_word_overlap_cannot_establish_a_negative_statement():
    claim = "The Supreme Court did not order any compensation for the detention of the petitioner [1]."
    [r] = verify(claim, [passage(1, DETENTION)], RuleNLI())
    assert r["scores"]["content_coverage"] >= 0.5  # the old lexical rule would have said PARTIAL
    assert r["verification_status"] == UNSUPPORTED and r["unsupported_reason"] == "unverifiable"
    assert any("negative statement" in m for m in r["missing_facts"])


def test_the_same_overlap_still_gives_partial_support_for_a_positive_statement():
    [r] = verify("The petitioner claimed compensation for the detention [1].", [passage(1, DETENTION)], RuleNLI())
    assert r["verification_status"] == PARTIAL


def test_an_embedded_negation_is_not_a_negative_statement():
    claim = "The Court questioned why the petitioner had not been released after his acquittal [1]."
    assert not _NEGATIVE.search(claim)
    [r] = verify(claim, [passage(1, "The Court asked why the petitioner had not been released after his acquittal.")],
                 RuleNLI())
    assert r["verification_status"] == PARTIAL


@pytest.mark.parametrize("text", [
    "The Supreme Court did not order any compensation.",
    "The judgment contains no provision directing the State to pay damages.",
    "No compensation was awarded to him.",
    "The orders do not include a compensation award.",
])
def test_negative_outcome_statements_are_recognised(text):
    assert _NEGATIVE.search(text)


def test_the_lexical_baseline_is_unchanged_for_negative_statements():
    """The lexical method is the published baseline comparator; it is not retuned."""
    assert _status(0.6, 0.0, 1.0, 0.6, nli=False, negative=True) == PARTIAL


# ─── Why a claim is unsupported ──────────────────────────────────────────────

def test_contradicted_needs_a_contradicting_passage_the_claim_relies_on():
    claim = "Every arrested person must be produced before the Governor within one hour [{n}]."
    other = passage(2, "Every arrested person must be produced before the Governor within one hour of arrest.")
    nli = RuleNLI(("Governor", "Governor", (0.0, 0.99)))
    [cites_1] = verify(claim.format(n=1), [passage(1, SAFEGUARDS), other], nli)
    [cites_2] = verify(claim.format(n=2), [passage(1, SAFEGUARDS), other], nli)
    assert cites_1["verification_status"] == cites_2["verification_status"] == UNSUPPORTED
    assert cites_1["unsupported_reason"] == "unverifiable"  # passage [2] is not what it relies on
    assert cites_2["unsupported_reason"] == "contradicted"


def test_summary_counts_contradicted_and_unverifiable_claims():
    rows = [
        {"verification_status": UNSUPPORTED, "unsupported_reason": "contradicted", "citation_correct": None},
        {"verification_status": UNSUPPORTED, "unsupported_reason": "unverifiable", "citation_correct": None},
        {"verification_status": SUPPORTED, "unsupported_reason": None, "citation_correct": True},
    ]
    s = summarise(rows)
    assert (s["contradicted"], s["unverifiable"], s["unsupported"]) == (1, 1, 2)


# ─── Compensation questions: retrieval ───────────────────────────────────────

@pytest.mark.parametrize("question,expected", [
    ("What compensation did the Supreme Court order for Rudul Sah?", True),
    ("How much was awarded to the widow?", True),
    ("What did the court order the State to pay him?", True),
    ("What safeguards must the police follow when arresting a person?", False),
    ("When was that case decided?", False),
])
def test_monetary_questions_are_recognised(question, expected):
    assert monetary.is_monetary(question) is expected
    assert (monetary.expansion_query(question) is not None) is expected


def test_amounts_are_recognised_in_passages():
    assert monetary.states_amount(ORDER)
    assert monetary.states_amount("a sum of 2 lakhs as compensation")
    assert not monetary.states_amount(DETENTION)


AMOUNT_DOCS = {
    ("A", 0): "the court discussed compensation for the illegal detention of the petitioner",
    ("A", 1): "the State must pay to the petitioner a further sum of Rs. 30,000",
    ("A", 2): "the State had already paid Rs. 5,000 to the petitioner",
    ("A", 3): "a third amount of Rs. 100 for costs",
    ("B", 0): "an unrelated judgment ordering a payment of Rs. 1,00,000",
}


async def test_expansion_passages_are_appended_after_the_unchanged_pool(monkeypatch):
    """Observed: the order passage never entered the 16-passage pool."""
    monkeypatch.setattr(settings, "HYBRID_SEARCH", False)
    rag = _pipeline(Store(AMOUNT_DOCS), [])

    async def search(query, n_results, where=None):
        hits = [("A", 1)] if monetary.EXPANSION in query else [("A", 0)]
        return {"ids": [[f"{c}__chunk_{i}" for c, i in hits]], "documents": [[AMOUNT_DOCS[k] for k in hits]],
                "metadatas": [[{"case_id": c, "chunk_index": i} for c, i in hits]], "distances": [[0.1]]}

    rag._embedder.similarity_search.side_effect = search
    _, metas = await rag._retrieve_candidates("What compensation was ordered?", "What compensation was ordered?", None)
    assert [(m["case_id"], m["chunk_index"]) for m in metas] == [("A", 0), ("A", 1)]
    _, metas = await rag._retrieve_candidates("What safeguards apply?", "What safeguards apply?", None)
    assert [(m["case_id"], m["chunk_index"]) for m in metas] == [("A", 0)]  # not monetary: no extra search


class FixedReranker:
    def __init__(self, score_for):
        self.score_for, self.queries = score_for, []

    async def rerank(self, query, documents, top_k=None):
        self.queries.append(query)
        ranked = sorted(((i, self.score_for(query, d)) for i, d in enumerate(documents)), key=lambda t: -t[1])
        return ranked[:top_k] if top_k else ranked


async def test_amount_passages_from_the_top_judgments_are_added_as_extra_documents():
    rag = _pipeline(Store(AMOUNT_DOCS), [])
    rag._reranker = FixedReranker(lambda q, d: 0.9 if "30,000" in d else 0.5)
    keys = list(AMOUNT_DOCS)
    docs = [AMOUNT_DOCS[k] for k in keys]
    meta = [{"case_id": c, "chunk_index": i, "case_name": c} for c, i in keys]
    reranked = [(0, 0.95)]  # only ("A", 0) made the top passages
    context, citations, passages = ["[Document 1]"], [{"chunk_id": "A__chunk_0", "rank": 1}], [(1, docs[0], meta[0])]

    added = await rag._add_amount_evidence("What compensation was ordered?", docs, meta, reranked,
                                           context, citations, passages)
    assert added is True
    new = citations[1:]
    assert len(new) == monetary.MAX_AMOUNT_PASSAGES
    assert [c["chunk_id"] for c in new][0] == "A__chunk_1"  # best by the expansion query
    assert all(c["case_id"] == "A" and c["selected_for"] == "amount evidence" for c in new)  # never judgment B
    assert [c["rank"] for c in new] == [2, 3] and [p[0] for p in passages] == [1, 2, 3]

    before = len(citations)
    assert await rag._add_amount_evidence("What safeguards apply?", docs, meta, reranked,
                                          context, citations, passages) is False
    assert len(citations) == before


# ─── Attribution questions: retrieval gate ───────────────────────────────────

@pytest.mark.parametrize("question,topic", [
    ("Which judgment laid down the requirements police must follow when arresting a person, and in which year?",
     "laid down the requirements police must follow when arresting a person"),
    ("Which judgment held that compensation can be awarded for illegal detention, and when?",
     "held that compensation can be awarded for illegal detention"),
    ("In which case did the Supreme Court award compensation for illegal detention?",
     "did the Supreme Court award compensation for illegal detention"),
    ("What safeguards must the police follow when arresting a person?", None),
    ("When was that case decided?", None),
])
def test_attribution_topic(question, topic):
    assert attribution_topic(question) == topic


async def test_an_attribution_question_is_also_reranked_by_its_topic():
    """Observed: the frame "Which judgment …, and in which year?" pulled the
    right passages from 0.99 to 0.51, under the 0.6 gate."""
    rag = _pipeline(Store(AMOUNT_DOCS), [])
    q = "Which judgment laid down the requirements police must follow when arresting a person, and in which year?"
    rag._reranker = FixedReranker(lambda query, d: 0.5 if "which" in query.lower() else 0.99)
    ranked = await rag._rerank(q, q, ["passage"], top_k=1)
    assert ranked == [(0, 0.99)]
    assert attribution_topic(q) in rag._reranker.queries

    rag._reranker = FixedReranker(lambda query, d: 0.42)
    assert await rag._rerank("What safeguards apply?", "What safeguards apply?", ["passage"], top_k=1) == [(0, 0.42)]
    assert rag._reranker.queries == ["What safeguards apply?"]  # other questions: scored as before


# ─── Answer prompt ───────────────────────────────────────────────────────────

def test_the_answer_prompt_states_the_attribution_and_outcome_rules():
    system = " ".join(prompt_templates.LEGAL_QA_SYSTEM.split())
    assert "answer from the header of the document" in system
    assert "only if the document comes from that judgment" in system
    assert "Never conclude that the court did NOT order" in system
    assert "Keep apart what the court ordered or awarded" in system


def test_pipeline_passes_the_judgment_date_to_the_verifier():
    import inspect

    from app.services.ai.rag_pipeline import RAGPipeline

    assert 'judgment_date=meta.get("date")' in inspect.getsource(RAGPipeline._verify)
