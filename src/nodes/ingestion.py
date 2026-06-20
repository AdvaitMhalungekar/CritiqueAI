"""
nodes/ingestion.py — Ingestion Node (Real).

Fetches PR metadata, changed files, and the HEAD commit ID from GitHub,
then parses the patch strings into ParsedHunk objects.
"""

from __future__ import annotations

import re
import logging
from urllib.parse import urlparse

from src.state import ReviewState
from src.tools.diff_parser import parse_all_patches
from src.tools.github_client import fetch_pr_files

logger = logging.getLogger(__name__)


def ingestion_node(state: ReviewState) -> dict:
    """
    Ingest PR metadata and files from GitHub.

    Fetches the list of changed files and HEAD commit SHA using PyGithub.
    Parses the unidiff patch for each file into ParsedHunks for comment line validation.
    """
    owner = state.get("owner")
    repo = state.get("repo")
    pr_number = state.get("pr_number")
    pr_url = state.get("pr_url")

    # If identifiers are missing from the state, dynamically parse them from pr_url
    if (not owner or not repo or not pr_number) and pr_url:
        try:
            parsed = urlparse(pr_url)
            if parsed.netloc in ("github.com", "www.github.com"):
                match = re.match(r"^/([^/]+)/([^/]+)/pull/(\d+)", parsed.path)
                if match:
                    parsed_owner, parsed_repo, parsed_pr_num = match.groups()
                    owner = parsed_owner
                    repo = parsed_repo
                    pr_number = int(parsed_pr_num)
                    logger.info(
                        "[ingestion] Parsed missing identifiers from URL: owner=%s, repo=%s, pr_number=%d",
                        owner,
                        repo,
                        pr_number,
                    )
        except Exception as e:
            logger.warning("[ingestion] Failed to parse pr_url '%s': %s", pr_url, e)

    if not owner or not repo or not pr_number:
        raise ValueError(
            f"Missing required PR identifiers in state: owner={owner}, repo={repo}, pr_number={pr_number}. "
            f"Provide a valid 'pr_url' (e.g., https://github.com/owner/repo/pull/1)"
        )

    logger.info("[ingestion] Running real ingestion node for %s/%s#%d", owner, repo, pr_number)

    # 1. Fetch files and commit ID from GitHub API
    commit_id, raw_files = fetch_pr_files(owner, repo, pr_number)

    # 2. Parse all patch fields into ParsedHunk structures
    parsed_hunks = parse_all_patches(raw_files)

    logger.info(
        "[ingestion] Successfully ingested %d files (parsed %d hunks) at commit %s",
        len(raw_files),
        len(parsed_hunks),
        commit_id,
    )

    return {
        "owner": owner,
        "repo": repo,
        "pr_number": pr_number,
        "commit_id": commit_id,
        "raw_files": raw_files,
        "parsed_hunks": parsed_hunks,
    }

