"""Deterministic analysis used by the Phase 6 agents.

Every module here is a pure function of its inputs: no database, no network,
no LLM. Agents call these to compute budget eligibility, review quality and
ranking, so the numbers behind a recommendation are reproducible and testable,
and the model is left to write prose over facts it cannot alter.
"""
