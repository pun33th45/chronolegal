"""Module C: claim extraction, evidence matching, verification statuses,
citation correctness and answer correction.

The NLI model is replaced by a deterministic scorer so these tests check
the verifier's decision logic, not the model."""

import pytest

from app.services.verification.claims import extract_claims
from app.services.verification.verifier import (
    PARTIAL,
    SUPPORTED,
    UNSUPPORTED,
    EvidencePassage,
    correct_answer,
    fact_coverage,
    key_facts,
    verify_answer,
)

P1 = ("Though the petitioner was acquitted by the Court of Sessions, Muzaffarpur, Bihar, on June 3, 1968 he was "
      "released from the jail on October 16, 1982, that is to say, more than 14 years after he was acquitted.")
P2 = "On April 16, 1983, Shri Alakh Deo Singh, Jailor, Muzaffarpur Central Jail, filed an affidavit in pursuance of that order."
P3 = "The power of arrest under Section 41 of the Code must be exercised with care, as held in Joginder Kumar."
PASSAGES = [EvidencePassage(1, P1, "c", "Rudul Sah", "c__chunk_9"),
            EvidencePassage(2, P2, "c", "Rudul Sah", "c__chunk_15"),
            EvidencePassage(3, P3, "c", "Rudul Sah", "c__chunk_30")]


class FakeNLI:
    """Entails iff every content word of the hypothesis is in the premise;
    contradicts if the premise states a different date/number for it."""

    name = "fake-nli"

    def score(self, pairs):
        from app.services.verification.verifier import content_tokens

        out = []
        for premise, hyp in pairs:
            ht, pt = content_tokens(hyp), content_tokens(premise)
            cov = len(ht & pt) / len(ht) if ht else 0
            cov_ok = cov >= 0.8 and fact_coverage(key_facts(hyp), premise)[0] == 1.0
            contra = cov >= 0.6 and not cov_ok and bool(key_facts(hyp)["dates"])
            out.append({"entailment": 0.95 if cov_ok else (0.3 if cov >= 0.6 and not contra else 0.02),
                        "contradiction": 0.9 if contra else 0.02, "neutral": 0.05})
        return out


# ─── Claim extraction ───────────────────────────────────────────────────────

def test_claims_split_sentences_and_record_citations():
    answer = ("### Facts\n"
              "The petitioner was acquitted on June 3, 1968 [1]. He was released on October 16, 1982 [1, 2].\n"
              "- The Jailor filed an affidavit on April 16, 1983 [2].\n"
              "Based on the provided documents, here is the answer.")
    claims = extract_claims(answer)
    assert [c.text for c in claims] == [
        "The petitioner was acquitted on June 3, 1968.",
        "He was released on October 16, 1982.",
        "The Jailor filed an affidavit on April 16, 1983.",
    ]
    assert [c.cited_documents for c in claims] == [[1], [1, 2], [2]]
    for c in claims:  # spans point back into the original answer
        assert answer[c.start:c.end].strip().startswith(c.text[:10].split()[0]) or c.text[:5] in answer[c.start:c.end]


def test_lenticular_citation_markers_are_recognised():
    c = extract_claims("The Jailor filed an affidavit on April 16, 1983【2】【3】.")[0]
    assert c.cited_documents == [2, 3] and "【" not in c.text


def test_questions_headings_and_meta_statements_are_not_claims():
    answer = "## Summary\nWhat did the court decide?\nNote: this is not legal advice.\nI couldn't find more."
    assert extract_claims(answer) == []


def test_semicolon_clauses_become_separate_claims():
    claims = extract_claims("The petitioner was acquitted in 1968 by the Sessions Court; he was released only in 1982 from jail [1].")
    assert len(claims) == 2


def test_absence_statements_are_marked():
    c = extract_claims("The judgment does not state the date on which the petitioner was arrested.")[0]
    assert c.kind == "absence"


# ─── Key facts ──────────────────────────────────────────────────────────────

def test_key_facts_require_dates_inside_the_claims_date():
    assert fact_coverage(key_facts("He was released in 1982."), P1)[0] == 1.0  # Oct 16, 1982 is in 1982
    cov, missing = fact_coverage(key_facts("He was released on October 16, 1985."), P1)
    assert cov == 0.0 and "date 'October 16, 1985'" in missing
    cov, _ = fact_coverage(key_facts("He was released on October 16, 1982."), "He was released in 1982.")
    assert cov == 0.0  # a year does not establish a day


def test_numbers_and_provisions():
    assert fact_coverage(key_facts("He was detained for more than 14 years."), P1)[0] == 1.0
    assert fact_coverage(key_facts("He was detained for more than 20 years."), P1)[0] == 0.0
    assert fact_coverage(key_facts("Arrest is governed by S. 41."), P3)[0] == 1.0
    assert fact_coverage(key_facts("Arrest is governed by Section 42."), P3)[0] == 0.0


# ─── Verification ───────────────────────────────────────────────────────────

def _verify(answer, **kw):
    return verify_answer(answer, PASSAGES, nli=FakeNLI(), **kw)


def test_supported_claim():
    r = _verify("The petitioner was acquitted by the Court of Sessions, Muzaffarpur, on June 3, 1968 [1].")
    c = r["claims"][0]
    assert c["verification_status"] == SUPPORTED
    assert c["document_reference"]["chunk_id"] == "c__chunk_9"
    assert c["supporting_passage"] and c["citation_correct"] is True
    assert 0.5 < c["confidence"] <= 1.0 and c["method"] == "nli"


def test_wrong_date_is_unsupported_even_with_a_citation():
    r = _verify("The petitioner was released from the jail on October 16, 1985 [1].")
    c = r["claims"][0]
    assert c["verification_status"] == UNSUPPORTED
    assert c["citation_correct"] is False  # cited, but the cited passage does not establish it
    assert any("1985" in m for m in c["missing_facts"])


def test_fabricated_claim_is_unsupported():
    r = _verify("The State of Bihar paid the petitioner compensation of Rs. 5 lakhs in 1984 [2].")
    assert r["claims"][0]["verification_status"] == UNSUPPORTED


def test_partially_supported_claim():
    # Topic and date match passage 2, but the claim adds a detail (the "District Magistrate") it does not state.
    r = _verify("On April 16, 1983, the District Magistrate filed an affidavit in pursuance of that order [2].")
    assert r["claims"][0]["verification_status"] in (PARTIAL, UNSUPPORTED)
    assert r["claims"][0]["verification_status"] != SUPPORTED


def test_citation_to_a_missing_passage_is_reported():
    r = _verify("The petitioner was acquitted on June 3, 1968 [7].")
    assert r["claims"][0]["invalid_citations"] == [7]
    assert r["claims"][0]["citation_correct"] is False


def test_uncited_claim_has_no_citation_verdict():
    r = _verify("The petitioner was acquitted on June 3, 1968.")
    assert r["claims"][0]["citation_correct"] is None
    assert r["summary"]["uncited_claims"] == 1


def test_answer_correction_removes_unsupported_and_keeps_supported():
    answer = ("- The petitioner was acquitted on June 3, 1968 [1].\n"
              "- The State paid compensation of Rs. 5 lakhs in 1984 [2].\n"
              "- On April 16, 1983, Shri Alakh Deo Singh, Jailor, filed an affidavit [2].")
    r = _verify(answer)
    assert r["corrected"] is True
    assert "compensation" not in r["verified_answer"]
    assert "acquitted on June 3, 1968 [1]" in r["verified_answer"]
    assert "affidavit [2]" in r["verified_answer"]
    assert "1 statement(s) from the draft answer were removed" in r["verified_answer"]
    assert r["original_answer"] == answer


def test_all_unsupported_becomes_insufficient_evidence():
    r = _verify("The State paid compensation of Rs. 5 lakhs in 1984 [2]. The Governor pardoned the jailor in 1990 [1].")
    assert "does not contain sufficient evidence" in r["verified_answer"]


def test_partial_claims_are_marked_not_removed():
    results = [{"verification_status": PARTIAL, "span": [0, 10]}]
    text, changes = correct_answer("Claim one. Rest.", results)
    assert "only partly supported" in text and changes == {"removed": 0, "marked": 1}


def test_summary_rates():
    r = _verify("The petitioner was acquitted on June 3, 1968 [1]. The State paid compensation of Rs. 5 lakhs in 1984 [2].")
    s = r["summary"]
    assert s["total_claims"] == 2 and s["supported"] == 1 and s["unsupported"] == 1
    assert s["support_rate"] == 0.5 and s["citation_correctness"] == 0.5


def test_lexical_fallback_is_labelled():
    r = verify_answer("The petitioner was acquitted on June 3, 1968 [1].", PASSAGES, use_nli=False)
    assert r["claims"][0]["method"] == "lexical"
    assert r["summary"]["method"] == "lexical" and r["summary"]["model"] is None


def test_no_claims_no_change():
    r = _verify("What did the court decide?")
    assert r["claims"] == [] and r["verified_answer"] == "What did the court decide?" and r["corrected"] is False


@pytest.mark.parametrize("bad", ["", "   "])
def test_empty_answer(bad):
    r = _verify(bad)
    assert r["claims"] == []


# ─── Markdown tables ────────────────────────────────────────────────────────
# A table's header and |---| rows are layout, not statements; each data row is
# one claim; correcting the answer must never break the table's column count.

TABLE = ("| Date | Event | Source |\n"
         "|------|-------|--------|\n"
         "| 3 June 1968 | The petitioner was acquitted by the Court of Sessions | [1] |\n"
         "| 1984 | The State paid compensation of Rs. 5 lakhs to the petitioner | [2] |\n"
         "| 16 April 1983 | Shri Alakh Deo Singh, Jailor, filed an affidavit | [2] |\n")


def _gfm_table_ok(text: str) -> bool:
    """Every table line has the header's column count (GFM's own rule)."""
    rows = [ln for ln in text.splitlines() if ln.strip().startswith("|")]
    return bool(rows) and len({ln.strip().strip("|").count("|") for ln in rows}) == 1


def test_table_header_and_delimiter_rows_are_not_claims():
    claims = extract_claims(TABLE)
    assert len(claims) == 3
    assert all(c.block == "table_row" for c in claims)
    assert not any("Date" in c.text and "Event" in c.text for c in claims)


def test_table_row_claim_joins_cells_and_keeps_citations():
    c = extract_claims(TABLE)[0]
    assert c.text == "3 June 1968: The petitioner was acquitted by the Court of Sessions"
    assert c.cited_documents == [1]
    # The span is inside the outer pipes.
    assert TABLE[c.start] != "|" and TABLE[c.end] in " |"


def test_pipes_outside_a_table_are_ordinary_text():
    claims = extract_claims("The petitioner | was acquitted on June 3, 1968 [1].")
    assert len(claims) == 1 and claims[0].block == "text"


def test_partial_marker_stays_inside_the_last_cell():
    claims = extract_claims(TABLE)
    results = [{"verification_status": PARTIAL, "span": [claims[0].start, claims[0].end], "block": "table_row"}]
    text, changes = correct_answer(TABLE, results)
    assert changes["marked"] == 1 and _gfm_table_ok(text)
    assert "[1] *(only partly supported by the cited passages)* |" in text


def test_unsupported_table_row_is_removed_whole():
    r = _verify(TABLE)
    statuses = [c["verification_status"] for c in r["claims"]]
    assert statuses[1] == UNSUPPORTED  # the compensation row
    assert "compensation" not in r["verified_answer"]
    assert _gfm_table_ok(r["verified_answer"])
    assert "| Date | Event | Source |" in r["verified_answer"]
    assert all(c["block"] == "table_row" for c in r["claims"])


# P1-9: the lexical fallback treats "not" as a stop word, so negation must be checked separately.
def test_lexical_fallback_rejects_negated_claim():
    r = verify_answer("The petitioner was not acquitted by the Court of Sessions [1].", PASSAGES, use_nli=False)
    c = r["claims"][0]
    assert c["method"] == "lexical" and c["verification_status"] == UNSUPPORTED
    assert any("negation differs" in m for m in c["missing_facts"])


def test_lexical_fallback_rejects_claim_negated_in_evidence():
    passages = [EvidencePassage(1, "The petitioner was not released from the jail on October 16, 1982.", "c", "Rudul Sah")]
    r = verify_answer("The petitioner was released from the jail on October 16, 1982 [1].", passages, use_nli=False)
    assert r["claims"][0]["verification_status"] == UNSUPPORTED


def test_lexical_fallback_keeps_matching_polarity():
    r = verify_answer("The petitioner was acquitted by the Court of Sessions on June 3, 1968 [1].", PASSAGES, use_nli=False)
    assert r["claims"][0]["verification_status"] == SUPPORTED
    passages = [EvidencePassage(1, "The petitioner was not released from the jail for 14 years.", "c", "Rudul Sah")]
    r = verify_answer("The petitioner was not released from the jail for 14 years [1].", passages, use_nli=False)
    assert r["claims"][0]["verification_status"] != UNSUPPORTED


def test_negation_unrelated_word_does_not_conflict():
    from app.services.verification.verifier import polarity_conflict

    assert polarity_conflict("The petitioner was acquitted.", "The accused is acquitted but not released.") == set()
    assert polarity_conflict("He was not acquitted.", "He was acquitted.") == {"acquitt"}


# P1-7: only statements about what the sources say are skipped as "absence".
@pytest.mark.parametrize("text,kind", [
    ("The judgment does not state the date on which the petitioner was arrested.", "absence"),
    ("The jailor's affidavit does not mention the date of release.", "absence"),
    ("The date of arrest is not stated in the judgment.", "absence"),
    ("The Court does not specify when the petitioner was arrested.", "absence"),
    ("Article 21 does not provide a remedy of compensation in writ proceedings [1].", "factual"),
    ("Section 41 does not state any limit on the power of arrest [2].", "factual"),
])
def test_absence_only_for_statements_about_the_sources(text, kind):
    assert extract_claims(text)[0].kind == kind
