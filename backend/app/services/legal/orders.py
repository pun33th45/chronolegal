"""Who ordered an amount? Operative orders vs orders a judgment only recounts.

Why (docs/research/PHASE_2B_ORDER_ATTRIBUTION.md): a judgment often describes
orders made elsewhere. D.K. Basu v. State of West Bengal recounts that in an
earlier matter "the Union of India/Directorate of Enforcement was also
directed to pay sum of Rs. 2 lacs to the widow of the deceased". Live, the
answer presented that as D.K. Basu's own order, and the verifier accepted it:
the passage does belong to D.K. Basu, so its case name and date matched.
A passage of judgment X stating an amount does not show that X ordered it.

This module labels every amount in a passage with one of:

  OWN_ORDER    an operative direction of this judgment ("we direct …",
               "the State must pay …", "is directed to pay …")
  RECOUNTED    an order described from an earlier case or an earlier stage
               ("was also directed to pay", "were convicted and sentenced to
               … fine", a case citation in the sentence)
  OTHER_COURT  an order of another court described here (High Court, trial
               court, a foreign court, "their Lordships")
  REQUESTED    asked for, claimed or demanded ("prayed for", "demand of")
  NOT_ORDERED  mentioned without being ordered here ("already paid", "in
               addition to the sum of …")
  UNCLEAR      money wording, but who ordered it cannot be told

and does the same for money-order sentences without an amount ("the Supreme
Court awarded damages …"). The rules are deterministic and conservative:
only explicit operative wording counts as the judgment's own order; anything
else is not evidence that this judgment ordered the payment.

Rules are checked in a fixed order, so that a sentence with several cues
gets a predictable label:
  1. the amount's own clause: requested / not ordered (an amount can sit in
     an operative sentence without being ordered: "a further sum of
     Rs. 30,000 in addition to the sum of Rs. 5,000 already paid by it");
  2. narrated past orders ("was/were directed", "had ordered", "were
     convicted … sentenced") → RECOUNTED, or OTHER_COURT if a court other
     than this one is named;
  3. operative wording of this court → OWN_ORDER;
  4. another court named → OTHER_COURT;
  5. a case citation or "In re …" in the sentence → RECOUNTED;
  6. money-order wording → UNCLEAR; otherwise NOT_ORDERED.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

OWN_ORDER = "own_order"
RECOUNTED = "recounted_order"
OTHER_COURT = "other_court_order"
REQUESTED = "requested"
NOT_ORDERED = "not_ordered"
UNCLEAR = "unclear"

DESCRIPTIONS = {
    OWN_ORDER: "ordered by this judgment",
    RECOUNTED: "an order described from an earlier case or proceeding, not this judgment's order",
    OTHER_COURT: "an order of another court described in this passage, not this judgment's order",
    REQUESTED: "asked for, claimed or demanded, not an order",
    NOT_ORDERED: "mentioned (for example already paid or referred to), not ordered by this judgment",
    UNCLEAR: "who ordered this amount cannot be told from the passage",
}

# ─── Amounts ─────────────────────────────────────────────────────────────────

_UNITS = {
    "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9,
    "ten": 10, "eleven": 11, "twelve": 12, "thirteen": 13, "fourteen": 14, "fifteen": 15, "sixteen": 16,
    "seventeen": 17, "eighteen": 18, "nineteen": 19, "twenty": 20, "thirty": 30, "forty": 40, "fifty": 50,
    "sixty": 60, "seventy": 70, "eighty": 80, "ninety": 90,
}
_SCALES = {"hundred": 100, "thousand": 1_000, "lakh": 100_000, "lakhs": 100_000, "lac": 100_000,
           "lacs": 100_000, "crore": 10_000_000, "crores": 10_000_000}
_WORD = r"(?:" + "|".join(sorted(list(_UNITS) + list(_SCALES), key=len, reverse=True)) + r")"
_NUM = r"\d[\d,]*(?:\.\d+)?"
_SCALE_AFTER = r"(?:\s*(?:lakhs?|lacs?|crores?|thousand))?"
_SLASH = r"(?:\s*/\s*-)?"

# Spaces and any hyphen or dash: model output writes "thirty‑thousand" with a
# non-breaking hyphen (U+2011).
_JOIN = r"[\s\-‐-―]+"

# "Rs. 30,000", "Rs.. 50,000/-", "Rs 2 lacs", "₹30,000", "Rupees eight lacs",
# "Rupees thirty- thousand", "5 lakhs", "10,000 rupees". Number words only
# after a currency word: "a population of three lacs" is not money.
AMOUNT_RE = re.compile(
    rf"(?:\bRs\.{{0,2}}|₹|\bRupees\b)\s*(?:{_NUM}{_SLASH}{_SCALE_AFTER}"
    rf"|{_WORD}\b(?:{_JOIN}(?:and{_JOIN})?{_WORD}\b)*)"
    rf"|\b{_NUM}\s*{_SLASH}\s*(?:rupees|lakhs?|lacs?|crores?)\b",
    re.I,
)
# "Rs. 30,000 (Rupees thirty-thousand)": the bracket restates the same amount.
_RESTATEMENT = re.compile(r"^\s*\(\s*$")


def amount_value(text: str) -> int | None:
    """Rupee value of an amount as written, or None if it cannot be read.
    "Rs. 2 lacs" → 200000, "Rupees thirty- thousand" → 30000."""
    t = text.lower().replace("₹", " ")
    t = re.sub(r"\brs\b\.{0,2}|\brupees\b|/\s*-", " ", t)
    num = re.search(_NUM, t)
    if num:
        try:
            value = float(num.group(0).replace(",", ""))
        except ValueError:
            return None
        rest = t[num.end():]
        scale = re.match(r"\s*(lakhs?|lacs?|crores?|thousand)\b", rest)
        return int(round(value * (_SCALES[scale.group(1)] if scale else 1)))
    total = current = 0
    seen = False
    for w in re.findall(r"[a-z]+", t):
        if w in _UNITS:
            current += _UNITS[w]
            seen = True
        elif w == "hundred":
            current = (current or 1) * 100
            seen = True
        elif w in _SCALES:
            total += (current or 1) * _SCALES[w]
            current = 0
            seen = True
    return total + current if seen else None


def find_amounts(text: str) -> list[re.Match[str]]:
    return list(AMOUNT_RE.finditer(text or ""))


# ─── Sentences ───────────────────────────────────────────────────────────────

_ABBREV = {
    "rs", "no", "nos", "v", "vs", "ors", "anr", "co", "ltd", "art", "arts", "sec", "secs", "s", "ss", "dr", "mr",
    "mrs", "ms", "smt", "shri", "sri", "supp", "cri", "crl", "lj", "scc", "scr", "air", "para", "paras", "cl",
    "i.e", "e.g", "viz", "hon'ble", "honble", "j", "jj", "cj", "ipc", "crpc", "p", "pp", "u",
}
_BOUNDARY = re.compile(r"[.?!][\"”']?\s+(?=[\"“(]?[A-Z])")
_SENTENCE_CAP = 320  # OCR text often lacks sentence breaks for a long stretch


def _is_boundary(text: str, m: re.Match[str]) -> bool:
    word = re.search(r"([\w.'’]+)$", text[: m.start()])
    if not word:
        return True
    w = word.group(1).lower().rstrip(".")
    return not (w in _ABBREV or len(w) == 1)


def sentence_bounds(text: str, start: int, end: int) -> tuple[int, int]:
    """Start and end of the sentence around text[start:end] (capped length)."""
    s, e = max(0, start - _SENTENCE_CAP), min(len(text), end + _SENTENCE_CAP)
    for m in _BOUNDARY.finditer(text, s, start):
        if _is_boundary(text, m):
            s = m.end()
    for m in _BOUNDARY.finditer(text, end, e):
        if _is_boundary(text, m):
            e = m.start() + 1
            break
    return s, e


# ─── Cues ────────────────────────────────────────────────────────────────────

_REQUEST = re.compile(
    r"\b(?:pray(?:s|ed|er|ing)?|asks?\s+for|asked\s+for|claim(?:s|ed|ing)?|sought|seeks?|demand(?:s|ed)?|"
    r"seeking|compensation\s+claimed)\b", re.I)
_PAID_AFTER = re.compile(r"^\W*(?:\([^)]{0,40}\)\W*)?(?:already\s+paid|(?:has|had)\s+(?:already\s+)?been\s+paid|"
                         r"paid\s+(?:by|to|earlier)|deposited)", re.I)
_REF_BEFORE = re.compile(r"(?:in\s+addition\s+to|besides|apart\s+from|over\s+and\s+above|already\s+paid)"
                         r"(?:\s+the)?(?:\s+(?:sum|amount))?(?:\s+of)?\s*$", re.I)
_NARRATED = re.compile(
    r"\b(?:was|were|had\s+been|has\s+been)\s+(?:also\s+|further\s+|then\s+)?(?:directed|ordered|awarded|"
    r"required|asked|sentenced|fined|granted|made\s+liable)\b"
    r"|\bhad\s+(?:also\s+)?(?:directed|ordered|awarded|granted|imposed)\b"
    r"|\bwere\s+(?:convicted|sentenced)\b"
    # Phase 2b follow-up: an order that was issued / made (past or passive).
    r"|\b(?:order|direction|award)s?\s+(?:\S+\s+){0,6}?(?:was|were|had\s+been|has\s+been)\s+(?:also\s+)?"
    r"(?:issued|made|passed)\b"
    r"|\b(?:had\s+)?(?:issued|made|passed)\s+(?:an?\s+|the\s+)?(?:order|direction|award)s?\b",
    re.I,
)
_OWN = re.compile(
    r"\bwe\s+(?:would\s+)?(?:hereby\s+|therefore\s+|accordingly\s+|also\s+)?(?:direct|order|award|grant|impose|"
    r"quantify|assess|fix)\b"
    r"|\b(?:this\s+court|the\s+court)\s+(?:hereby\s+)?(?:directs|orders|awards)\b"
    r"|\b(?:must|shall|will)\s+(?:\w+\s+){0,2}?pay\b"
    r"|\b(?:is|are|stands?)\s+(?:hereby\s+)?(?:directed|ordered)\s+to\s+pay\b"
    r"|\bshall\s+be\s+paid\b"
    # Phase 2b follow-up: issuing / making an order, in this court's present
    # operative voice only ("we make an order …", "this Court hereby issues a
    # direction …"); past or passive forms are narration (_NARRATED).
    r"|\bwe\s+(?:hereby\s+|accordingly\s+|therefore\s+|also\s+)?(?:issue|make|pass)\s+(?:an?\s+|the\s+following\s+)?"
    r"(?:order|direction)s?\b"
    r"|\b(?:this\s+court|the\s+court)\s+(?:hereby\s+)?(?:issues|makes|passes)\s+(?:an?\s+|the\s+following\s+)?"
    r"(?:order|direction)s?\b",
    re.I,
)
_OTHER_COURT = re.compile(
    r"\b(?:High\s+Court|trial\s+court|Sessions?\s+(?:Court|Judge)|(?:Chief\s+)?(?:Judicial\s+)?Magistrate|"
    r"Tribunal|District\s+(?:Court|Judge)|lower\s+courts?|Court\s+of\s+Appeal|Privy\s+Council|House\s+of\s+Lords|"
    r"their\s+Lordships|courts?\s+(?:of|in)\s+[A-Z][a-z]+|Commission)\b",
    re.I,
)
_CASE_REF = re.compile(
    r"\bIn\s+re\b|\b[A-Z][\w.&'-]+(?:\s+[\w.&'-]+){0,6}\s+(?:v\.?|vs\.?|versus)\s+[A-Z]"
    r"|[\[(]\s*\d{4}\s*[\])]|\b(?:SCC|SCR|AIR|Cri\.?\s*LJ|Scale)\b|\bin\s+the\s+case\s+of\b|\bthis\s+Court\s+in\b",
)
_MONEY_ORDER = re.compile(
    r"\b(?:pay|pays|paid|payment|payable|compensat\w*|damages|fine[sd]?|costs|award\w*|ex[\s-]?gratia|"
    r"directed\s+to\s+pay|sum\s+of)\b", re.I)


def _kind_from_sentence(sentence: str) -> str:
    narrated = _NARRATED.search(sentence)
    other = _OTHER_COURT.search(sentence)
    if narrated:
        return OTHER_COURT if other else RECOUNTED
    if _OWN.search(sentence):
        return OWN_ORDER
    if other:
        return OTHER_COURT
    if _CASE_REF.search(sentence):
        return RECOUNTED
    return UNCLEAR if _MONEY_ORDER.search(sentence) else NOT_ORDERED


@dataclass(frozen=True)
class AmountMention:
    text: str
    value: int | None
    kind: str
    start: int
    end: int

    @property
    def description(self) -> str:
        return DESCRIPTIONS[self.kind]


def classify_amounts(text: str) -> list[AmountMention]:
    """Every amount in the passage with what the passage says about it."""
    text = text or ""
    found = find_amounts(text)
    # An amount restated in brackets ("Rs. 5,000 (Rupees five thousand)") is
    # one amount: it gets the same kind, and the words after the bracket
    # ("already paid") belong to it.
    groups: list[list[re.Match[str]]] = []
    for k, m in enumerate(found):
        if k and _RESTATEMENT.match(text[found[k - 1].end():m.start()]):
            groups[-1].append(m)
        else:
            groups.append([m])
    tails = []
    for g in groups:
        close = text.find(")", g[-1].end())
        tails.append(close + 1 if len(g) > 1 and close != -1 and close - g[-1].end() < 15 else g[-1].end())
    out = []
    for k, g in enumerate(groups):
        m = g[0]
        s, e = sentence_bounds(text, m.start(), m.end())
        prev_end = max(s, tails[k - 1]) if k else s
        next_start = min(e, groups[k + 1][0].start()) if k + 1 < len(groups) else e
        before, after = text[prev_end:m.start()], text[tails[k]:min(max(next_start, tails[k]), tails[k] + 80)]
        if _REQUEST.search(before[-60:]) or _REQUEST.search(after[:40]):
            kind = REQUESTED
        elif _PAID_AFTER.search(after) or _REF_BEFORE.search(before):
            kind = NOT_ORDERED
        else:
            kind = _kind_from_sentence(text[s:e])
        for x in g:
            out.append(AmountMention(" ".join(x.group(0).split()), amount_value(x.group(0)), kind, x.start(), x.end()))
    return out


def order_statements(text: str) -> list[tuple[str, str]]:
    """Sentences about paying money or awarding compensation, with their
    kind (for claims that name no amount: "D.K. Basu awarded damages")."""
    text = text or ""
    out, seen = [], set()
    for m in _MONEY_ORDER.finditer(text):
        s, e = sentence_bounds(text, m.start(), m.end())
        if (s, e) in seen:
            continue
        seen.add((s, e))
        sentence = text[s:e]
        out.append((sentence, _kind_from_sentence(sentence)))
    return out


def header_line(text: str) -> str | None:
    """One line for a document header telling the model, for each amount in
    the passage, whether this judgment ordered it (None if no amount)."""
    mentions = classify_amounts(text)
    if not mentions:
        return None
    parts, seen = [], set()
    for m in mentions:
        if (m.text, m.kind) in seen:
            continue
        seen.add((m.text, m.kind))
        parts.append(f"{m.text}: {m.description}")
    return "Amounts in this passage: " + "; ".join(parts)


# ─── Claims ──────────────────────────────────────────────────────────────────

_QUOTED = re.compile(r"“[^”]*”|\"[^\"]*\"")
_ORDER_NOUN = r"(?:an?\s+|the\s+)?(?:order|direction|award)s?\b"
_ASSERT = re.compile(
    r"\b(?:ordered|directed|awarded|granted|imposed|required)\b|\b(?:must|shall|to)\s+pay\b"
    # Phase 2b follow-up: "issued" / "made" count only with an order as their
    # object ("issued an order for payment", "an order … was made"), never
    # alone ("issued notice"). Whether the judgment itself made the order is
    # then checked against its passages' operative wording (_order_check).
    rf"|\bissued\s+{_ORDER_NOUN}|\bmade\s+{_ORDER_NOUN}"
    r"|\b(?:order|direction|award)s?\b[^;]{0,60}?\b(?:was|were|been)\s+(?:issued|made)\b",
    re.I,
)
# A negated order verb in its base form ("did not order", "didn't direct"):
# not an assertion itself, but it negates "to pay" in the same clause and
# governs the amounts that follow it.
_NEGATED_BASE = re.compile(
    r"\b(?:did|does|do|could|would|should|will|shall)\s*(?:not|n['’]t)\s+(?:order|direct|award|grant|impose|require)\b"
    r"|\bcannot\s+(?:order|direct|award|grant|impose|require)\b",
    re.I,
)
_NEGATED_GOVERNS = re.compile(rf"(?:{_NEGATED_BASE.pattern})[^,;]{{0,80}}$", re.I)
# Negation that governs the order verb itself: "did not order", "was not
# awarded", "never directed", "no order … was made", "refused to pay". A
# "not" elsewhere in the claim ("did not accept the objection and ordered …")
# does not negate the order.
_NEGATED = re.compile(
    r"(?:\b(?:did|does|do|was|were|is|are|has|have|had|could|would|should|will|shall)\s*(?:not|n['’]t)|\bcannot"
    r"|\bnever|\bnot)\s+(?:been\s+|be\s+)?(?:also\s+|ever\s+)?$"
    r"|\bno\s+(?:\w+\s+){0,4}(?:was|were|has\s+been|had\s+been|is|are)\s+(?:ever\s+)?$"
    r"|\bno\s+$"
    r"|\b(?:declined|refused|omitted|failed|unwilling)\s+$",
    re.I,
)
# "compensation can / must be awarded" states the law, not an order.
_MODAL_BE = re.compile(r"\b(?:can|could|may|might|would|should|will|must|shall)\s+(?:also\s+|not\s+)?be\s+$", re.I)
_MONEY_OBJECT = re.compile(
    r"\b(?:pay|paid|payment|compensat\w*|damages|fine[sd]?|costs|sum|amount|ex[\s-]?gratia)\b|\bRs\b|₹|\brupees\b",
    re.I)
_RECOUNT_FRAME = re.compile(
    r"\b(?:refer\w*|recount\w*|recall\w*|not(?:ed|es|ing)|cit(?:ed|es|ing)|reli\w*|relied|discuss\w*|mention\w*|"
    r"describ\w*|quot\w*|earlier|previous(?:ly)?|prior|another\s+case|other\s+case|In\s+re|according\s+to)\b"
    r"|\b(?:High\s+Court|trial\s+court|Sessions?\s+Court|Magistrate|Tribunal|Privy\s+Council|Court\s+of\s+Appeal)\b",
    re.I,
)


@dataclass(frozen=True)
class OrderClaim:
    amounts: tuple[int, ...]   # values the claim presents as ordered (may be empty)
    amount_texts: tuple[str, ...]
    recount_framed: bool       # the claim itself says the order was recounted / another court's


def order_claim(claim: str) -> OrderClaim | None:
    """If the claim asserts that a court ordered a payment or award, what it
    asserts. Quoted text is ignored ("The Court stated: '… was directed to
    pay …'" reports a statement, not an order). Amounts the claim itself
    presents as paid, requested or a reference point are not treated as
    asserted orders. A negated order ("did not order Rs. 5,000", "never
    directed payment") is not an asserted order: negative statements are
    left to the verifier's negative-statement rule. None if the claim
    asserts no order."""
    plain = _QUOTED.sub(" ", claim or "")
    def negated(m: re.Match[str]) -> bool:
        before = plain[: m.start()]
        # "to pay" after "did not order the State" is negated too, unless an
        # affirmative order verb comes in between ("did not order X but directed
        # the State to pay Y").
        governed = _NEGATED_GOVERNS.search(before[-120:])
        if governed and not _ASSERT.search(before[-120:][governed.start():]):
            return True
        return bool(_NEGATED.search(before[-60:]))

    verbs = [
        (m, negated(m))
        for m in _ASSERT.finditer(plain)
        if not _MODAL_BE.search(plain[: m.start()][-30:])
        and _MONEY_OBJECT.search(plain[max(0, m.start() - 60): m.end() + 100])
    ]
    if not any(not neg for _, neg in verbs):
        return None
    # Negated base-form verbs ("did not order Rs. 5,000") govern the amounts after them.
    verbs = sorted(verbs + [(m, True) for m in _NEGATED_BASE.finditer(plain)], key=lambda v: v[0].start())
    def governed_by_negation(a: AmountMention) -> bool:
        # The order verb an amount belongs to: the nearest one before it,
        # else the nearest one after it.
        before = [v for v in verbs if v[0].start() < a.start]
        verb = before[-1] if before else min(verbs, key=lambda v: v[0].start() - a.start)
        return verb[1]

    mentions = [
        a for a in classify_amounts(plain)
        if a.kind not in (REQUESTED, NOT_ORDERED) and not governed_by_negation(a)
    ]
    return OrderClaim(
        amounts=tuple(a.value for a in mentions if a.value is not None),
        amount_texts=tuple(a.text for a in mentions),
        recount_framed=bool(_RECOUNT_FRAME.search(plain)),
    )


def names_other_case(claim: str) -> bool:
    """The claim names a case by citation form ("X v. Y", "In re X")."""
    return bool(re.search(r"\bIn\s+re\b|\b(?:v\.?|vs\.?|versus)\s+[A-Z]", _QUOTED.sub(" ", claim or "")))
