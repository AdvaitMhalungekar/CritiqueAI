"""
main.py — CLI entrypoint for CodeReviewBot.

Usage:
    python main.py --pr-url https://github.com/owner/repo/pull/42

The PR URL is parsed to extract owner, repo, and PR number.
All secrets must be in .env (see .env.example).

LangSmith tracing (optional):
    Set LANGCHAIN_TRACING_V2=true and LANGCHAIN_API_KEY in .env.
    No code changes required — LangChain reads these env vars automatically.
"""

from __future__ import annotations

import argparse
import json
import logging
import re
import sys
from urllib.parse import urlparse

from dotenv import load_dotenv

# Load .env before any src imports (src modules read env vars at import time)
load_dotenv()

# Configure logging before importing graph (graph imports trigger node imports)
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s  %(levelname)-8s  %(name)s  %(message)s",
    datefmt="%H:%M:%S",
)
logger = logging.getLogger("codereviewbot")


def parse_pr_url(pr_url: str) -> tuple[str, str, int]:
    """
    Extract (owner, repo, pr_number) from a GitHub PR URL.

    Accepts:
        https://github.com/owner/repo/pull/42
        https://github.com/owner/repo/pull/42/files

    Raises:
        ValueError if the URL doesn't match the expected pattern.
    """
    parsed = urlparse(pr_url)
    if parsed.netloc not in ("github.com", "www.github.com"):
        raise ValueError(f"Not a GitHub URL: {pr_url}")

    match = re.match(r"^/([^/]+)/([^/]+)/pull/(\d+)", parsed.path)
    if not match:
        raise ValueError(
            f"Could not parse PR URL: {pr_url}\n"
            "Expected format: https://github.com/owner/repo/pull/NUMBER"
        )

    owner, repo, pr_number_str = match.groups()
    return owner, repo, int(pr_number_str)


def run(pr_url: str) -> dict:
    """
    Main entry point — builds initial state and invokes the compiled graph.

    Args:
        pr_url: Full GitHub PR URL.

    Returns:
        Final ReviewState dict after graph execution.
    """
    from src.graph import app  # import here so logging is configured first

    owner, repo, pr_number = parse_pr_url(pr_url)

    logger.info("=" * 60)
    logger.info("CodeReviewBot starting")
    logger.info("PR: %s", pr_url)
    logger.info("Owner: %s | Repo: %s | PR#: %d", owner, repo, pr_number)
    logger.info("=" * 60)

    initial_state = {
        "pr_url": pr_url,
        "owner": owner,
        "repo": repo,
        "pr_number": pr_number,
        # These are filled in by the Ingestion node:
        "commit_id": "",
        "raw_files": [],
        "parsed_hunks": [],
        # Triage outputs:
        "relevant_agents": [],
        "language_coverage_summary": "",
        "file_language_map": {},
        # Agent findings:
        "security_findings": [],
        "performance_findings": [],
        "style_findings": [],
        "coverage_findings": [],
        # Synthesis outputs:
        "all_findings": [],
        "escalation_count": 0,
        "needs_escalation": False,
        "use_strict_semgrep": False,
        "review_summary": "",
        "github_comments": [],
        "posted_review_url": None,
    }

    final_state = app.invoke(initial_state)

    logger.info("=" * 60)
    logger.info("CodeReviewBot completed")
    logger.info("Total findings: %d", len(final_state.get("all_findings", [])))
    logger.info("Posted review URL: %s", final_state.get("posted_review_url"))
    logger.info("=" * 60)

    return final_state


def print_final_state(state: dict) -> None:
    """Pretty-print the final state for verification."""
    print("\n" + "=" * 60)
    print("FINAL STATE SUMMARY")
    print("=" * 60)
    print(f"PR URL: {state.get('pr_url')}")
    print(f"Owner/Repo: {state.get('owner')}/{state.get('repo')}")
    print(f"PR Number: {state.get('pr_number')}")
    print(f"Commit ID: {state.get('commit_id')}")
    print(f"Escalation count: {state.get('escalation_count', 0)}")
    print(f"Posted review URL: {state.get('posted_review_url')}")
    print()
    print("Language coverage:")
    print(f"  {state.get('language_coverage_summary', 'N/A')}")
    print()
    print("Review summary:")
    print(f"  {state.get('review_summary', 'N/A')}")
    print()

    all_findings = state.get("all_findings", [])
    print(f"All findings ({len(all_findings)} total, ranked by severity):")
    for i, f in enumerate(all_findings, 1):
        fallback_marker = " [LLM-FALLBACK]" if f.used_fallback else ""
        print(
            f"  {i:2d}. [{f.severity.upper()}/{f.confidence}] {f.category} | "
            f"{f.file}:{f.line} | {f.source_tool}{fallback_marker}"
        )
        print(f"      {f.message[:80]}{'...' if len(f.message) > 80 else ''}")

    print()
    github_comments = state.get("github_comments", [])
    print(f"GitHub inline comments ({len(github_comments)} ready to post):")
    for c in github_comments:
        print(f"  {c['path']}:{c['line']} ({c['side']})")

    print("=" * 60)


def cli() -> None:
    """CLI entrypoint (also registered as console script in pyproject.toml)."""
    parser = argparse.ArgumentParser(
        description="CodeReviewBot — Agentic GitHub PR Reviewer",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "Examples:\n"
            "  python main.py --pr-url https://github.com/owner/repo/pull/42\n"
            "\n"
            "Environment variables (set in .env):\n"
            "  GITHUB_TOKEN  — GitHub Personal Access Token (required for posting)\n"
            "  GROQ_API_KEY  — Groq API key for LLM calls\n"
            "  LLM_PROVIDER  — 'groq' (default) or 'gemini'\n"
        ),
    )
    parser.add_argument(
        "--pr-url",
        required=True,
        help="Full GitHub PR URL, e.g. https://github.com/owner/repo/pull/42",
    )
    parser.add_argument(
        "--output-json",
        metavar="FILE",
        help="Write the full final state as JSON to this file (optional).",
    )

    args = parser.parse_args()

    try:
        final_state = run(args.pr_url)
        print_final_state(final_state)

        if args.output_json:
            # Serialize to JSON (Pydantic models → dicts first)
            serializable = {
                k: (
                    [f.model_dump() for f in v]
                    if isinstance(v, list) and v and hasattr(v[0], "model_dump")
                    else v
                )
                for k, v in final_state.items()
                if k not in ("parsed_hunks",)  # skip large internal objects
            }
            with open(args.output_json, "w") as fp:
                json.dump(serializable, fp, indent=2, default=str)
            logger.info("Final state written to: %s", args.output_json)

    except ValueError as e:
        logger.error("Invalid input: %s", e)
        sys.exit(1)
    except KeyboardInterrupt:
        logger.info("Interrupted by user.")
        sys.exit(0)


if __name__ == "__main__":
    cli()
