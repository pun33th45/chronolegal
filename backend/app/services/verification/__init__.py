"""Claim-level evidence verification (Module C).

* claims    — split a generated answer into atomic factual claims
* nli       — NLI cross-encoder (entailment / contradiction / neutral)
* verifier  — match each claim to the retrieved passages, classify it
              SUPPORTED / PARTIALLY_SUPPORTED / UNSUPPORTED, and correct
              the answer
"""
