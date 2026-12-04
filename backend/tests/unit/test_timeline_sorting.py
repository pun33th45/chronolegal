"""Timeline events are ordered by date, not by the date string.

Regression (browser QA, 2026-12-03): the Rudul Sah timeline was sorted
lexicographically, so "10.5.74" came before "25.3.67" and every written-out
date ("April 16, 1983") after all numeric ones. The date strings come from
the LLM in mixed formats and are shown exactly as extracted.
"""

import json
from datetime import date
from types import SimpleNamespace

import pytest

from app.schemas.case import TimelineEvent
from app.services.ai import timeline_service
from app.services.ai.timeline_service import _chronological, _date_interval


def ev(d: str, name: str | None = None) -> TimelineEvent:
    return TimelineEvent(date=d, event=name or f"event on {d}", description=None)


@pytest.mark.parametrize(
    "raw, expected",
    [
        ("10.5.74", (date(1974, 5, 10), date(1974, 5, 10))),
        ("25.3.67", (date(1967, 3, 25), date(1967, 3, 25))),
        ("16.10.82", (date(1982, 10, 16), date(1982, 10, 16))),
        ("14.10 82", (date(1982, 10, 14), date(1982, 10, 14))),  # separator typo in extracted output
        ("April 16, 1983", (date(1983, 4, 16), date(1983, 4, 16))),
        ("3rd June 1968", (date(1968, 6, 3), date(1968, 6, 3))),
        ("1983-08-01", (date(1983, 8, 1), date(1983, 8, 1))),
        # Partial dates cover their whole period: no day or month is invented.
        ("1983-08", (date(1983, 8, 1), date(1983, 8, 31))),
        ("July, 1986", (date(1986, 7, 1), date(1986, 7, 31))),
        ("1982", (date(1982, 1, 1), date(1982, 12, 31))),
        ("in 1979", (date(1979, 1, 1), date(1979, 12, 31))),
    ],
)
def test_reads_mixed_date_formats(raw, expected):
    assert _date_interval(raw) == expected


@pytest.mark.parametrize(
    "raw", ["", "   ", "unknown", "Date not specified", "the next day", "thereafter", "1983-13-45", "31.2.83", "99"]
)
def test_unreadable_or_impossible_dates_are_none(raw):
    assert _date_interval(raw) is None


def test_rudul_sah_dates_are_in_chronological_order():
    # The order the old string sort produced in the browser.
    raw = ["10.5.74", "14.10 82", "16.10.82", "18.2.77", "21.2.77", "25.3.67", "30.8.68", "April 16, 1983"]
    got = [e.date for e in _chronological([ev(d) for d in raw])]
    assert got == ["25.3.67", "30.8.68", "10.5.74", "18.2.77", "21.2.77", "14.10 82", "16.10.82", "April 16, 1983"]


def test_original_date_strings_are_kept_for_display():
    events = [ev("April 16, 1983"), ev("25.3.67")]
    out = _chronological(events)
    assert [e.date for e in out] == ["25.3.67", "April 16, 1983"]
    assert out[0] is events[1] and out[1] is events[0]  # same objects, nothing rewritten


def test_partial_dates_sit_at_the_start_of_their_period_after_a_precise_date_sharing_it():
    out = _chronological([ev("1982", "year"), ev("1983-01-05", "jan 83"), ev("1982-01-01", "new year 82"), ev("March 1982", "march")])
    assert [e.event for e in out] == ["new year 82", "year", "march", "jan 83"]


def test_undated_events_follow_dated_ones_in_extraction_order():
    out = _chronological([ev("unknown", "u1"), ev("16.10.82", "release"), ev("", "u2"), ev("25.3.67", "received"), ev("the next day", "u3")])
    assert [e.event for e in out] == ["received", "release", "u1", "u2", "u3"]


def test_equal_dates_keep_extraction_order():
    out = _chronological([ev("16.10.82", "b"), ev("1982-10-16", "a"), ev("October 16, 1982", "c")])
    assert [e.event for e in out] == ["b", "a", "c"]


def test_order_is_deterministic():
    events = [ev(d, str(i)) for i, d in enumerate(["1982", "x", "25.3.67", "March 1982", "", "1982-01-01"])]
    first = [e.event for e in _chronological(events)]
    assert all([e.event for e in _chronological(events)] == first for _ in range(5))


async def test_generate_returns_events_in_date_order(monkeypatch):
    """End to end through TimelineService.generate with a stubbed LLM."""
    payload = json.dumps([
        {"date": "April 16, 1983", "event": "Affidavit filed by the Jailor", "description": None},
        {"date": "10.5.74", "event": "Letter from the Superintendent", "description": None},
        {"date": "unknown", "event": "Undated note", "description": None},
        {"date": "25.3.67", "event": "Petitioner received from Hazaribagh Central Jail", "description": None},
    ])

    async def fake_generate(prompt, *a, **k):
        return payload

    monkeypatch.setattr(timeline_service, "generate_text", fake_generate)
    events = await timeline_service.TimelineService().generate(SimpleNamespace(full_text="short judgment", summary=None))
    assert [e.date for e in events] == ["25.3.67", "10.5.74", "April 16, 1983", "unknown"]


# --- duplicates written with different date formats ---------------------------
# Browser QA, 2026-12-04: the Rudul Sah timeline showed "Letter No. 1838" under
# both "10.5.74" and "May 10, 1974", and "Civil Surgeon report" under both
# "18.2.77" and "February 18, 1977": separate chunks wrote one date two ways.

@pytest.mark.parametrize("a, b", [
    (ev("10.5.74", "Letter No. 1838"), ev("May 10, 1974", "Letter No. 1838 dated")),
    (ev("18.2.77", "Civil Surgeon report"), ev("February 18, 1977", "Civil Surgeon report")),
    (ev("16.10.82", "Release from jail (confirmation)"), ev("October 16, 1982", "Release from jail")),
])
def test_same_day_in_two_formats_is_one_event(a, b):
    assert timeline_service._dedupe([a, b]) == [a]


@pytest.mark.parametrize("a, b", [
    # same day, different events
    (ev("14.10 82", "Letter No. 11637"), ev("October 14, 1982", "Law Department directive")),
    # same event words, different days
    (ev("22.11.82", "Petition listed"), ev("March 31, 1983", "Petition listed")),
    # a year is not the same date as a day inside it
    (ev("1982", "Release from jail"), ev("16.10.82", "Release from jail")),
    # unreadable dates are only equal as identical strings
    (ev("unknown", "Order passed"), ev("not stated", "Order passed")),
])
def test_different_dates_or_events_are_kept(a, b):
    assert timeline_service._dedupe([a, b]) == [a, b]


def evd(d: str, name: str, description: str) -> TimelineEvent:
    return TimelineEvent(date=d, event=name, description=description)


# Pairs observed in the browser on 2026-12-04, after the date-format fix:
# the two chunks gave the same event different titles.
@pytest.mark.parametrize("a, b", [
    (evd("10.5.74", "Letter from Superintendent, Central Jail",
         "Letter No. 1838 dated 10 May 1974 was sent to the Law Department regarding the petitioner's unsound mind."),
     evd("May 10, 1974", "Letter No. 1838 sent",
         "The letter dated May 10, 1974 was sent to the Law Department by the Superintendent of the Central Jail, Muzaffarpur.")),
    (evd("21.2.77", "Communication to Law Department",
         "The report was communicated to the Law Department on 21 February 1977."),
     evd("February 21, 1977", "Report communicated",
         "The information from the Civil Surgeon was communicated to the Law Department on February 21, 1977.")),
])
def test_same_day_event_titled_differently_is_one_event(a, b):
    assert timeline_service._dedupe([a, b]) == [a]


@pytest.mark.parametrize("a, b", [
    # two different things on the same day
    (evd("1.8.83", "Judgment delivered", "The Supreme Court delivered its judgment in the writ petition."),
     evd("August 1, 1983", "Compensation ordered", "The Court directed the State to pay the petitioner Rs. 30,000.")),
    # similar wording, but a year is not one day: only the title test applies
    (evd("1982", "Letter sent", "A letter was sent to the Law Department about the petitioner."),
     evd("1982", "Report sent", "A report was sent to the Law Department about the petitioner.")),
    # descriptions too short to compare
    (evd("16.10.82", "Release", ""), evd("October 16, 1982", "Order", "")),
])
def test_same_day_but_different_events_are_kept(a, b):
    assert timeline_service._dedupe([a, b]) == [a, b]
