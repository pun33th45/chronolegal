"""Derived (computed) claims are verified by recomputation from evidence
dates; citation markers in the "【n】" form are normalised to "[n]"."""

from unittest.mock import AsyncMock, patch

import pytest

from app.services.ai.citations import normalize_citation_markers
from app.services.ai.rag_pipeline import RAGPipeline
from app.services.verification.derived import stated_durations, verify_derived
from app.services.verification.verifier import EvidencePassage, verify_answer

LETTER = ("The Executive Chairman, Legal Aid Services, West Bengal, on 26th August, 1986 addressed a letter "
          "to the Chief Justice of India.")
HEADER = "PETITIONER: SHRI D.K. BASU Vs. RESPONDENT: STATE OF WEST BENGAL DATE OF JUDGMENT: 18/12/1996 BENCH: KULDIP SINGH"
RUDUL = ("Though the petitioner was acquitted by the Court of Sessions, Muzaffarpur, Bihar, on June 3, 1968 he was "
         "released from the jail on October 16, 1982, that is to say, more than 14 years after he was acquitted.")


class NoEntailmentNLI:
    """No passage entails a number it does not state — the real failure mode."""

    name = "none"

    def score(self, pairs):
        return [{"entailment": 0.01, "contradiction": 0.01, "neutral": 0.98} for _ in pairs]


def passages(*texts):
    return [EvidencePassage(i + 1, t, "c", "C", f"c__chunk_{i}") for i, t in enumerate(texts)]


# ─── Parsing stated durations ───────────────────────────────────────────────

@pytest.mark.parametrize("text,expected", [
    ("amounts to 3,767 days", [(None, None, None, 3767)]),
    ("a period of 14 years, 4 months and 13 days", [(None, 14, 4, 13)]),
    ("more than 14 years after", [("more than", 14, None, None)]),
    ("about 8 months later", [("about", None, 8, None)]),
    ("the court sat for long", []),
])
def test_stated_durations(text, expected):
    got = [(s.qualifier, s.years, s.months, s.days) for s in stated_durations(text)]
    assert got == expected


# ─── The ablation failure: "3,767 days" removed although correct ────────────

ANSWER_T4 = ("The letter addressed to the Chief Justice was dated 26 August 1986 [2], and the judgment was "
             "delivered on 18 December 1996 [1]. The interval between these two dates amounts to 3,767 days "
             "(10 years, 3 months, 22 days).")


def test_correct_computed_interval_is_supported_as_derived():
    r = verify_answer(ANSWER_T4, passages(HEADER, LETTER), nli=NoEntailmentNLI())
    derived = [c for c in r["claims"] if c["claim_type"] == "derived"]
    assert len(derived) == 1
    c = derived[0]
    assert c["verification_status"] == "SUPPORTED"
    assert c["derivation"]["computed"]["days"] == 3767
    assert c["derivation"]["basis"] == "context"  # endpoints from the preceding sentence
    assert {e["date"] for e in c["derivation"]["endpoints"]} == {"1986-08-26", "1996-12-18"}
    assert "3,767 days" in r["verified_answer"]


def test_wrong_computed_interval_is_unsupported():
    wrong = ANSWER_T4.replace("3,767 days", "3,900 days").replace("(10 years, 3 months, 22 days)", "")
    r = verify_answer(wrong, passages(HEADER, LETTER), nli=NoEntailmentNLI())
    c = next(c for c in r["claims"] if c["claim_type"] == "derived")
    assert c["verification_status"] == "UNSUPPORTED"
    assert "does not match" in c["missing_facts"][0]
    assert "3,900" not in r["verified_answer"]


def test_wrong_breakdown_is_unsupported_even_if_the_day_count_is_right():
    wrong = ANSWER_T4.replace("10 years, 3 months, 22 days", "11 years, 3 months, 22 days")
    r = verify_answer(wrong, passages(HEADER, LETTER), nli=NoEntailmentNLI())
    c = next(c for c in r["claims"] if c["claim_type"] == "derived")
    assert c["verification_status"] == "UNSUPPORTED"


def test_endpoint_date_not_in_evidence_gives_no_derived_verdict():
    # 1 January 1990 is stated nowhere: the calculation cannot be grounded.
    claim = "Between 1 January 1990 and 18 December 1996 there were 2543 days."
    assert verify_derived(claim, "", [(1, HEADER), (2, LETTER)]) is None
    r = verify_answer(claim, passages(HEADER, LETTER), nli=NoEntailmentNLI())
    assert r["claims"][0]["claim_type"] == "direct"
    assert r["claims"][0]["verification_status"] == "UNSUPPORTED"


def test_qualified_and_breakdown_durations():
    ok = "The petitioner was acquitted on June 3, 1968 and released on October 16, 1982, more than 14 years later."
    assert verify_derived(ok, "", [(1, RUDUL)])["status"] == "SUPPORTED"
    exact = "From June 3, 1968 to October 16, 1982 is 14 years, 4 months and 13 days."
    assert verify_derived(exact, "", [(1, RUDUL)])["status"] == "SUPPORTED"
    wrong = "From June 3, 1968 to October 16, 1982 is more than 15 years."
    assert verify_derived(wrong, "", [(1, RUDUL)])["status"] == "UNSUPPORTED"


def test_endpoints_from_the_temporal_graph_still_need_evidence_dates():
    temporal = {"gap": {"exact": True, "from": "1968-06-03", "to": "1982-10-16", "days": 5248}}
    claim = "The acquittal and the release were 5,248 days apart."
    assert verify_derived(claim, "", [(1, RUDUL)], temporal)["basis"] == "temporal_graph"
    assert verify_derived(claim, "", [(1, LETTER)], temporal) is None  # dates not in the passages


def test_non_duration_claims_stay_direct():
    r = verify_answer("The petitioner was acquitted on June 3, 1968 [1].", passages(RUDUL), nli=NoEntailmentNLI())
    assert r["claims"][0]["claim_type"] == "direct"


# ─── Citation markers ───────────────────────────────────────────────────────

@pytest.mark.parametrize("raw,expected", [
    ("held so【1】.", "held so[1]."),
    ("see【1】【4】", "see[1][4]"),
    ("both【2, 5】", "both[2, 5]"),
    ("cursor form【3†L10-L15】", "cursor form[3]"),
    ("full-width comma【1，2】", "full-width comma[1, 2]"),
    ("already [2] and [1994] 3 SCR 1", "already [2] and [1994] 3 SCR 1"),
    ("no markers", "no markers"),
])
def test_normalize_citation_markers(raw, expected):
    assert normalize_citation_markers(raw) == expected


@pytest.mark.asyncio
async def test_generate_text_normalises_markers():
    from app.services.ai import llm_provider

    fake = AsyncMock()
    fake.ainvoke = AsyncMock(return_value=type("R", (), {"content": "The court held X【1】【7】."})())
    with patch.object(llm_provider, "get_llm", return_value=fake):
        text = await llm_provider.generate_text("q")
    assert text == "The court held X[1][7]."
    # ...so the existing invalid-citation cleanup now applies to this model's output
    assert RAGPipeline._strip_invalid_citations(text, 5) == "The court held X[1]."


def test_lenticular_markers_count_for_the_compare_coverage_check():
    import re

    answer = normalize_citation_markers("Case A held X【1】; Case B held Y【4】.")
    nums = {int(n) for grp in re.findall(r"\[(\d+(?:\s*,\s*\d+)*)\]", answer) for n in grp.split(",")}
    assert nums == {1, 4}
