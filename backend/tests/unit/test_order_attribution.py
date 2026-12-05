"""Phase 2b regression tests: who made an order (docs/research/PHASE_2B_ORDER_ATTRIBUTION.md).

A passage of judgment X that states an amount does not show that X ordered
it. Fixture passages are verbatim from the public judgments in the local
demo corpus (whitespace normalised), and none is the passage of the
confirmed live failure (D.K. Basu's recounted Rs. 2 lacs order) or any of
the five Phase 2 live-validation questions. The one constructed passage
(another court's order with an amount) is marked: the corpus has no such
passage. The entailment model is scripted to entail everything, so only
the order rule decides; no models, store, database or LLM.
"""

import inspect

import pytest

from app.services.ai import monetary, prompt_templates
from app.services.legal import orders
from app.services.verification.verifier import SUPPORTED, UNSUPPORTED
from tests.unit.test_answer_accuracy import (
    ARNESH, ARNESH_DATE, DKB, DKB_DATE, RUDUL, RUDUL_DATE, SAFEGUARDS, FixedReranker, RuleNLI, passage, verify,
)
from tests.unit.test_retrieval_latency import Store, _pipeline

# D.K. Basu, chunk 84: recounts State of M.P. v. Shyamsunder Trivedi (an earlier case).
DKB_NATHU = (
    "were convicted for various offences including the offence under Section 304 Part II/34 IPC and sentenced "
    "to various terms of imprisonment and fine ranging from Rs. 20,000/ - to Rs.. 50,000/-. The fine was directed "
    "to be paid to the heirs of Nathu Banjara by way of compensation. It was further directed : \"The Trial Court "
    "shall ensure, in case the fine is deposited by the accused respondents, that the payment of the same is made "
    "to the heirs of deceased Nathu Banjara,"
)
# D.K. Basu, chunk 175: quotes a judgment describing Nilabati Behera's award (no amount).
DKB_NILABATI = (
    "from India, Where the constitution empowers the Supreme Court to enforce rights guaranteed under it. In "
    "Nilabati Bahera V. State of Orissa (1993) Cri. LJ 2899, the Supreme Court awarded damages against the Stare "
    "to the mother of a young man beaten to death in police custody. The Court held that its power of enforcement "
    "imposed a duty to \"forge new tools\", of which compensation was an appropriate on where that was the only "
    "mode of redress available."
)
# D.K. Basu, chunk 166: the Privy Council's view (another court), no amount.
DKB_PRIVY = (
    "enforcement of the rights that had been contravened. In their Lordships’ view of order for payment of "
    "compensation when a right protected under Section 1 ’has been’ contravened is clearly a form of ’redress’ "
    "which a person is entitled to claim under Section 6 (1) and may well be any only practicable form of redress, "
    "as by now it is in the instant case."
)
# Rudul Sah, chunk 7: the judgment's own operative order.
RUDUL_ORDER = (
    "liberty which the State Government has so grossly 509 violated. Therefore, as an interim measure the State "
    "must pay to the petitioner a further sum of Rs. 30,000 in addition to the sum of Rs 5,000 already paid by it."
)
# Rudul Sah, chunk 12: the petitioner's prayers (requests, not orders).
RUDUL_PRAYERS = (
    "By prayer No. 2 the petitioner asks for medical treatment at Government expense, by prayer No. 3 he asks for "
    "an ex gratia payment for his rehabilitation, while by prayer No 4 he asks for compensation for his illegal "
    "detention in the jail for over 14 years."
)
# Arnesh Kumar, chunk 2: an amount alleged to have been demanded (dowry), not ordered.
ARNESH_DEMAND = (
    "Leave granted. In sum and substance, allegation levelled by the wife against the appellant is that demand of "
    "Rupees eight lacs, a maruti car, an air- conditioner, television set etc. was made by her mother-in-law and "
    "father-in-law"
)
# CONSTRUCTED (no such passage in the corpus): another court's order, with an amount.
HIGH_COURT_ORDER = (
    "The High Court directed the State to pay Rs. 50,000 to the widow by way of compensation. The State has "
    "appealed against that direction."
)

ALWAYS = ("", "", (0.95, 0.0))  # scripted NLI: every premise entails every claim


def kinds(text):
    return [(m.value, m.kind) for m in orders.classify_amounts(text)]


# ─── What a passage says about each amount ───────────────────────────────────

def test_a_judgment_recounting_another_cases_compensation_order():
    assert kinds(DKB_NATHU) == [(20000, orders.RECOUNTED), (50000, orders.RECOUNTED)]


def test_a_judgment_making_its_own_compensation_order():
    """The operative amount is the judgment's own order; the amount already
    paid in the same sentence is not."""
    assert kinds(RUDUL_ORDER) == [(30000, orders.OWN_ORDER), (5000, orders.NOT_ORDERED)]


def test_an_amount_mentioned_without_any_order():
    assert kinds(ARNESH_DEMAND) == [(800000, orders.REQUESTED)]
    assert kinds("Sikkim, with a total population of only three lacs, is a small State.") == []


def test_an_order_made_by_another_court():
    assert kinds(HIGH_COURT_ORDER) == [(50000, orders.OTHER_COURT)]
    assert {k for _, k in orders.order_statements(DKB_PRIVY)} == {orders.OTHER_COURT}


def test_an_award_recounted_from_a_named_case_without_an_amount():
    assert [k for _, k in orders.order_statements(DKB_NILABATI)][0] == orders.RECOUNTED


def test_own_wording_wins_over_a_mere_case_reference():
    text = "Following Rudul Sah v. State of Bihar, we direct the State to pay Rs. 1,00,000 to the widow within six weeks."
    assert kinds(text) == [(100000, orders.OWN_ORDER)]


def test_prayers_are_requests_not_orders():
    assert {k for _, k in orders.order_statements(RUDUL_PRAYERS)} <= {orders.UNCLEAR, orders.REQUESTED,
                                                                       orders.NOT_ORDERED}
    assert orders.OWN_ORDER not in {k for _, k in orders.order_statements(RUDUL_PRAYERS)}


@pytest.mark.parametrize("written,value", [
    ("Rs. 30,000", 30000), ("Rs.. 50,000/-", 50000), ("Rs. 20,000/ -", 20000), ("Rs. 2 lacs", 200000),
    ("₹1,50,000", 150000), ("Rupees thirty- thousand", 30000), ("Rupees eight lacs", 800000),
    ("Rupees five thousand", 5000), ("5 lakhs", 500000), ("Rs. 1.5 crore", 15000000),
])
def test_amount_values(written, value):
    [m] = orders.find_amounts(written)
    assert orders.amount_value(m.group(0)) == value


# ─── Claims that a judgment made an order ────────────────────────────────────

def test_order_claims_are_recognised():
    assert orders.order_claim("The Court ordered the State to pay Rs. 30,000.").amounts == (30000,)
    assert orders.order_claim("The Supreme Court awarded damages against the State.") is not None
    # The law, a quotation or a reference are not claims that an order was made.
    assert orders.order_claim("Compensation can be awarded under Article 32 for illegal detention.") is None
    assert orders.order_claim('The Court stated: "the State must pay a further sum of Rs. 30,000".') is None
    assert orders.order_claim("The safeguards were laid down in D.K. Basu.") is None
    # An amount the claim itself presents as already paid is not asserted as ordered.
    assert orders.order_claim(
        "The Court ordered the State to pay a further Rs. 30,000 in addition to the Rs. 5,000 already paid."
    ).amounts == (30000,)
    assert orders.order_claim("D.K. Basu refers to an earlier case in which a fine was directed to be paid.").recount_framed


def test_recounted_order_credited_to_the_recounting_judgment_is_unverifiable():
    """The bug class: the passage belongs to D.K. Basu, its name and date
    match, and entailment is high, but the order is an earlier case's."""
    claim = ("In D.K. Basu v. State of West Bengal, the Supreme Court ordered that a fine of Rs. 20,000 be paid "
             "to the heirs of Nathu Banjara [1].")
    [r] = verify(claim, [passage(1, DKB_NATHU, DKB, DKB_DATE)], RuleNLI(ALWAYS))
    assert r["verification_status"] == UNSUPPORTED and r["unsupported_reason"] == "unverifiable"
    assert r["claim_type"] == "order_attribution"
    assert r["order_attribution"]["result"] == "not_established"
    assert r["order_attribution"]["credited_to"] == [DKB]
    assert any("does not show that" in m and "Rs. 20,000" in m for m in r["missing_facts"])


def test_the_same_order_described_as_recounted_is_verified_normally():
    claim = ("D.K. Basu v. State of West Bengal recounts an earlier case in which the convicted respondents were "
             "fined Rs. 20,000 to Rs. 50,000, the fine to be paid to the heirs of Nathu Banjara [1].")
    [r] = verify(claim, [passage(1, DKB_NATHU, DKB, DKB_DATE)], RuleNLI(ALWAYS))
    assert r["verification_status"] == SUPPORTED
    assert "order_attribution" not in r


def test_a_judgments_own_order_is_supported():
    claim = "In Rudul Sah v. State of Bihar the Supreme Court ordered the State to pay a further sum of Rs. 30,000 [1]."
    [r] = verify(claim, [passage(1, RUDUL_ORDER, RUDUL, RUDUL_DATE)], RuleNLI(ALWAYS))
    assert r["verification_status"] == SUPPORTED
    assert r["order_attribution"]["result"] == "own_order"
    assert r["order_attribution"]["evidence"][0]["kind"] == orders.OWN_ORDER


def test_an_amount_already_paid_is_not_an_order_of_the_judgment():
    [r] = verify("The Supreme Court ordered the State to pay Rs. 5,000 to Rudul Sah [1].",
                 [passage(1, RUDUL_ORDER, RUDUL, RUDUL_DATE)], RuleNLI(ALWAYS))
    assert r["verification_status"] == UNSUPPORTED and r["unsupported_reason"] == "unverifiable"
    # Stating both amounts correctly is fine.
    [ok] = verify("The Supreme Court ordered the State to pay a further Rs. 30,000 in addition to the Rs. 5,000 "
                  "already paid [1].", [passage(1, RUDUL_ORDER, RUDUL, RUDUL_DATE)], RuleNLI(ALWAYS))
    assert ok["verification_status"] == SUPPORTED


def test_an_amount_mentioned_without_an_order_cannot_become_one():
    claim = "In Arnesh Kumar v. State of Bihar, the Court ordered the payment of Rupees eight lacs [1]."
    [r] = verify(claim, [passage(1, ARNESH_DEMAND, ARNESH, ARNESH_DATE)], RuleNLI(ALWAYS))
    assert r["verification_status"] == UNSUPPORTED and r["unsupported_reason"] == "unverifiable"
    assert any("asked for, claimed or demanded" in m for m in r["missing_facts"])


def test_another_cases_award_is_not_the_recounting_judgments_award():
    claim = ("In D.K. Basu v. State of West Bengal, the Supreme Court awarded damages against the State to the "
             "mother of a young man beaten to death in police custody [1].")
    [r] = verify(claim, [passage(1, DKB_NILABATI, DKB, DKB_DATE)], RuleNLI(ALWAYS))
    assert r["verification_status"] == UNSUPPORTED and r["unsupported_reason"] == "unverifiable"
    # Crediting the case that made the award is not affected.
    [ok] = verify("In Nilabati Behera v. State of Orissa, the Supreme Court awarded damages against the State [1].",
                  [passage(1, DKB_NILABATI, DKB, DKB_DATE)], RuleNLI(ALWAYS))
    assert ok["verification_status"] == SUPPORTED


def test_another_courts_order_is_not_this_judgments_order():
    claim = "The Supreme Court directed the State to pay Rs. 50,000 to the widow [1]."
    [r] = verify(claim, [passage(1, HIGH_COURT_ORDER, "State v. Widow (constructed)", "2000-01-01")],
                 RuleNLI(ALWAYS))
    assert r["verification_status"] == UNSUPPORTED
    assert any("another court" in m for m in r["missing_facts"])


def test_an_amount_retrieved_correctly_but_credited_to_the_wrong_judgment():
    claim = "In D.K. Basu v. State of West Bengal the Supreme Court ordered the State to pay Rs. 30,000 [2]."
    [r] = verify(claim, [passage(1, SAFEGUARDS, DKB, DKB_DATE), passage(2, RUDUL_ORDER, RUDUL, RUDUL_DATE)],
                 RuleNLI(ALWAYS))
    assert r["verification_status"] == UNSUPPORTED and r["unsupported_reason"] == "unverifiable"
    assert any("only in passages of another judgment" in m for m in r["missing_facts"])


def test_claims_that_assert_no_order_are_untouched():
    """Phase 2 attribution and quotations keep their results."""
    [a] = verify("The safeguards for arrest were laid down in D.K. Basu v. State of West Bengal, delivered on "
                 "18 December 1996 [1].", [passage(1, SAFEGUARDS, DKB, DKB_DATE)], RuleNLI(ALWAYS))
    assert a["verification_status"] == SUPPORTED and a["claim_type"] == "attribution"
    [q] = verify('The Court stated: "the State must pay to the petitioner a further sum of Rs. 30,000" [1].',
                 [passage(1, RUDUL_ORDER, RUDUL, RUDUL_DATE)], RuleNLI(ALWAYS))
    assert "order_attribution" not in q


# ─── Retrieval and prompt ────────────────────────────────────────────────────

def test_amount_headers_tell_the_model_who_ordered_each_amount():
    assert monetary.amount_header(RUDUL_ORDER) == [
        "Amounts in this passage: Rs. 30,000: ordered by this judgment; Rs 5,000: mentioned (for example already "
        "paid or referred to), not ordered by this judgment"
    ]
    [line] = monetary.amount_header(DKB_NATHU)
    assert "earlier case or proceeding, not this judgment's order" in line
    assert monetary.amount_header(SAFEGUARDS) == []
    assert monetary.states_amount(ARNESH_DEMAND)  # amounts in words are recognised (missed before Phase 2b)


# ─── Found by replaying stored Phase 2 answer drafts (development data) ──────

# Rudul Sah, chunk 47 (the operative order, with bracketed restatements).
RUDUL_ORDER_47 = (
    "we are of the opinion that, as an interim measure, the State must pay to the petitioner a further sum of "
    "Rs. 30,000 (Rupees thirty- thousand) in addition to the sum of Rs. 5,000 (Rupees five thousand) already paid "
    "by it. The amount shall be paid within two weeks from today."
)


def test_a_bracketed_restatement_is_the_same_amount():
    """Seen in replay: "Rs. 5,000 (Rupees five‑thousand) already paid" was
    read as an order of Rs. 5,000, and "Rupees thirty‑thousand" (U+2011
    hyphen) as Rs. 30, so a correct answer was removed."""
    assert kinds(RUDUL_ORDER_47) == [(30000, orders.OWN_ORDER), (30000, orders.OWN_ORDER),
                                     (5000, orders.NOT_ORDERED), (5000, orders.NOT_ORDERED)]
    claim = ("The court directed the State of Bihar to pay the petitioner an additional sum of Rs. 30,000 (Rupees "
             "thirty‑thousand) on top of the Rs. 5,000 (Rupees five‑thousand) already paid [1].")
    assert orders.order_claim(claim).amounts == (30000, 30000)
    [r] = verify(claim, [passage(1, RUDUL_ORDER_47, RUDUL, RUDUL_DATE)], RuleNLI(ALWAYS))
    assert r["order_attribution"]["result"] == "own_order"
    assert r["verification_status"] != UNSUPPORTED  # PARTIAL here: "State of Bihar" is not in this excerpt


def test_general_discussion_of_compensation_does_not_remove_a_claim():
    """Seen in replay: "it granted compensation for the petitioner's illegal
    detention" was removed because its passages discuss compensation in
    general ("unclear"). Only a passage showing the order was another case's
    or another court's removes a claim without an amount."""
    discussion = ("He contends that he is entitled to be compensated for his illegal detention and that we ought to "
                  "pass appropriate order for the payment of compensation in this Habeas Corpus petition itself. "
                  "We cannot resist this argument.")
    [r] = verify("Accordingly, the Court granted compensation for the petitioner's illegal detention [1].",
                 [passage(1, discussion, RUDUL, RUDUL_DATE)], RuleNLI(ALWAYS))
    assert r["verification_status"] == SUPPORTED
    assert "order_attribution" not in r


async def test_amount_evidence_prefers_a_judgments_own_order():
    docs = {("A", 0): "the court discussed compensation for the illegal detention of the petitioner",
            ("A", 1): DKB_NATHU, ("A", 2): HIGH_COURT_ORDER, ("A", 3): RUDUL_ORDER}
    rag = _pipeline(Store(docs), [])
    # The reranker prefers the recounted and the other court's order passages.
    rag._reranker = FixedReranker(lambda q, d: 0.9 if d is DKB_NATHU else 0.8 if d is HIGH_COURT_ORDER else 0.1)
    keys = list(docs)
    fused = [docs[k] for k in keys]
    meta = [{"case_id": c, "chunk_index": i, "case_name": c} for c, i in keys]
    context, citations, passages = ["[Document 1]"], [{"chunk_id": "A__chunk_0", "rank": 1}], [(1, fused[0], meta[0])]
    assert await rag._add_amount_evidence("What compensation was ordered?", fused, meta, [(0, 0.95)],
                                          context, citations, passages)
    assert [c["chunk_id"] for c in citations[1:]] == ["A__chunk_3", "A__chunk_1"]
    assert "Amounts in this passage: Rs. 30,000: ordered by this judgment" in context[1]
    assert "not this judgment's order" in context[2]


def test_every_context_document_carries_the_amount_header():
    from app.services.ai.rag_pipeline import RAGPipeline

    src = inspect.getsource(RAGPipeline)
    # run() and stream() top passages, temporal evidence, amount evidence.
    assert src.count("*monetary.amount_header(doc)") == 4


def test_the_answer_prompt_says_recounted_orders_belong_to_their_own_case():
    system = " ".join(prompt_templates.LEGAL_QA_SYSTEM.split())
    assert "belongs to that case or court, not to the judgment the passage comes from" in system
    assert '"Amounts in this passage" line' in system
    assert "If you cannot tell which court or case made an order, say so" in system


# ─── Phase 2b follow-up 1: negated order claims are not order claims ─────────
# New examples (not the live-validation questions). Negative statements are
# left to the verifier's negative-statement rule.

@pytest.mark.parametrize("claim", [
    "The Supreme Court did not order the State to pay Rs. 20,000 to the heirs.",
    "The Court didn't direct any payment of compensation.",
    "The Court never directed payment of the fine to the heirs.",
    "No compensation was awarded to the widow.",
    "The amount of Rs. 2 lacs was not ordered by this judgment.",
    "No order for payment of Rs. 10,000 was made.",
    "The Court declined to award damages and refused to order any payment.",
    "Rupees eight lacs was never ordered to be paid by anyone.",
])
def test_negated_order_claims_are_not_order_claims(claim):
    assert orders.order_claim(claim) is None


@pytest.mark.parametrize("claim,amounts", [
    # A "not" that does not govern the order verb does not hide the order.
    ("The State, which had not paid anything, was ordered to pay Rs. 30,000.", (30000,)),
    ("The Court did not accept the State's objection and ordered it to pay Rs. 30,000.", (30000,)),
    # Mixed: only the amount under the affirmative order is asserted.
    ("The Court did not order Rs. 5,000 but directed the State to pay a further Rs. 30,000.", (30000,)),
])
def test_affirmative_orders_next_to_a_negation_are_still_checked(claim, amounts):
    oc = orders.order_claim(claim)
    assert oc is not None and oc.amounts == amounts


def test_a_negated_claim_never_gets_an_order_attribution_verdict():
    """Before the follow-up, "did not order … Rs. X" was checked as if it
    asserted the order, and was given an "order not established" reason."""
    [r] = verify("In Arnesh Kumar v. State of Bihar, the court did not order anyone to pay the Rupees eight lacs [1].",
                 [passage(1, ARNESH_DEMAND, ARNESH, ARNESH_DATE)], RuleNLI(ALWAYS))
    assert "order_attribution" not in r
    assert not any("does not show that" in m for m in r.get("missing_facts") or [])
    [r] = verify("D.K. Basu v. State of West Bengal never directed payment of the Rs. 20,000 fine [1].",
                 [passage(1, DKB_NATHU, DKB, DKB_DATE)], RuleNLI(ALWAYS))
    assert "order_attribution" not in r


def test_negation_does_not_hide_a_misattributed_affirmative_order():
    claim = ("In D.K. Basu v. State of West Bengal, the Court did not accept the defence and ordered a fine of "
             "Rs. 20,000 to be paid to the heirs of Nathu Banjara [1].")
    [r] = verify(claim, [passage(1, DKB_NATHU, DKB, DKB_DATE)], RuleNLI(ALWAYS))
    assert r["verification_status"] == UNSUPPORTED and r["order_attribution"]["result"] == "not_established"


# ─── Phase 2b follow-up 2: "issued" / "made an order" ────────────────────────

@pytest.mark.parametrize("claim,amounts", [
    ("The Supreme Court issued an order for payment of Rs. 30,000 to the petitioner.", (30000,)),
    ("The Court made an order for payment of compensation of Rs. 30,000.", (30000,)),
    ("An order for payment of Rs. 30,000 was issued by the Court.", (30000,)),
    ("The Court made an award of damages against the State.", ()),
])
def test_issued_or_made_an_order_for_payment_is_an_order_claim(claim, amounts):
    oc = orders.order_claim(claim)
    assert oc is not None and oc.amounts == amounts


@pytest.mark.parametrize("claim", [
    "The Court issued notice to the State of Bihar.",                       # no order as the object
    "The Court issued guidelines on arrest and detention.",                  # no order, no money
    "The Court made observations about compensation in custodial deaths.",   # "made" without an order
    "The petitioner made a claim for compensation.",                         # a request, not an order
    "The Court made an order releasing the petitioner.",                     # an order, but not for money
])
def test_issued_or_made_without_a_money_order_is_not_an_order_claim(claim):
    assert orders.order_claim(claim) is None


def test_making_an_order_counts_as_own_only_in_this_courts_present_operative_voice():
    """Positive: present operative voice of this court. Negative: the same
    verbs in past or passive narration, or another court's order."""
    assert kinds("We accordingly make an order for payment of Rs. 10,000 to the petitioner.") == [
        (10000, orders.OWN_ORDER)]
    assert kinds("This Court hereby issues a direction for payment of Rs. 10,000 to the widow.") == [
        (10000, orders.OWN_ORDER)]
    assert kinds("This Court had made an order for payment of Rs. 10,000 in an earlier petition.") == [
        (10000, orders.RECOUNTED)]
    assert kinds("An order for payment of Rs. 10,000 was issued in that case.") == [(10000, orders.RECOUNTED)]
    assert kinds("An order for payment of Rs. 10,000 was issued by the High Court.") == [(10000, orders.OTHER_COURT)]


def test_issued_order_is_verified_against_the_judgments_own_wording():
    """"Issued" is recognised only as a claim; whether this judgment itself
    made the order is still decided by its passages' operative wording."""
    own = "In Rudul Sah v. State of Bihar, the Supreme Court issued an order for payment of a further Rs. 30,000 [1]."
    [r] = verify(own, [passage(1, RUDUL_ORDER, RUDUL, RUDUL_DATE)], RuleNLI(ALWAYS))
    assert r["order_attribution"]["result"] == "own_order" and r["verification_status"] == SUPPORTED
    recounted = ("In D.K. Basu v. State of West Bengal, the Supreme Court made an order for payment of Rs. 20,000 "
                 "to the heirs of Nathu Banjara [1].")
    [r] = verify(recounted, [passage(1, DKB_NATHU, DKB, DKB_DATE)], RuleNLI(ALWAYS))
    assert r["verification_status"] == UNSUPPORTED and r["order_attribution"]["result"] == "not_established"
