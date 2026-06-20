"""
nodes/comment_mapper.py — Comment Mapper Node (STUB).

Validates (file, line) pairs against ParsedHunk data; produces GitHub comment dicts.
STUB: converts all findings with non-None line numbers to comment dicts.
Real implementation: Step 9.
"""

from __future__ import annotations

import logging

from src.config import OUT_OF_DIFF_COMMENT_STRATEGY
from src.state import Finding, ParsedHunk, ReviewState

logger = logging.getLogger(__name__)


def comment_mapper_node(state: ReviewState) -> dict:
    """
    STUB: Maps findings to GitHub comment dicts.
    Real implementation validates each line against ParsedHunk.commentable_lines.
    """
    logger.info("[comment_mapper] STUB node running (strategy: %s)", OUT_OF_DIFF_COMMENT_STRATEGY)

    all_findings: list[Finding] = state.get("all_findings", [])
    parsed_hunks: list[ParsedHunk] = state.get("parsed_hunks", [])

    # Build a lookup: filename → set of commentable lines
    commentable: dict[str, set[int]] = {}
    for hunk in parsed_hunks:
        commentable[hunk.file] = hunk.commentable_lines

    github_comments = []
    skipped = 0

    for finding in all_findings:
        if finding.line is None:
            # No specific line — will appear only in the review summary body
            skipped += 1
            continue

        valid_lines = commentable.get(finding.file, set())
        if finding.line not in valid_lines:
            # Out-of-diff: drop per OUT_OF_DIFF_COMMENT_STRATEGY = 'drop'
            logger.debug(
                "[comment_mapper] Dropping out-of-diff finding: %s:%s (valid lines: %s)",
                finding.file,
                finding.line,
                sorted(valid_lines)[:10],
            )
            skipped += 1
            continue

        body = f"**[{finding.category.upper()} / {finding.severity.upper()}]** "
        body += f"*(source: {finding.source_tool}"
        if finding.used_fallback:
            body += ", ⚠️ LLM-fallback — lower confidence"
        body += f", language: {finding.language})*\n\n"
        body += finding.message
        if finding.suggested_fix:
            body += f"\n\n**Suggested fix:** {finding.suggested_fix}"

        github_comments.append({
            "path": finding.file,
            "line": finding.line,
            "side": finding.side,
            "body": body,
        })

    logger.info(
        "[comment_mapper] STUB produced %d inline comments, %d dropped (no line or out-of-diff)",
        len(github_comments),
        skipped,
    )

    return {"github_comments": github_comments}
