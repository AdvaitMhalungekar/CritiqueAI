"""
nodes/coverage_agent.py — Test Coverage Agent Node (Real).

Uses tree-sitter AST to extract function definitions from changed source files.
Queries the GitHub Search API for test files matching language patterns.
Checks if the function names are referenced in the test files.
If functions lack test references, calls the LLM to generate coverage findings with sample test cases.
"""

from __future__ import annotations

import logging
from typing import Literal

from pydantic import BaseModel, Field

from src.language_profiles import get_language_profile
from src.llm import get_llm
from src.state import Finding, ReviewState
from src.tools.ast_utils import extract_functions, parse_file
from src.tools.github_client import fetch_file_content, search_repo_files
from src.tools.llm_fallback import coverage_review

logger = logging.getLogger(__name__)


# ──────────────────────────────────────────────
# Pydantic schema for Coverage findings
# ──────────────────────────────────────────────

class ASTCoverageFinding(BaseModel):
    function_name: str = Field(description="Name of the untested function.")
    line: int | None = Field(
        default=None,
        description="Line number in the new file where the function is defined."
    )
    severity: Literal["critical", "high", "medium", "low", "info"] = Field(
        description="Severity of the missing test coverage."
    )
    message: str = Field(
        description="Explanation of why this function needs tests and what scenarios should be verified."
    )
    suggested_fix: str | None = Field(
        default=None,
        description="A concrete example of a unit test for this function."
    )


class ASTCoverageFindingsList(BaseModel):
    findings: list[ASTCoverageFinding] = Field(default_factory=list)


def run_ast_coverage_review(
    patch: str,
    file_path: str,
    language: str,
    uncovered_functions: list[str],
) -> list[Finding]:
    """Use LLM to generate detailed test coverage findings for uncovered functions."""
    llm = get_llm()
    structured_llm = llm.with_structured_output(ASTCoverageFindingsList)

    system_prompt = (
        "You are an expert QA and test coverage engineer.\n"
        "You are given a git diff patch and a list of functions that do NOT appear to "
        "have any unit tests in the codebase.\n"
        "Your job is to generate test coverage findings detailing:\n"
        "1. What unit test cases are needed for each function.\n"
        "2. Suggest a mock unit test code structure.\n"
        "3. Determine severity (medium/low based on function complexity)."
    )

    user_prompt = (
        f"File: {file_path}\n"
        f"Language: {language}\n"
        f"Untested Functions: {uncovered_functions}\n\n"
        f"Git Diff Patch:\n"
        f"```diff\n{patch}\n```\n"
    )

    try:
        response: ASTCoverageFindingsList = structured_llm.invoke([
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ])
    except Exception as e:
        logger.error("[coverage_agent] LLM coverage review failed: %s", e)
        return []

    findings = []
    for lf in response.findings:
        findings.append(
            Finding(
                file=file_path,
                line=lf.line,
                side="RIGHT",
                category="test_coverage",
                severity=lf.severity,
                confidence="medium",
                message=lf.message,
                suggested_fix=lf.suggested_fix,
                source_tool="llm-reasoning",
                language=language,
                used_fallback=False,
            )
        )
    return findings


def coverage_agent_node(state: ReviewState) -> dict:
    """
    Real implementation of the Test Coverage Agent node.
    """
    raw_files = state.get("raw_files", [])
    owner = state.get("owner", "")
    repo = state.get("repo", "")
    commit_id = state.get("commit_id", "")

    coverage_findings: list[Finding] = []

    logger.info("[coverage_agent] Running coverage agent on %d files", len(raw_files))

    for f in raw_files:
        filename = f.get("filename", "")
        patch = f.get("patch", "")
        if not filename or not patch:
            continue

        profile = get_language_profile(filename)

        # Skip testing coverage on test files themselves
        is_test_file = False
        import os
        import fnmatch
        for pattern in profile.test_file_patterns:
            if fnmatch.fnmatch(os.path.basename(filename), pattern):
                is_test_file = True
                break

        if is_test_file:
            logger.debug("[coverage_agent] Skipping test file: %s", filename)
            continue

        # 1. Try AST + search approach if grammar is available
        tree = None
        content = None
        if profile.tree_sitter_grammar:
            content = fetch_file_content(owner, repo, filename, commit_id)
            if content:
                tree = parse_file(content, profile.name)

        if tree and content:
            # Extract function names defined in the new file
            func_names = extract_functions(tree, content)
            if not func_names:
                logger.debug("[coverage_agent] No functions defined in %s", filename)
                continue

            # Find test files in the repository
            test_files: list[str] = []
            for pattern in profile.test_file_patterns:
                matched_files = search_repo_files(owner, repo, pattern, commit_id)
                test_files.extend(matched_files)

            # De-duplicate test files
            test_files = list(set(test_files))
            logger.debug("[coverage_agent] Found test files for language %s: %s", profile.name, test_files)

            # Load content of up to 5 test files to check references
            test_contents: list[str] = []
            for tf in test_files[:5]:
                tf_content = fetch_file_content(owner, repo, tf, commit_id)
                if tf_content:
                    test_contents.append(tf_content)

            # Check coverage (simple string matching for function references in test content)
            uncovered_funcs: list[str] = []
            for fn in func_names:
                covered = False
                for tc in test_contents:
                    if fn in tc:
                        covered = True
                        break
                if not covered:
                    uncovered_funcs.append(fn)

            if uncovered_funcs:
                logger.info(
                    "[coverage_agent] Found %d uncovered functions in %s. Running LLM review.",
                    len(uncovered_funcs),
                    filename,
                )
                findings = run_ast_coverage_review(
                    patch=patch,
                    file_path=filename,
                    language=profile.name,
                    uncovered_functions=uncovered_funcs,
                )
                coverage_findings.extend(findings)
            else:
                logger.debug("[coverage_agent] All %d functions in %s referenced in tests", len(func_names), filename)

        else:
            # 2. Fall back to LLM coverage review
            logger.info("[coverage_agent] AST unavailable or unknown language for %s. Running fallback LLM coverage review.", filename)
            findings = coverage_review(patch, file_path=filename, language=profile.name)
            coverage_findings.extend(findings)

    logger.info("[coverage_agent] Finished coverage review. Produced %d findings", len(coverage_findings))
    return {"coverage_findings": coverage_findings}

