"""
nodes/escalation.py — Escalation Node (STUB).

Increments escalation counter and flags Security Agent for stricter Semgrep run.
STUB: simply increments the counter and sets the strict flag.
Real implementation: Step 9.
"""

from __future__ import annotations

import logging

from src.config import MAX_ESCALATION_COUNT
from src.state import ReviewState

logger = logging.getLogger(__name__)


def escalation_node(state: ReviewState) -> dict:
    """
    STUB: Increments escalation_count and enables strict Semgrep mode.
    """
    current_count = state.get("escalation_count", 0)
    new_count = current_count + 1

    if new_count >= MAX_ESCALATION_COUNT:
        logger.warning(
            "[escalation] Hit max escalation count (%d). "
            "Could not resolve low-confidence critical finding. Proceeding to comment mapper.",
            MAX_ESCALATION_COUNT,
        )

    logger.info(
        "[escalation] Escalation %d/%d: re-running Security Agent with strict Semgrep ruleset.",
        new_count,
        MAX_ESCALATION_COUNT,
    )

    return {
        "escalation_count": new_count,
        "needs_escalation": False,  # reset; synthesis will re-evaluate after re-run
        "use_strict_semgrep": True,
        # Clear previous security findings so security agent can re-populate
        "security_findings": [],
    }
