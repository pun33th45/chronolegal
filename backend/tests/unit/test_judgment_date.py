"""Judgment date extraction prefers the decision date stated by the court.
Excerpts are from the official Supreme Court copies used in ChronoLegal."""

from datetime import date

import pytest

from app.services.ai.judgment_date import extract_judgment_date

DK_BASU = (
    "http://JUDIS.NIC.IN SUPREME COURT OF INDIA Page 1 of 23 PETITIONER: SHRI D.K. BASU,"
    "ASHOK K. JOHRI Vs. RESPONDENT: STATE OF WEST BENGAL,STATE OF U.P. DATE OF JUDGMENT: "
    "18/12/1996 BENCH: KULDIP SINGH, A.S. ANAND ... The Executive Chairman, Legal Aid "
    "Services, West Bengal ... on 26th August, 1986 addressed a letter to the Chief Justice"
)


def test_dk_basu_uses_the_judgment_date_not_the_letter_date():
    found = extract_judgment_date(DK_BASU, ner_dates=["26th August 1986"])
    assert found.value == date(1996, 12, 18) and found.source == "header"


def test_header_without_space_after_label_as_pypdf_extracts_it():
    found = extract_judgment_date(
        "RESPONDENT: UNION OF INDIA DATE OF JUDGMENT25/01/1978 BENCH:"
    )
    assert found.value == date(1978, 1, 25) and found.source == "header"


@pytest.mark.parametrize(
    "tail, expected",
    [
        (
            "(Chandramauli Kr. Prasad) .....J. (Pinaki Chandra Ghose) New Delhi; July 2, 2014",
            date(2014, 7, 2),
        ),
        ("J. (Aniruddha Bose) New Delhi. December 02, 2020.", date(2020, 12, 2)),
        ("(Dipak Misra) New Delhi; February 27, 2012 83", date(2012, 2, 27)),
        ("...J. NEW DELHI, 18th December, 1996", date(1996, 12, 18)),
    ],
)
def test_signature_block_date_for_new_format_judgments(tail, expected):
    text = (
        "REPORTABLE IN THE SUPREME COURT OF INDIA ... the FIR dated 1st July, 2007 ... "
        + tail
    )
    found = extract_judgment_date(text, ner_dates=["1st July, 2007"])
    assert found.value == expected and found.source == "signature"


def test_last_signature_wins_over_a_quoted_earlier_new_delhi_date():
    text = "as held earlier (New Delhi, March 3, 2001) ... body ... J. New Delhi; July 2, 2014"
    assert extract_judgment_date(text).value == date(2014, 7, 2)


def test_decided_on_label():
    found = extract_judgment_date(
        "Writ Petition No. 68 of 2008. Decided on: 12.11.2013. Coram:"
    )
    assert found.value == date(2013, 11, 12) and found.source == "decided_on"


def test_falls_back_to_the_first_parseable_ner_date():
    found = extract_judgment_date(
        "No date labels here.", ner_dates=["not a date", "5 March 1999"]
    )
    assert found.value == date(1999, 3, 5) and found.source == "ner_first_date"


def test_returns_none_when_nothing_is_parseable():
    assert extract_judgment_date("No dates at all.", ner_dates=[]) is None


def test_rejects_implausible_years():
    assert extract_judgment_date("DATE OF JUDGMENT: 18/12/1896") is None
    assert extract_judgment_date("DATE OF JUDGMENT: 18/12/2999") is None
