"""
Timeline extraction via map-reduce:
  Map  — extract events from each ~8 k-char chunk in parallel
  Merge — combine all event lists
  Dedupe — drop near-duplicate (date, event) pairs using token overlap
  Sort  — chronological order by the parsed date (see _chronological)

The old truncate-to-10k approach missed events in long judgments.
"""

import asyncio
import re
from datetime import date

from loguru import logger
from pydantic import BaseModel, model_validator

from app.core.config import settings
from app.core.exceptions import AppException, LLMError, LLMRateLimitedError
from app.models.case import LegalCase
from app.schemas.case import TimelineEvent
from app.services.ai.json_parser import parse_llm_json
from app.services.ai.llm_provider import generate_text
from app.services.ai.prompt_templates import TIMELINE_EXTRACTION
from app.services.temporal.temporal_expressions import find_temporal_expressions, interval

_CHUNK_CHARS = 8_000
_OVERLAP_CHARS = 500


class _TimelineList(BaseModel):
    """Wraps a bare JSON array so parse_llm_json can validate it uniformly."""

    events: list[TimelineEvent] = []

    @model_validator(mode="before")
    @classmethod
    def _coerce_array(cls, data: object) -> object:
        if isinstance(data, list):
            return {"events": data}
        return data


def _tokenize(text: str) -> set[str]:
    return set(re.sub(r"[^\w\s]", "", text.lower()).split())


def _is_duplicate(
    event_a: TimelineEvent, event_b: TimelineEvent, threshold: float = 0.7
) -> bool:
    """True if two events have the same date and highly overlapping event descriptions.

    "Same date" is the same string, or two strings that read as the same day
    range: chunks extracted separately write one date as "10.5.74" and as
    "May 10, 1974", which otherwise showed the event twice.

    Those chunks also title the event differently ("Letter from
    Superintendent, Central Jail" / "Letter No. 1838 sent"), so for two events
    on the same single day the title and description words are compared too.
    A month or a year is not narrow enough for that second test."""
    a_iv, b_iv = _date_interval(event_a.date), _date_interval(event_b.date)
    if event_a.date.strip() != event_b.date.strip() and (a_iv is None or a_iv != b_iv):
        return False
    a_tok = _tokenize(event_a.event)
    b_tok = _tokenize(event_b.event)
    if not a_tok or not b_tok:
        return False
    overlap = len(a_tok & b_tok) / max(len(a_tok), len(b_tok))
    if overlap >= threshold:
        return True
    if a_iv is None or a_iv[0] != a_iv[1]:
        return False
    a_words, b_words = _content_words(event_a), _content_words(event_b)
    if len(a_words) < 3 or len(b_words) < 3:
        return False
    return len(a_words & b_words) / min(len(a_words), len(b_words)) >= _SAME_DAY_OVERLAP


_SAME_DAY_OVERLAP = 0.6
_IGNORED_WORDS = {
    "january", "february", "march", "april", "may", "june", "july", "august",
    "september", "october", "november", "december", "dated", "date",
    "that", "this", "with", "from", "were", "which", "been", "have", "their", "there",
    "into", "upon", "under", "after", "before", "also", "such", "shall", "would", "should",
}


def _content_words(event: TimelineEvent) -> set[str]:
    """Words of four or more letters in the title and description, without
    month names (the date is compared separately) or common function words."""
    text = f"{event.event} {event.description or ''}".lower()
    return {w for w in re.findall(r"[a-z]{4,}", text) if w not in _IGNORED_WORDS}


def _dedupe(events: list[TimelineEvent]) -> list[TimelineEvent]:
    unique: list[TimelineEvent] = []
    for candidate in events:
        if not any(_is_duplicate(candidate, kept) for kept in unique):
            unique.append(candidate)
    return unique


# Whole-field formats the prose parser does not read on its own (it finds
# dates inside sentences, where a bare "1982" or an ISO string is rarely an
# event date). They apply only when the field is exactly that value.
_ISO_DATE = re.compile(r"^\s*(\d{4})-(\d{2})(?:-(\d{2}))?\s*$")  # 1983-08-01, 1983-08
_BARE_YEAR = re.compile(r"^\s*((?:1[6-9]|20)\d\d)\s*$")  # 1982
# "14.10 82": a day.month date whose last separator is a space (seen in
# extracted output). Only the separator is repaired; nothing is inferred.
_SPACED_NUMERIC = re.compile(r"^\s*(\d{1,2})[./-](\d{1,2})\s+(\d{2}|\d{4})\s*$")


def _date_interval(raw: str) -> tuple[date, date] | None:
    """[earliest, latest] day an extracted date string can mean, or None.

    Reuses the temporal module's date reading (temporal_expressions) rather
    than a second parser: day-first numeric dates with two-digit years
    ("10.5.74"), written dates ("April 16, 1983", "3rd June 1968"), month
    and year precision ("July, 1986", "in 1979") and ranges. A month- or
    year-precision date is the whole month / year — never a guessed day."""
    text = (raw or "").strip()
    if not text:
        return None
    m = _ISO_DATE.match(text)
    if m:
        y, mo, d = m.groups()
        return interval("day", text) if d else interval("month", f"{y}-{mo}")
    m = _BARE_YEAR.match(text)
    if m:
        return interval("year", m.group(1))
    m = _SPACED_NUMERIC.match(text)
    if m:
        text = f"{m.group(1)}.{m.group(2)}.{m.group(3)}"
    for expr in find_temporal_expressions(text, include_relative=False):
        if expr.value_start is not None:
            return expr.value_start, expr.value_end or expr.value_start
    return None


def _chronological(events: list[TimelineEvent]) -> list[TimelineEvent]:
    """Events in date order; the original date strings are left as written.

    * Ordered by the earliest day each date can mean, then the latest (so on
      a shared start the more precise date comes first: "1 Jan 1982" before
      "1982"), then extraction order. An imprecise date is placed at the
      start of its month / year; it is not given a day it does not state.
    * Dates that cannot be read ("unknown", "the next day") follow all dated
      events, in the order they were extracted.
    The previous sort compared the raw strings, so "25.3.67" came after
    "10.5.74" and every written-out date after all numeric ones."""
    keyed = [(_date_interval(e.date), i, e) for i, e in enumerate(events)]
    dated = sorted((k for k in keyed if k[0] is not None), key=lambda k: (k[0][0], k[0][1], k[1]))
    undated = [k for k in keyed if k[0] is None]
    return [e for _, _, e in dated + undated]


_sleep = asyncio.sleep  # patched in tests


class TimelineBudgetExceeded(Exception):
    """The timeline's overall time budget ran out before this chunk finished."""


async def _extract_chunk(
    chunk: str, limiter: asyncio.Semaphore | None = None, deadline: float | None = None
) -> list[TimelineEvent] | Exception:
    """Run TIMELINE_EXTRACTION LLM call on one chunk. A failure is returned
    (not raised) so the other chunks still count; generate() decides.

    At most TIMELINE_MAX_CONCURRENCY chunks call the LLM at once (`limiter`).
    A 429 that carries the provider's suggested wait is retried up to
    TIMELINE_RATE_LIMIT_RETRIES times after that wait (capped at
    TIMELINE_RETRY_MAX_WAIT_SECONDS), outside the limiter so other chunks
    are not held up. A 429 without a suggested wait fails at once, as before.
    No call or retry wait starts after `deadline` (event-loop time); the chunk
    then counts as failed, so the timeline returns flagged as partial."""
    prompt = TIMELINE_EXTRACTION.format(text=chunk)
    limiter = limiter or asyncio.Semaphore(1)
    retries_left = max(0, settings.TIMELINE_RATE_LIMIT_RETRIES)
    loop = asyncio.get_running_loop()
    while True:
        try:
            async with limiter:
                if deadline is not None and loop.time() >= deadline:
                    logger.warning("Timeline chunk skipped: time budget exhausted")
                    return TimelineBudgetExceeded()
                raw = await generate_text(prompt)
                parsed = await parse_llm_json(raw, _TimelineList, generate_fn=generate_text)
            return [e for e in parsed.events if e.date and e.event]
        except LLMRateLimitedError as exc:
            if exc.retry_after is None or retries_left <= 0:
                logger.warning(f"Timeline chunk extraction failed: {exc}")
                return exc
            retries_left -= 1
            wait = min(exc.retry_after, settings.TIMELINE_RETRY_MAX_WAIT_SECONDS) + 0.25
            if deadline is not None and loop.time() + wait >= deadline:
                logger.warning(f"Timeline chunk extraction failed: {exc} (no time left to retry)")
                return exc
            logger.info(f"Timeline chunk rate-limited; retrying in {wait:.1f}s ({retries_left} retries left)")
            await _sleep(wait)
        except Exception as exc:
            logger.warning(f"Timeline chunk extraction failed: {exc}")
            return exc


class TimelineService:
    # Set by generate(): how many chunks were sent and how many failed, so the
    # endpoint can flag a partial timeline instead of presenting it as whole.
    total_chunks: int = 0
    failed_chunks: int = 0

    async def generate(self, case: LegalCase) -> list[TimelineEvent]:
        text = case.full_text or case.summary or ""
        if not text.strip():
            return []

        # Split text into overlapping chunks
        chunks: list[str] = []
        start = 0
        while start < len(text):
            end = start + _CHUNK_CHARS
            chunks.append(text[start:end])
            start = (
                end - _OVERLAP_CHARS
            )  # overlap to avoid missing cross-boundary events
            if start <= 0:
                break

        # Map: extract events from each chunk, at most
        # TIMELINE_MAX_CONCURRENCY LLM calls at a time (see _extract_chunk).
        limiter = asyncio.Semaphore(max(1, settings.TIMELINE_MAX_CONCURRENCY))
        deadline = asyncio.get_running_loop().time() + settings.TIMELINE_TOTAL_BUDGET_SECONDS
        chunk_results = await asyncio.gather(*[_extract_chunk(c, limiter, deadline) for c in chunks])

        # Merge. If every chunk failed (e.g. the provider's rate limit), that
        # is reported as an error — an empty list would read as "no events".
        failures = [r for r in chunk_results if isinstance(r, Exception)]
        self.total_chunks = len(chunk_results)
        self.failed_chunks = len(failures)
        if failures and len(failures) < len(chunk_results):
            logger.warning(
                f"Timeline is incomplete: {len(failures)} of {len(chunk_results)} chunks failed "
                f"(first error: {type(failures[0]).__name__})"
            )
        if failures and len(failures) == len(chunk_results):
            first = failures[0]
            raise first if isinstance(first, AppException) else LLMError("timeline extraction failed")
        all_events: list[TimelineEvent] = []
        for result in chunk_results:
            if not isinstance(result, Exception):
                all_events.extend(result)

        if not all_events:
            return []

        # Dedupe + sort by date (not by the date string — see _chronological)
        return _chronological(_dedupe(all_events))
