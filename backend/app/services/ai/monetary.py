"""Questions about money a court ordered or awarded (compensation, damages,
costs, "how much …").

Why: judgments state such orders in their own words ("the State must pay to
the petitioner a further sum of Rs. 30,000"), not in the question's
("What compensation did the Supreme Court order for Rudul Sah?"). On the
local index, that question never brought the order passage into the
candidate pool (16 passages from the whole corpus), and when scoped to the
judgment the cross-encoder ranked it 7th, below the 5 passages the answer
is written from. Without it, the model answered "no compensation was
ordered" (docs/research/PHASE_2_ACCURACY.md).

So, for a monetary question only:
  * an expansion query (the question + payment wording) is searched as well,
    so amount-bearing passages enter the candidate pool;
  * up to MAX_AMOUNT_PASSAGES passages that state an amount, from judgments
    already among the top passages, are added as extra cited documents
    ("amount evidence"), chosen by the reranker against that expansion.
The top passages, their order and the relevance gate are unchanged.

Phase 2b (docs/research/PHASE_2B_ORDER_ATTRIBUTION.md): an amount in a
judgment's passage is not necessarily that judgment's order. D.K. Basu
recounts an earlier order of Rs. 2 lacs, and a live answer attributed it to
D.K. Basu. Amount passages that state an order of the judgment itself are now
chosen first, and every passage that states an amount carries a header line
saying who ordered each amount (legal/orders.py). Amounts are recognised by
orders.AMOUNT_RE, which also reads amounts written in words after a currency
word ("Rupees eight lacs").
"""

from __future__ import annotations

import re

from app.services.legal import orders

_INTENT = re.compile(
    r"\b(?:compensat\w*|damages|how\s+much|amount|sums?\s+of|pay|paid|payments?|award\w*|costs|monetary|"
    r"ex[- ]?gratia|rupees)\b|\brs\.?\s*\d",
    re.I,
)
EXPANSION = "order to pay a sum of Rs. as compensation or damages"
MAX_AMOUNT_PASSAGES = 2
SELECTED_FOR = "amount evidence"


def is_monetary(question: str | None) -> bool:
    return bool(_INTENT.search(question or ""))


def expansion_query(question: str | None) -> str | None:
    return f"{question} {EXPANSION}" if is_monetary(question) else None


def states_amount(text: str | None) -> bool:
    return bool(orders.find_amounts(text or ""))


def states_own_order(text: str | None) -> bool:
    """The passage states an amount that its own judgment orders."""
    return any(m.kind == orders.OWN_ORDER for m in orders.classify_amounts(text or ""))


def amount_header(text: str | None) -> list[str]:
    """Header lines for a context document: who ordered each amount in it
    (empty when the passage states no amount)."""
    line = orders.header_line(text or "")
    return [line] if line else []
