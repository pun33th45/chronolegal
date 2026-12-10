"""Claim-level evidence verification.

For each factual claim of a generated answer:

1. **Candidate evidence.** Every retrieved passage is cut into windows of
   1–3 consecutive sentences. Windows are pre-ranked lexically (content-word
   coverage + key-fact coverage); the best windows overall and the best
   window of each passage the claim cites are kept.
2. **Semantic check.** An NLI cross-encoder scores whether each candidate
   window *entails* the claim (P(entailment), P(contradiction)). A citation
   being present is not evidence by itself: the cited passage must entail
   the claim to count as support.
3. **Key facts.** Dates, numbers, statutory provisions and proper names in
   the claim must appear in the supporting passage. A date in the passage
   supports the claim's date only if it lies within it ("16 Oct 1982"
   supports "in 1982"; "1982" does not support "16 Oct 1982").
4. **Status.**
     SUPPORTED            entailment >= 0.5 and every key fact present
     PARTIALLY_SUPPORTED  entailed but a key fact missing, or not entailed
                          while the passage covers most of the claim's words
                          and facts without contradicting it
     UNSUPPORTED          otherwise
5. **Scores.** ``support_score`` = 0.6·entailment + 0.25·fact coverage +
   0.15·content coverage (all of the best window/passage). ``confidence``
   is the support score for SUPPORTED/PARTIAL and 1 − support score for
   UNSUPPORTED. Neither is a calibrated probability.

Without the NLI model the same pipeline runs with lexical coverage in place
of entailment; results then carry ``method = "lexical"``.

6. **Case attribution** (attribution.py). A claim that names a judgment
   among the evidence ("laid down in D.K. Basu v. State of West Bengal,
   delivered on 18 December 1996") has that judgment's party names and
   decision date checked against the passage metadata, not the passage text,
   and the entailment model sees each of that judgment's passages with a
   metadata header. A stated decision date that differs from the metadata is
   a contradiction. Such claims have ``claim_type = "attribution"``.
7. **Negative statements** ("the Court did not order any compensation")
   need a passage that entails them. Word overlap cannot establish a
   negative, and the absence of something from the retrieved passages does
   not show it is absent from the judgment.
8. **Why unsupported.** ``unsupported_reason`` is ``"contradicted"`` (a
   passage or the metadata states otherwise) or ``"unverifiable"`` (no
   retrieved passage establishes it; it may still be true).
9. **Who made an order** (legal/orders.py, Phase 2b). A claim that a
   judgment ordered or awarded a payment is checked against what that
   judgment's own passages say about the order. A passage of the judgment
   that recounts an earlier case's order, describes another court's order,
   or only mentions the amount does not establish it, even though its case
   name and date match: the claim is UNSUPPORTED ("unverifiable"). A claim
   that itself says the order was recounted or made elsewhere ("D.K. Basu
   referred to an earlier order …") is verified as usual.

``correct_answer`` removes UNSUPPORTED claims from the answer, marks
PARTIALLY_SUPPORTED ones, and states that something was removed.
"""

from __future__ import annotations

import re
import time
from dataclasses import dataclass
from datetime import date
from typing import Any

from rapidfuzz import fuzz

from app.services.legal import orders
from app.services.temporal.sentences import split_sentences
from app.services.verification.attribution import check_attribution
from app.services.temporal.temporal_expressions import find_temporal_expressions
from app.services.verification.claims import Claim, extract_claims
from app.services.verification.nli import NLIScorer, get_nli
from app.services.verification import speaker as spk

SUPPORTED = "SUPPORTED"
PARTIAL = "PARTIALLY_SUPPORTED"
UNSUPPORTED = "UNSUPPORTED"

ENTAIL_T = 0.5
MAX_CLAIMS = 15
TOP_WINDOWS = 5
_STOP = {
    "the", "and", "was", "were", "that", "this", "with", "from", "for", "his", "her", "their", "had", "has",
    "have", "been", "which", "who", "into", "upon", "said", "also", "than", "they", "its", "are", "not",
    "court", "case", "judgment", "held", "under", "such", "any", "all", "would", "should", "could", "there",
    "these", "those", "being", "made", "only", "other", "when", "where", "while", "what", "however",
}
_NUM_WORDS = {
    "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9,
    "ten": 10, "eleven": 11, "twelve": 12, "thirteen": 13, "fourteen": 14, "fifteen": 15, "sixteen": 16,
    "seventeen": 17, "eighteen": 18, "nineteen": 19, "twenty": 20, "thirty": 30, "forty": 40, "fifty": 50,
}
_PROVISION = re.compile(r"\b(?:section|sec\.?|s\.|article|art\.?|rule|order)\s*(\d+[a-z]?)", re.I)
_NAME = re.compile(r"\b(?:[A-Z][a-z]+|[A-Z]\.(?:[A-Z]\.)*)(?:\s+(?:[A-Z][a-z]+|[A-Z]\.(?:[A-Z]\.)*))*")
_GENERIC_CAPS = {
    "the", "this", "that", "in", "on", "a", "an", "it", "he", "she", "they", "court", "supreme", "high",
    "article", "section", "act", "constitution", "india", "state", "government", "union", "however", "thus",
    "therefore", "accordingly", "further", "also", "rule", "order", "code", "justice", "chief", "bench",
    "judgment", "petitioner", "respondent", "appellant", "writ", "petition", "appeal", "january", "february",
    "march", "april", "may", "june", "july", "august", "september", "october", "november", "december",
    "police", "commission", "law", "department", "criminal", "civil", "procedure", "penal", "we", "our",
    "his", "her", "their", "its", "first", "second", "after", "before", "on", "by", "for", "with", "while",
    # Month abbreviations are part of dates, not names ("Dec 18 1996").
    "jan", "feb", "mar", "apr", "jun", "jul", "aug", "sep", "sept", "oct", "nov", "dec",
}
# A statement that something was not done or does not exist.
_NEGATIVE = re.compile(
    r"\b(?:did|does|do|was|were|has|have|had)(?:\s+not|n't)\s+(?:been\s+)?"
    r"(?:order|award|direct|grant|contain|include|mention|specify|provide|state|find|hold|impose|issue|pay)\w*\b"
    r"|\bnever\b"
    r"|\b(?:no|any)\s+(?:[a-z-]+\s+){0,2}(?:compensation|order|direction|directive|provision|amount|payment|"
    r"award|relief|damages|sum)\s+(?:was|were|has|had|is)\s+(?:been\s+)?(?:ordered|awarded|directed|granted|paid|made)\b"
    r"|\b(?:contains?|included?|made|ordered|awarded|directed|granted)\s+no\s+(?:[a-z-]+\s+){0,2}"
    r"(?:compensation|order|direction|directive|provision|amount|payment|award|relief|damages|sum)\b"
    r"|^(?:\W*\w+){0,8}?\s+no\s+(?:compensation|award|damages|payment)\b",
    re.I,
)


@dataclass
class EvidencePassage:
    doc_number: int  # the [n] the answer cites
    text: str
    case_id: str = ""
    case_name: str = ""
    chunk_id: str = ""
    judgment_date: str = ""  # ISO decision date from the judgment's metadata


def _stem(w: str) -> str:
    for suf in ("ing", "ed", "es", "s"):
        if len(w) > len(suf) + 3 and w.endswith(suf):
            return w[: -len(suf)]
    return w


def content_tokens(text: str) -> set[str]:
    return {_stem(w) for w in re.findall(r"[a-z]+", text.lower()) if len(w) > 2 and w not in _STOP}


_NEGATOR = {"not", "no", "never", "nor", "neither", "without", "cannot"}


def negated_terms(text: str, reach: int = 3) -> set[str]:
    """Content words within `reach` words after a negator ("was not acquitted"
    -> {"acquitt"}). Lexical coverage drops "not" as a stop word, so without
    this check "X was not acquitted" is covered by "X was acquitted" (P1-9)."""
    words = re.findall(r"[a-z]+(?:n't)?", text.lower())
    out: set[str] = set()
    for i, w in enumerate(words):
        if w in _NEGATOR or w.endswith("n't"):
            out |= {_stem(x) for x in words[i + 1 : i + 1 + reach] if len(x) > 2 and x not in _STOP}
    return out


def polarity_conflict(claim: str, window: str) -> set[str]:
    """Shared content words negated in exactly one of the two texts."""
    shared = content_tokens(claim) & content_tokens(window)
    return shared & (negated_terms(claim) ^ negated_terms(window))


def _numbers(text: str, skip: list[tuple[int, int]]) -> set[int]:
    out: set[int] = set()
    # "3,767" and "3767" are the same number.
    for m in re.finditer(r"\b\d{1,3}(?:,\d{3})+\b|\b\d+\b", text):
        if any(a <= m.start() < b for a, b in skip):
            continue
        out.add(int(m.group().replace(",", "")))
    for w, v in _NUM_WORDS.items():
        if re.search(rf"\b{w}\b", text, re.I):
            out.add(v)
    return out


def key_facts(text: str) -> dict[str, Any]:
    exprs = [t for t in find_temporal_expressions(text, include_relative=False) if t.value_start]
    spans = [(t.start, t.end) for t in exprs]
    provisions = _norm_provisions(text)
    prov_spans = [(m.start(), m.end()) for m in _PROVISION.finditer(text)]
    names = []
    for m in _NAME.finditer(text):
        words = [w for w in m.group(0).split() if w.lower().strip(".") not in _GENERIC_CAPS]
        name = " ".join(words)
        if len(name.replace(".", "")) >= 3 and m.start() > 0:
            names.append(name)
    return {
        "dates": [(t.text, t.value_start, t.value_end) for t in exprs],
        "numbers": _numbers(text, spans + prov_spans) - {int(t.value_start.year) for t in exprs},
        "provisions": provisions,
        "names": sorted(set(names)),
    }


_PROVISION_KIND = {"sec": "section", "s": "section", "art": "article", "rul": "rule", "ord": "order"}


def _norm_provisions(text: str) -> set[str]:
    """{"section:41", "article:21", ...} — "S. 41", "Sec. 41", "Section 41(1)" alike."""
    out = set()
    for m in _PROVISION.finditer(text):
        word = re.match(r"[a-z]+", m.group(0).lower()).group(0)[:3]
        out.add(f"{_PROVISION_KIND.get(word, word)}:{m.group(1).lower()}")
    return out


def fact_coverage(facts: dict[str, Any], passage: str, passage_facts: dict[str, Any] | None = None) -> tuple[float, list[str]]:
    """Share of the claim's key facts found in the passage, and the missing ones."""
    pf = passage_facts or key_facts(passage)
    total, missing = 0, []
    for raw, start, end in facts["dates"]:
        total += 1
        if not any(start <= ps and pe <= end for _, ps, pe in pf["dates"]):
            missing.append(f"date '{raw}'")
    for n in facts["numbers"]:
        total += 1
        if n not in pf["numbers"] and not any(ps.year == n for _, ps, _ in pf["dates"]):
            missing.append(f"number {n}")
    passage_prov = _norm_provisions(passage)
    for p in facts["provisions"]:
        total += 1
        if p not in passage_prov:
            missing.append(f"provision {p.replace(':', ' ')}")
    low = passage.lower()
    for name in facts["names"]:
        total += 1
        if fuzz.partial_ratio(name.lower(), low) < 88:
            missing.append(f"name '{name}'")
    return (1.0 if total == 0 else (total - len(missing)) / total), missing


def _windows(passage: EvidencePassage) -> list[str]:
    spans = split_sentences(passage.text)
    sents = [passage.text[s:e] for s, e in spans] or [passage.text]
    out: list[str] = []
    for size in (1, 2, 3):
        for i in range(0, max(1, len(sents) - size + 1)):
            w = " ".join(sents[i:i + size]).strip()
            if w and len(w) <= 1200 and w not in out:
                out.append(w)
    if len(passage.text) <= 1200 and passage.text.strip() not in out:
        out.append(passage.text.strip())
    return out


def _status(entail: float, contra: float, fact_cov: float, content_cov: float, nli: bool, negative: bool = False) -> str:
    if nli:
        if entail >= ENTAIL_T and fact_cov >= 1.0:
            return SUPPORTED
        if entail >= ENTAIL_T:
            return PARTIAL
        # Word overlap cannot establish a negative statement.
        if not negative and content_cov >= 0.5 and fact_cov >= 0.5 and contra < 0.5:
            return PARTIAL
        return UNSUPPORTED
    if content_cov >= 0.75 and fact_cov >= 1.0:
        return SUPPORTED
    if content_cov >= 0.45 and fact_cov >= 0.5:
        return PARTIAL
    return UNSUPPORTED


def _speaker_check(
    claim_sp: str | None, best: dict, status: str, support: float, cands: list[dict], nli: bool, negative: bool
) -> tuple[dict, str, float, dict]:
    """Apply opinion / party attribution to the chosen evidence.

    * A claim attributed to the Court (or to a dissent, or a party) is supported only by
      evidence spoken by the same speaker. If the best window is someone else's, the best
      compatible window is used instead; if none supports the claim it is UNSUPPORTED
      (``attribution_mismatch``), however high the entailment.
    * Evidence whose opinion cannot be placed (``unknown``) supports a Court claim only
      partially.
    * A claim naming no speaker that is supported only by a dissent or a submission is
      downgraded to PARTIALLY_SUPPORTED, with the reason.
    """
    ev = (best.get("speaker") or {}).get("speaker")
    if ev is None or (status == UNSUPPORTED and claim_sp is None):
        return best, status, support, {}
    if claim_sp is not None and not spk.compatible(claim_sp, ev):
        alts = [c for c in cands if spk.compatible(claim_sp, (c.get("speaker") or {}).get("speaker"))]
        alt = max(alts, key=lambda c: (c["support"], c["entail"]), default=None)
        alt_status = _status(alt["entail"], alt["contra"], alt["fcov"], alt["ccov"], nli, negative) if alt else UNSUPPORTED
        if alt is not None and alt_status != UNSUPPORTED:
            best, status, support, ev = alt, alt_status, alt["support"], alt["speaker"]["speaker"]
        else:
            if status == UNSUPPORTED:
                return best, status, support, {}
            who = {"court": "the Court", "dissent": "a dissenting or separate opinion", "party": "a party"}[claim_sp]
            return best, UNSUPPORTED, support, {
                "mismatch": True,
                "problem": f"attribution: the claim reports {who}, but the text that supports it is not - "
                           f"{best['speaker']['note']}",
            }
    if ev == spk.UNKNOWN and claim_sp == spk.COURT and status == SUPPORTED:
        return best, PARTIAL, support, {"problem": f"attribution uncertain: {best['speaker']['note']}"}
    if claim_sp is None and ev in (spk.DISSENT, spk.PARTY) and status == SUPPORTED:
        court = [c for c in cands if (c.get("speaker") or {}).get("speaker") == spk.COURT]
        alt = max(court, key=lambda c: (c["support"], c["entail"]), default=None)
        if alt is not None and _status(alt["entail"], alt["contra"], alt["fcov"], alt["ccov"], nli, negative) == SUPPORTED:
            return alt, SUPPORTED, alt["support"], {}
        return best, PARTIAL, support, {
            "problem": f"attribution: supported only by text that is not the Court's own finding - "
                       f"{best['speaker']['note']}; the claim does not say so"}
    return best, status, support, {}


def _order_check(claim: Claim, att: Any, passages: list[EvidencePassage], by_doc: dict[int, Any]) -> dict | None:
    """Does the judgment a claim credits with an order actually make it?
    (legal/orders.py.) None when the claim asserts no order, itself frames
    the order as recounted or another court's, or credits no identifiable
    judgment among the passages; otherwise ``result`` is ``"own_order"`` or
    ``"not_established"`` (with ``reasons``)."""
    oc = orders.order_claim(claim.text)
    if oc is None or oc.recount_framed:
        return None
    if att is not None:
        targets = set(att.case_names)
    elif orders.names_other_case(claim.text):
        return None  # credits a judgment that is not among the passages: nothing to check it against
    else:
        targets = {by_doc[d]["p"].case_name for d in claim.cited_documents if d in by_doc}
    targets.discard("")
    if not targets:
        return None
    who = " / ".join(sorted(targets))
    own_passages = [p for p in passages if p.case_name in targets]
    reasons: list[str] = []
    details: list[dict[str, Any]] = []
    if oc.amounts:
        kinds: dict[int, set[str]] = {}
        for p in own_passages:
            for m in orders.classify_amounts(p.text):
                if m.value in oc.amounts:
                    kinds.setdefault(m.value, set()).add(m.kind)
                    details.append({"amount": m.text, "kind": m.kind, "doc": p.doc_number, "case_name": p.case_name})
        other_values = {
            m.value for p in passages if p.case_name not in targets for m in orders.classify_amounts(p.text)
        }
        for value, text in zip(oc.amounts, oc.amount_texts):
            found = kinds.get(value)
            if found and orders.OWN_ORDER in found:
                continue
            if found:
                described = "; ".join(sorted(orders.DESCRIPTIONS[k] for k in found))
                reasons.append(f"{who} states {text} only as: {described}. It does not show that {who} itself "
                               "ordered it")
            elif value in other_values:
                reasons.append(f"{text} appears only in passages of another judgment, not in {who}")
        if not reasons and not kinds:
            return None  # the amount is in no passage: left to the entailment check
    else:
        # No amount: judge by the sentence about paying or awarding that best
        # matches the claim, in the passages it cites (else all of the
        # judgment's). Only positive evidence that the order was another
        # case's or another court's removes the claim; general discussion of
        # compensation ("unclear") is left to the entailment check.
        relied = [p for p in own_passages if p.doc_number in claim.cited_documents] or own_passages
        ctoks = content_tokens(claim.text)
        best: tuple[int, str, str] | None = None
        for p in relied:
            for sentence, kind in orders.order_statements(p.text):
                overlap = len(ctoks & content_tokens(sentence))
                if overlap >= 2 and (best is None or overlap > best[0]):
                    best = (overlap, kind, sentence)
        if best is None or best[1] not in (orders.OWN_ORDER, orders.RECOUNTED, orders.OTHER_COURT):
            return None
        details.append({"sentence": " ".join(best[2].split())[:300], "kind": best[1]})
        if best[1] != orders.OWN_ORDER:
            reasons.append(f"the passage of {who} that matches this claim describes {orders.DESCRIPTIONS[best[1]]}. "
                           f"It does not show that {who} itself made such an order")
    return {
        "source": "judgment text (operative wording)",
        "credited_to": sorted(targets),
        "result": "not_established" if reasons else "own_order",
        "reasons": reasons,
        "evidence": details,
    }


def verify_claims(
    claims: list[Claim], passages: list[EvidencePassage], nli: NLIScorer | None = None, use_nli: bool = True
) -> list[dict[str, Any]]:
    nli = nli if nli is not None else (get_nli() if use_nli else None)
    method = "nli" if nli is not None else "lexical"
    pinfo = []
    for p in passages:
        pinfo.append({"p": p, "windows": _windows(p), "facts": key_facts(p.text), "tokens": content_tokens(p.text)})
    by_doc = {i["p"].doc_number: i for i in pinfo}
    # Judgments among the evidence with an explicit separate (e.g. dissenting) opinion marker.
    multi_opinion = {i["p"].case_id or i["p"].case_name for i in pinfo if spk.has_separate_opinion(i["p"].text)}

    plans = []
    pairs: list[tuple[str, str]] = []
    for claim in claims[:MAX_CLAIMS]:
        facts = key_facts(claim.text)
        ctoks = content_tokens(claim.text)
        att = check_attribution(claim.text, facts, passages)
        # For a named judgment's own passages, the metadata establishes its
        # party names and decision date (attribution.py).
        named_facts = facts if att is None else {
            **facts,
            "names": [n for n in facts["names"] if n not in att.explained_names],
            "dates": [d for d in facts["dates"] if d[0] not in att.explained_dates],
        }
        cands: list[tuple[float, int, str, float, float, list[str], str]] = []
        for info in pinfo:
            own = att is not None and info["p"].case_name in att.case_names
            header = att.header(info["p"].case_name) if own else ""
            fcov, missing = fact_coverage(named_facts if own else facts, info["p"].text, info["facts"])
            htoks = content_tokens(header)
            for w in info["windows"]:
                wt = content_tokens(w)
                own_cov = len(ctoks & wt) / len(ctoks) if ctoks else 0.0
                ccov = len(ctoks & (wt | htoks)) / len(ctoks) if ctoks else 0.0
                cands.append((own_cov + 0.5 * fcov, info["p"].doc_number, w, ccov, fcov, missing, header))
        cands.sort(key=lambda c: -c[0])
        chosen = cands[:TOP_WINDOWS]
        for d in claim.cited_documents:
            best_cited = next((c for c in cands if c[1] == d), None)
            if best_cited and best_cited not in chosen:
                chosen.append(best_cited)
        start = len(pairs)
        if nli is not None:
            pairs += [(c[2], claim.text) for c in chosen]
            # The header can only add trusted information (attribution.py).
            pairs += [(c[6] + c[2], claim.text) for c in chosen if c[6]]
        plans.append((claim, facts, chosen, start, att))

    scores = nli.score(pairs) if nli is not None and pairs else []

    results = []
    for claim, facts, chosen, start, att in plans:
        best = None
        all_cands: list[dict] = []
        doc_entail: dict[int, float] = {}
        negative = bool(_NEGATIVE.search(claim.text))
        claim_sp = spk.claim_speaker(claim.text)
        for k, (_, doc, window, ccov, fcov, missing, _header) in enumerate(chosen):
            if nli is not None:
                s = scores[start + k]
                if _header:  # the header pairs follow the plain ones, in the same order
                    h = scores[start + len(chosen) + sum(1 for c in chosen[:k] if c[6])]
                    s = h if h["entailment"] > s["entailment"] else s
                ent, con = s["entailment"], s["contradiction"]
            else:
                ent, con = ccov, 0.0
            doc_entail[doc] = max(doc_entail.get(doc, 0.0), ent)
            support = 0.6 * ent + 0.25 * fcov + 0.15 * ccov
            p_ = by_doc[doc]["p"]
            ev_sp = spk.evidence_speaker(p_.text, window, claim.text, (p_.case_id or p_.case_name) in multi_opinion)
            cand = {"doc": doc, "window": window, "entail": ent, "contra": con, "fcov": fcov, "ccov": ccov,
                    "missing": missing, "support": support, "speaker": ev_sp}
            all_cands.append(cand)
            if best is None or (cand["support"], cand["entail"]) > (best["support"], best["entail"]):
                best = cand
        if best is None:
            status, support = UNSUPPORTED, 0.0
            best = {"doc": None, "window": None, "entail": 0.0, "contra": 0.0, "fcov": 0.0, "ccov": 0.0,
                    "missing": [], "support": 0.0}
        else:
            status = _status(best["entail"], best["contra"], best["fcov"], best["ccov"], nli is not None, negative)
            support = best["support"]
        # Who is speaking (speaker.py): entailment alone does not show the Court said it.
        best, status, support, speaker_check = _speaker_check(claim_sp, best, status, support, all_cands,
                                                              nli is not None, negative)
        # Lexical fallback only: word overlap cannot tell "acquitted" from "not acquitted" (P1-9).
        polarity = polarity_conflict(claim.text, best["window"]) if nli is None and best["window"] else set()
        if polarity:
            status = UNSUPPORTED
        pair_docs = [c[1] for c in chosen] + [c[1] for c in chosen if c[6]]
        max_contra = max((scores[start + k]["contradiction"] for k in range(len(pair_docs))), default=0.0) if nli else 0.0
        # "Contradicted" needs a contradicting passage the claim relies on: one
        # it cites, if it cites any (another judgment's passage saying
        # something else does not contradict it).
        cited_here = set(claim.cited_documents) & set(by_doc)
        relied_contra = max(
            (scores[start + k]["contradiction"] for k, d in enumerate(pair_docs) if not cited_here or d in cited_here),
            default=0.0,
        ) if nli else 0.0
        missing_facts = list(best["missing"])
        if att is not None and att.conflicting_dates:
            status = UNSUPPORTED
            missing_facts += [
                f"date '{d}' conflicts with the decision date in the judgment's metadata "
                f"({', '.join(v for v in att.judgment_dates.values() if v)})"
                for d in att.conflicting_dates
            ]
        elif negative and status == UNSUPPORTED and nli is not None and best["entail"] < ENTAIL_T:
            missing_facts.append(
                "a negative statement needs a passage that states it; its absence from the retrieved "
                "passages does not establish it"
            )
        if polarity:
            missing_facts.append(
                "negation differs from the closest passage (" + ", ".join(sorted(polarity)) + "); the lexical "
                "check cannot establish this claim"
            )
        order = _order_check(claim, att, passages, by_doc)
        if order is not None and order["result"] == "not_established":
            # The judgment's own passages do not show it made this order (orders.py).
            status = UNSUPPORTED
            missing_facts += order["reasons"]
        contradicted = bool(
            (nli is not None and status == UNSUPPORTED and relied_contra >= 0.7)
            or (att is not None and att.conflicting_dates)
        )
        supporting_docs = sorted(d for d, e in doc_entail.items() if e >= (ENTAIL_T if nli else 0.6))
        info = by_doc.get(best["doc"]) if best["doc"] is not None else None
        valid_cites = [d for d in claim.cited_documents if d in by_doc]
        results.append({
            "claim_id": claim.claim_id,
            "claim": claim.text,
            "verification_status": status,
            "supporting_passage": best["window"] if status != UNSUPPORTED else None,
            "closest_passage": best["window"],
            "document_reference": (
                {"doc_number": info["p"].doc_number, "case_id": info["p"].case_id, "case_name": info["p"].case_name,
                 "chunk_id": info["p"].chunk_id} if info else None
            ),
            "confidence": round(support if status != UNSUPPORTED else 1.0 - support, 3),
            "support_score": round(support, 3),
            "scores": {
                "entailment": round(best["entail"], 3), "contradiction": round(best["contra"], 3),
                "max_contradiction": round(max_contra, 3), "fact_coverage": round(best["fcov"], 3),
                "content_coverage": round(best["ccov"], 3),
            },
            "missing_facts": missing_facts if status != SUPPORTED else [],
            "contradicted": contradicted,
            "unsupported_reason": (
                ("contradicted" if contradicted else
                 "attribution_mismatch" if speaker_check.get("mismatch") else "unverifiable")
                if status == UNSUPPORTED else None
            ),
            # Who speaks in the claim and in its evidence (speaker.py); ``issue`` is why that lowered the status.
            "speaker": {"claim": claim_sp, "evidence": (best.get("speaker") or {}).get("speaker"),
                        "note": (best.get("speaker") or {}).get("note"), "issue": speaker_check.get("problem")},
            **({"claim_type": "attribution", "attribution": att.to_dict()} if att is not None else {}),
            **({"claim_type": "order_attribution", "order_attribution": order} if order is not None else {}),
            "cited_documents": claim.cited_documents,
            "invalid_citations": [d for d in claim.cited_documents if d not in by_doc],
            "supporting_documents": supporting_docs,
            "citation_correct": (bool(set(valid_cites) & set(supporting_docs)) if claim.cited_documents else None),
            "method": method,
            "span": [claim.start, claim.end],
            "block": claim.block,
        })
    return results


_INSUFFICIENT = (
    "The retrieved passages do not establish the statements in the generated answer, so no verified "
    "answer can be given. The uploaded legal corpus does not contain sufficient evidence to answer this question."
)


def correct_answer(answer: str, results: list[dict[str, Any]]) -> tuple[str, dict[str, int]]:
    """Remove UNSUPPORTED claims, mark PARTIALLY_SUPPORTED ones."""
    removed = marked = 0
    text = answer
    for r in sorted(results, key=lambda r: -r["span"][0]):
        s, e = r["span"]
        if r["verification_status"] == UNSUPPORTED and r.get("block") == "table_row":
            # An unsupported table row goes as a whole line, pipes included,
            # so the table keeps a consistent column count.
            s = text.rfind("\n", 0, s) + 1
            nl = text.find("\n", e)
            text = text[:s] + text[len(text) if nl == -1 else nl + 1:]
            removed += 1
            continue
        if r["verification_status"] == UNSUPPORTED:
            # A claim that was a whole line takes its line break with it.
            line_start = s == 0 or text[s - 1] == "\n"
            if line_start and e < len(text) and text[e] == "\n" and not text[s:e].strip(" -*•").strip() == "":
                e += 1
            text = text[:s] + text[e:]
            removed += 1
        elif r["verification_status"] == PARTIAL:
            # A table row's span ends inside its last cell, so the marker stays in that cell.
            text = text[:e] + " *(only partly supported by the cited passages)*" + text[e:]
            marked += 1
    # Tidy: empty bullets, doubled spaces, blank-line runs.
    lines = [ln for ln in text.splitlines() if not re.fullmatch(r"\s*(?:[-*•]|\d{1,2}[.)])\s*", ln)]
    text = "\n".join(re.sub(r"[ \t]{2,}", " ", ln).rstrip() for ln in lines)
    text = re.sub(r"\n{3,}", "\n\n", text).strip()
    kept = sum(1 for r in results if r["verification_status"] != UNSUPPORTED)
    if results and kept == 0:
        return _INSUFFICIENT, {"removed": removed, "marked": marked}
    if removed:
        text += (
            f"\n\n*Evidence check: {removed} statement(s) from the draft answer were removed because the "
            "retrieved passages do not establish them.*"
        )
    return text, {"removed": removed, "marked": marked}


def summarise(results: list[dict[str, Any]]) -> dict[str, Any]:
    n = len(results)
    counts = {s: sum(1 for r in results if r["verification_status"] == s) for s in (SUPPORTED, PARTIAL, UNSUPPORTED)}
    cited = [r for r in results if r["citation_correct"] is not None]
    return {
        "total_claims": n,
        "supported": counts[SUPPORTED],
        "partially_supported": counts[PARTIAL],
        "unsupported": counts[UNSUPPORTED],
        "support_rate": round(counts[SUPPORTED] / n, 3) if n else None,
        "unsupported_rate": round(counts[UNSUPPORTED] / n, 3) if n else None,
        "cited_claims": len(cited),
        "citation_correctness": round(sum(1 for r in cited if r["citation_correct"]) / len(cited), 3) if cited else None,
        "uncited_claims": n - len(cited),
        "contradicted": sum(1 for r in results if r.get("unsupported_reason") == "contradicted"),
        "unverifiable": sum(1 for r in results if r.get("unsupported_reason") == "unverifiable"),
    }


def apply_derived_checks(
    answer: str, claims: list[Claim], results: list[dict[str, Any]], passages: list[EvidencePassage],
    temporal: dict | None,
) -> None:
    """Re-verify claims that state a duration by recomputing it from evidence
    dates (see derived.py). A matching calculation makes the claim SUPPORTED
    (claim_type "derived"); a contradicting one makes it UNSUPPORTED even if
    the NLI check accepted it. Every other claim is claim_type "direct"."""
    from app.services.verification.derived import verify_derived

    evidence = [(p.doc_number, p.text) for p in passages]
    by_id = {c.claim_id: (i, c) for i, c in enumerate(claims)}
    for r in results:
        r.setdefault("claim_type", "direct")
        i, claim = by_id[r["claim_id"]]
        prev = claims[i - 1] if i > 0 else None
        context = prev.text if prev and "\n\n" not in answer[prev.end:claim.start] else ""
        d = verify_derived(claim.text, context, evidence, temporal)
        if d is None:
            continue
        r["claim_type"] = "derived"
        r["derivation"] = d
        r["verification_status"] = d["status"]
        r["unsupported_reason"] = "contradicted" if d["status"] == UNSUPPORTED else None
        r["contradicted"] = d["status"] == UNSUPPORTED
        endpoint_docs = sorted({e["doc_number"] for e in d["endpoints"]})
        if d["status"] == SUPPORTED:
            r["supporting_passage"] = " … ".join(dict.fromkeys(d["evidence"]))
            r["missing_facts"] = []
            r["support_score"] = r["confidence"] = 1.0  # deterministic check, not a probability
            r["supporting_documents"] = sorted(set(r["supporting_documents"]) | set(endpoint_docs))
        else:
            r["supporting_passage"] = None
            r["missing_facts"] = [f"{d['reason']} (computed {d['computed']['days']} days; stated {', '.join(d['stated'])})"]
            r["support_score"] = 0.0
            r["confidence"] = 1.0
        valid = [n for n in r["cited_documents"] if n not in r["invalid_citations"]]
        if r["cited_documents"]:
            r["citation_correct"] = bool(set(valid) & set(r["supporting_documents"]))


def verify_answer(
    answer: str,
    passages: list[EvidencePassage],
    correct: bool = True,
    nli: NLIScorer | None = None,
    use_nli: bool = True,
    temporal: dict | None = None,
) -> dict[str, Any]:
    """Full verification record for one answer (synchronous, CPU-bound).
    ``temporal`` is the temporal-reasoning result, used only to find the
    endpoint events of a derived duration (their dates must still be stated
    in the passages)."""
    t0 = time.perf_counter()
    claims = extract_claims(answer)
    factual = [c for c in claims if c.kind == "factual"]
    skipped = [{"text": c.text, "reason": "statement about what the sources do not say"} for c in claims if c.kind != "factual"]
    results = verify_claims(factual, passages, nli=nli, use_nli=use_nli)
    apply_derived_checks(answer, factual, results, passages, temporal)
    verified, changes = correct_answer(answer, results) if correct else (answer, {"removed": 0, "marked": 0})
    method = results[0]["method"] if results else ("nli" if (nli or (use_nli and get_nli())) else "lexical")
    model = getattr(nli or (get_nli() if use_nli else None), "name", None) if method == "nli" else None
    return {
        "claims": results,
        "skipped_statements": skipped,
        "summary": {**summarise(results), "method": method, "model": model,
                    "latency_ms": int((time.perf_counter() - t0) * 1000),
                    "claims_truncated": max(0, len(factual) - MAX_CLAIMS)},
        "original_answer": answer,
        "verified_answer": verified,
        "corrected": verified != answer,
        "changes": changes,
        "verified_at": date.today().isoformat(),
    }
