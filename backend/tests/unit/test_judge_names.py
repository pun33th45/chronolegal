import pytest

from app.services.ai.judge_names import clean_judge_name, normalize_judges


def test_dk_basu_two_judge_bench():
    # Exactly what the extractor stored for D.K. Basu v. State of West Bengal.
    assert normalize_judges(["Kuldip Singh", "A.S. Anand", "Dr. Anand, J."]) == ["Kuldip Singh", "A.S. Anand"]


@pytest.mark.parametrize(
    "raw, expected",
    [
        ("Dr. Anand, J.", "Anand"),
        ("Hon'ble Mr. Justice A. S. Anand", "A.S. Anand"),
        ("Justice Kuldip Singh, J.", "Kuldip Singh"),
        ("D.Y. Chandrachud, CJI", "D.Y. Chandrachud"),
        ("CJI D.Y. Chandrachud", "D.Y. Chandrachud"),
        ("M.N. Venkatachaliah (C.J.)", "M.N. Venkatachaliah"),
        ("S. B. Sinha JJ.", "S.B. Sinha"),
        ("KULDIP SINGH", "Kuldip Singh"),
        ("J. Chelameswar", "J. Chelameswar"),  # a leading "J." is an initial
        ("Ranjan Gogoi,", "Ranjan Gogoi"),
        ("J.", None),
        ("JJ.", None),
        ("", None),
        (None, None),
    ],
)
def test_clean_judge_name(raw, expected):
    assert clean_judge_name(raw) == expected


def test_full_given_name_beats_initial():
    assert normalize_judges(["K. Singh", "Kuldip Singh"]) == ["Kuldip Singh"]


def test_exact_and_designation_duplicates_collapse():
    assert normalize_judges(["Kuldip Singh", "Kuldip Singh, J.", "KULDIP SINGH"]) == ["Kuldip Singh"]


def test_same_surname_different_initials_stay_separate():
    assert normalize_judges(["A.K. Sikri", "S.K. Sikri"]) == ["A.K. Sikri", "S.K. Sikri"]
    assert normalize_judges(["A.S. Anand", "R. Anand"]) == ["A.S. Anand", "R. Anand"]


def test_ambiguous_surname_only_is_not_guessed():
    # Two Anands on the bench: a bare "Anand" could be either, so it is kept.
    assert normalize_judges(["A.S. Anand", "R. Anand", "Anand"]) == ["A.S. Anand", "R. Anand", "Anand"]


def test_surname_only_without_match_is_a_judge():
    assert normalize_judges(["Kuldip Singh", "Anand"]) == ["Kuldip Singh", "Anand"]


def test_surname_only_before_full_name_keeps_position():
    assert normalize_judges(["Punchhi", "Kuldip Singh", "M.M. Punchhi"]) == ["M.M. Punchhi", "Kuldip Singh"]


def test_different_surnames_are_never_merged():
    assert normalize_judges(["Dipak Misra", "Arun Mishra"]) == ["Dipak Misra", "Arun Mishra"]


@pytest.mark.parametrize("value", [None, [], ["", "J.", None]])
def test_empty_inputs(value):
    assert normalize_judges(value) == []


# ─── Indian Kanoon surname-first bench line ─────────────────────────────────

from app.services.ai.case_metadata import extract_bench  # noqa: E402
from app.services.ai.judge_names import parse_kanoon_bench  # noqa: E402


def test_kanoon_bench_header_is_parsed_surname_first():
    header = ("BENCH: CHANDRACHUD, Y.V. ((CJ)) BENCH: CHANDRACHUD, Y.V. ((CJ)) "
              "SEN, AMARENDRA NATH (J) MISRA RANGNATH CITATION: 1983 AIR 1086")
    assert extract_bench(header) == ["Y.V. Chandrachud", "Amarendra Nath Sen", "Rangnath Misra"]


def test_already_split_kanoon_fragments_are_repaired_on_read():
    # As stored for Rudul Sah v. State of Bihar before the fix.
    stored = ["Y.V. ((cj) Bench: Chandrachud", "Y.V. ((cj) Sen", "Amarendra Nath (j) Misra Rangnath"]
    assert normalize_judges(stored) == ["Y.V. Chandrachud", "Amarendra Nath Sen", "Rangnath Misra"]


def test_five_judge_kanoon_bench_with_surname_only_tail():
    stored = ["M.N. (j) Bench: Venkatachalliah", "M.N. (j) Sharma", "L.M. (cj) Verma",
              "Jagdish Saran (j) Reddy", "K. Jayachandra (j) Agrawal"]
    assert normalize_judges(stored) == [
        "M.N. Venkatachalliah", "L.M. Sharma", "Jagdish Saran Verma", "K. Jayachandra Reddy", "Agrawal"]


def test_kanoon_parse_is_idempotent_and_leaves_normal_lists_alone():
    once = parse_kanoon_bench("SEN, AMARENDRA NATH (J) MISRA RANGNATH")
    assert normalize_judges(once) == once == ["Amarendra Nath Sen", "Rangnath Misra"]
    assert normalize_judges(["Kuldip Singh, J.", "Dr. A.S. Anand"]) == ["Kuldip Singh", "A.S. Anand"]
