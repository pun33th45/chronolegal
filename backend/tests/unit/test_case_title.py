"""Case-title detection for uploaded judgments (pure text, no I/O)."""

from app.services.ai.document_processor import DocumentProcessor

detect = DocumentProcessor._detect_case_title

JUDIS_HEADER = """http://JUDIS.NIC.IN SUPREME COURT OF INDIA Page 1 of 23
PETITIONER:
SHRI D.K. BASU,ASHOK K. JOHRI
        Vs.
RESPONDENT:
STATE OF WEST BENGAL,STATE OF U.P.
DATE OF JUDGMENT:       18/12/1996
BENCH:
KULDIP SINGH, A.S. ANAND
JUDGMENT:
The judgment of the Court was delivered by ...
"""


def test_official_judis_header_gives_conventional_title():
    assert detect(JUDIS_HEADER) == "D.K. Basu v. State of West Bengal"


def test_judis_header_with_other_line_spacing():
    text = JUDIS_HEADER.replace("        Vs.", "Vs. ").replace("PETITIONER:\n", "PETITIONER: \n")
    assert detect(text) == "D.K. Basu v. State of West Bengal"


def test_honorifics_and_firms_are_cleaned():
    text = "PETITIONER:\nM/S. MINERVA MILLS LTD. & ORS.\nVs.\nRESPONDENT:\nUNION OF INDIA & ORS.\nDATE OF JUDGMENT: 31/07/1980\n"
    assert detect(text) == "Minerva Mills Ltd. & Ors. v. Union of India & Ors."


def test_single_line_title_still_detected():
    assert detect("Vishaka v. State of Rajasthan\n\nIN THE SUPREME COURT OF INDIA") == "Vishaka v. State of Rajasthan"


def test_no_title_returns_none():
    assert detect("Some notes about a case\nwith no parties listed\n") is None
