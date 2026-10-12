"""Judgment metadata extraction, on the real text of two Supreme Court
judgments (tests/unit/fixtures): Arnesh Kumar v. State of Bihar (2014) and
D.K. Basu v. State of West Bengal (1996). No database, no network."""

import json
from pathlib import Path

import pytest

from app.services.ai.case_metadata import (
    CaseMetadata,
    apply_case_metadata,
    extract_bench,
    extract_case_metadata,
    extract_directions,
    extract_disposition,
    normalize_case_name,
    summarize_case,
)

FIX = Path(__file__).parent / "fixtures"
ARNESH = (FIX / "arnesh_kumar_2014.txt").read_text(encoding="utf-8")
DK_BASU = (FIX / "dk_basu_1996.txt").read_text(encoding="utf-8")


@pytest.fixture(scope="module")
def arnesh():
    return extract_case_metadata(ARNESH, ner_judges=["Chandramauli Kr. Prasad"])


@pytest.fixture(scope="module")
def dk_basu():
    return extract_case_metadata(DK_BASU, ner_judges=["Kuldip Singh", "A.S. Anand", "Dr. Anand, J."])


# ─── Bench ──────────────────────────────────────────────────────────────────

def test_arnesh_two_judge_bench_from_the_signature_block(arnesh):
    # The header names only the author; both judges sign at the end.
    assert arnesh.bench == ["Chandramauli Kr. Prasad", "Pinaki Chandra Ghose"]


def test_dk_basu_bench_from_the_judis_header(dk_basu):
    assert dk_basu.bench == ["Kuldip Singh", "A.S. Anand"]


def test_ner_judges_only_when_no_bench_or_signatures():
    assert extract_bench("A judgment with no header or signatures.", ["Dr. Anand, J."]) == ["Anand"]


# ─── Statutes ───────────────────────────────────────────────────────────────

def test_arnesh_statutes_applied(arnesh):
    assert arnesh.statutes == ["Code of Criminal Procedure, 1973", "Indian Penal Code, 1860", "Dowry Prohibition Act, 1961"]


def test_dk_basu_passing_mentions_are_not_statutes(dk_basu):
    # Kept: the Codes whose arrest and torture provisions the court discusses.
    assert dk_basu.statutes == ["Code of Criminal Procedure, 1973", "Indian Penal Code, 1860"]
    joined = " ".join(dk_basu.statutes)
    assert "Societies Registration" not in joined   # "a society registered under the … Act"
    assert "Evidence Act" not in joined             # Law Commission's suggested Section 114-B
    assert "Rights Act" not in joined               # New Zealand Bill of Rights Act
    assert "Criminal Evidence Act" not in joined    # England's PACE 1984
    assert "Essential Commodities" not in joined    # listed once, in passing


@pytest.mark.parametrize("meta", ["arnesh", "dk_basu"])
def test_reports_and_commissions_are_never_statutes(meta, request):
    assert not any("Report" in s or "Commission" in s for s in request.getfixturevalue(meta).statutes)


# ─── Provisions ─────────────────────────────────────────────────────────────

def test_arnesh_provisions_deduplicated_and_normalized(arnesh):
    p = arnesh.provisions
    # Section 41 and its sub-clauses are ONE item; 498-A is written 498A.
    assert sum(x.startswith("Section 41 CrPC") for x in p) == 1
    assert p[0].startswith("Section 41 CrPC (incl. 41(1)")
    assert "Section 498A IPC" in p and not any("498-A" in x for x in p)
    assert "Section 41A CrPC" in p and "Section 4 Dowry Prohibition Act" in p
    # Section 6 of the CrPC (Amendment) Act, 2008 is not a CrPC section.
    assert "Section 6 CrPC" not in p


def test_dk_basu_provisions_are_its_own_not_a_cited_cases_charges(dk_basu):
    p = dk_basu.provisions
    for s in ("Section 41 CrPC", "Section 46 CrPC", "Section 50 CrPC", "Section 57 CrPC", "Section 330 IPC"):
        assert s in p
    # "…acquittal for the offences under Section 302/149 and 147 IPC" (a cited case)
    assert not any(x.startswith(("Section 302", "Section 149", "Section 147")) for x in p)
    # "Section 6 of the Constitution of Trinidad and Tobago"
    assert not any(x.startswith("Section 6 ") for x in p)


# ─── Constitutional provisions ──────────────────────────────────────────────

def test_dk_basu_articles_21_and_22(dk_basu):
    c = dk_basu.constitutional_provisions
    assert "Article 21" in c and any(x.startswith("Article 22") for x in c)
    # Article 5 (Universal Declaration) and Article 9(5) (ICCPR) are not the Constitution
    assert "Article 5" not in c and not any(x.startswith("Article 9") for x in c)


def test_arnesh_article_22_2(arnesh):
    assert arnesh.constitutional_provisions == ["Article 22 (incl. 22(2))"]


# ─── Directions, disposition, outcome ───────────────────────────────────────

def test_arnesh_eight_directions_and_appeal_allowed(arnesh):
    assert arnesh.directions.kind == "directions" and len(arnesh.directions.items) == 8
    assert arnesh.directions.items[0].startswith("All the State Governments to instruct its police officers")
    assert arnesh.disposition == "Appeal allowed"
    assert arnesh.outcome == "Appeal allowed; 8 directions issued"


def test_dk_basu_eleven_requirements(dk_basu):
    d = dk_basu.directions
    assert d.kind == "requirements" and len(d.items) == 11
    assert d.topic == "to be followed in all cases of arrest or detention"
    assert d.items[7].startswith("The arrestee should be subjected to medical examination by trained doctor every 48 hours")
    assert dk_basu.disposition is None  # the judgment states no "petition allowed/dismissed"
    assert dk_basu.outcome == "11 requirements issued, to be followed in all cases of arrest or detention"


def test_no_directions_or_disposition_in_plain_text():
    assert extract_directions("The court heard the matter.") is None
    assert extract_disposition("The court heard the matter.") is None


# ─── Case names ─────────────────────────────────────────────────────────────

@pytest.mark.parametrize("raw, expected", [
    ("Arnesh Kumar vs  State of Bihar", "Arnesh Kumar v. State of Bihar"),
    ("D.K. Basu Vs. State of West Bengal", "D.K. Basu v. State of West Bengal"),
    ("A versus B", "A v. B"),
    ("D.K. Basu v. State of West Bengal", "D.K. Basu v. State of West Bengal"),
])
def test_case_name_normalized(raw, expected):
    assert normalize_case_name(raw) == expected


# ─── LLM one-liners ─────────────────────────────────────────────────────────

async def test_summary_uses_llm_text_when_consistent(arnesh):
    async def llm(prompt):
        assert "OPERATIVE PART" in prompt and "we allow this appeal" in prompt  # operative text was given
        return json.dumps({"core_issue": "Whether police may arrest automatically under Section 498A IPC.",
                           "outcome": "Appeal allowed; guidelines issued on arrests under Section 41 CrPC"})

    core, outcome = await summarize_case(ARNESH, arnesh, llm)
    assert core.startswith("Whether police may arrest")
    assert outcome == "Appeal allowed; guidelines issued on arrests under Section 41 CrPC"


async def test_summary_outcome_contradicting_the_text_is_replaced(arnesh):
    async def llm(prompt):
        return json.dumps({"core_issue": "X", "outcome": "Appeal dismissed"})

    _, outcome = await summarize_case(ARNESH, arnesh, llm)
    assert outcome == "Appeal allowed; 8 directions issued"  # deterministic, from the text


async def test_summary_failure_falls_back(dk_basu):
    async def llm(prompt):
        raise RuntimeError("LLM down")

    core, outcome = await summarize_case(DK_BASU, dk_basu, llm)
    assert core is None and outcome == dk_basu.outcome


def test_apply_case_metadata_sets_fields_and_keeps_other_extra(arnesh):
    class Case:
        case_name = "Arnesh Kumar vs  State of Bihar"
        extra_metadata = {"judgment_date_source": "signature"}

    c = Case()
    apply_case_metadata(c, arnesh, "Core?", None)
    assert c.case_name == "Arnesh Kumar v. State of Bihar"
    assert c.judges == ["Chandramauli Kr. Prasad", "Pinaki Chandra Ghose"]
    assert c.decision_type == "Appeal allowed" and c.outcome == "Appeal allowed; 8 directions issued"
    assert c.extra_metadata["judgment_date_source"] == "signature"
    assert c.extra_metadata["constitutional_provisions"] == ["Article 22 (incl. 22(2))"]
    assert len(c.extra_metadata["directions"]["items"]) == 8


def test_empty_metadata_is_stored_as_none():
    class Case:
        case_name = "X v. Y"
        extra_metadata = None

    c = Case()
    apply_case_metadata(c, CaseMetadata([], [], [], [], None, None), None, None)
    assert c.judges is None and c.acts is None and c.sections is None and c.outcome is None
    assert c.extra_metadata["constitutional_provisions"] is None and c.extra_metadata["directions"] is None
