"""P0-3 (FINAL_PRE_RELEASE_AUDIT.md): a dissent or a counsel's argument must never verify a
claim about what the Court held, however high the entailment score.

The NLI model is replaced by a deterministic scorer that entails whenever the premise covers
the claim's words (so it behaves like the real model did in the audit probe: entailment 0.996
for the dissent). The tests therefore check the verifier's attribution logic, not the model.
"""

import pytest

from app.services.verification import speaker as spk
from app.services.verification.verifier import PARTIAL, SUPPORTED, UNSUPPORTED, EvidencePassage, verify_answer
from tests.unit.test_claim_verification import FakeNLI

DISSENT = ("KHANNA, J. (dissenting): I regret I am unable to agree with the majority. The State has got no power "
           "to deprive a person of his life or liberty without the authority of law.")
MAJORITY = ("The Judgment of the Court was delivered by RAY, C.J.: The Presidential order suspends the right to move "
            "any court for the enforcement of Article 21.")
COUNSEL = "Learned counsel for the State contended that the detention of the petitioner was lawful and valid."
NO_MARKER = "The State has got no power to deprive a person of his life or liberty without the authority of law."


def _p(n, text, case="adm"):
    return EvidencePassage(n, text, case, "ADM Jabalpur v. Shivakant Shukla", f"{case}__chunk_{n}")


def _verify(answer, passages):
    return verify_answer(answer, passages, nli=FakeNLI(), correct=False)["claims"][0]


# ─── Claim speaker ───────────────────────────────────────────────────────────

@pytest.mark.parametrize("claim,expected", [
    ("The Court held that the State has no power to deprive a person of liberty.", spk.COURT),
    ("It was held that the detention was illegal.", spk.COURT),
    ("The Supreme Court directed the release of the petitioner.", spk.COURT),
    ("In his dissent, Khanna J. said the State has no such power.", spk.DISSENT),
    ("Counsel for the State contended that the detention was lawful.", spk.PARTY),
    ("The petitioner argued that the detention was unlawful.", spk.PARTY),
    ("The petitioner was released on October 16, 1982.", None),
])
def test_claim_speaker(claim, expected):
    assert spk.claim_speaker(claim) == expected


# ─── Dissent ────────────────────────────────────────────────────────────────

def test_dissent_never_supports_the_court_held():
    r = _verify("The Court held that the State has no power to deprive a person of his life or liberty without "
                "the authority of law [1].", [_p(1, DISSENT), _p(2, MAJORITY)])
    assert r["scores"]["entailment"] >= 0.9  # the model is fooled; the verdict must not be
    assert r["verification_status"] == UNSUPPORTED
    assert r["unsupported_reason"] == "attribution_mismatch"
    assert (r["speaker"]["claim"], r["speaker"]["evidence"]) == ("court", "dissent")
    assert "dissenting opinion" in r["speaker"]["note"] and "not the judgment of the Court" in r["speaker"]["note"]
    assert r["speaker"]["issue"].startswith("attribution: the claim reports the Court")
    assert r["supporting_passage"] is None  # the dissent is shown only as the closest passage


def test_claim_about_the_dissent_is_supported_by_the_dissent():
    r = _verify("In his dissent, Khanna J. said the State has no power to deprive a person of his life or liberty "
                "without the authority of law [1].", [_p(1, DISSENT), _p(2, MAJORITY)])
    assert r["verification_status"] == SUPPORTED and r["speaker"]["evidence"] == "dissent"


def test_court_claim_uses_the_majority_window_when_both_say_it():
    majority_says = ("The Judgment of the Court was delivered by RAY, C.J.: The State has got no power to deprive a "
                     "person of his life or liberty without the authority of law.")
    r = _verify("The Court held that the State has no power to deprive a person of his life or liberty without "
                "the authority of law [1].", [_p(1, DISSENT), _p(2, majority_says)])
    assert r["verification_status"] == SUPPORTED
    assert r["speaker"]["evidence"] == "court" and r["document_reference"]["doc_number"] == 2


def test_unknown_opinion_boundary_is_shown_as_uncertain():
    """The judgment has a dissent (passage 2) and passage 1 has no opinion marker: it may be in either."""
    r = _verify("The Court held that the State has no power to deprive a person of his life or liberty without "
                "the authority of law [1].", [_p(1, NO_MARKER), _p(2, DISSENT)])
    # Passage 2 is the dissent itself and cannot be used; passage 1 cannot be placed.
    assert r["verification_status"] == PARTIAL
    assert r["speaker"]["evidence"] == "unknown"
    assert "more than one opinion" in r["speaker"]["note"] and r["speaker"]["issue"].startswith("attribution uncertain")


def test_single_opinion_judgment_is_unaffected():
    r = _verify("The Court held that the State has no power to deprive a person of his life or liberty without "
                "the authority of law [1].", [_p(1, NO_MARKER, case="single")])
    assert r["verification_status"] == SUPPORTED and r["speaker"]["evidence"] == "court"


# ─── Party submissions ──────────────────────────────────────────────────────

def test_counsels_argument_is_not_a_finding():
    r = _verify("The Court found that the detention of the petitioner was lawful and valid [1].", [_p(1, COUNSEL)])
    assert r["verification_status"] == UNSUPPORTED and r["unsupported_reason"] == "attribution_mismatch"
    assert r["speaker"]["evidence"] == "party" and "submission" in r["speaker"]["note"]


def test_claim_reporting_the_argument_is_supported():
    r = _verify("Counsel for the State contended that the detention of the petitioner was lawful and valid [1].",
                [_p(1, COUNSEL)])
    assert r["verification_status"] == SUPPORTED and r["speaker"]["evidence"] == "party"


def test_unattributed_claim_supported_only_by_a_submission_is_partial():
    r = _verify("The detention of the petitioner was lawful and valid [1].", [_p(1, COUNSEL)])
    assert r["verification_status"] == PARTIAL
    assert "not the Court's own finding" in r["speaker"]["issue"]


def test_reported_facts_from_the_courts_narrative_are_unaffected():
    """The Rudul Sah facts the existing suite verifies still pass: no opinion marker, no submission."""
    from tests.unit.test_claim_verification import PASSAGES

    r = verify_answer("The petitioner was acquitted on June 3, 1968 [1].", PASSAGES, nli=FakeNLI(), correct=False)
    assert r["claims"][0]["verification_status"] == SUPPORTED and r["claims"][0]["speaker"]["evidence"] == "court"
