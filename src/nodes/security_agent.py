"""
nodes/security_agent.py — Security Agent Node (Real).

Runs Semgrep on all changed source files.
For each finding, retrieves surrounding code context and uses the LLM to
enrich the finding with a plain-English explanation, suggested fix, and confidence level.
Falls back to LLM security review if Semgrep is not available.
"""

from __future__ import annotations

import logging
import shutil
from typing import Literal

from pydantic import BaseModel, Field

from src.language_profiles import get_language_profile
from src.llm import get_llm
from src.state import Finding, ReviewState
from src.tools.github_client import fetch_file_content
from src.tools.llm_fallback import security_review
from src.tools.semgrep_runner import run_semgrep

logger = logging.getLogger(__name__)


# ──────────────────────────────────────────────
# Pydantic schema for Semgrep enrichment
# ──────────────────────────────────────────────

class FindingEnrichment(BaseModel):
    """Enriches a raw tool finding with LLM explanation and suggested fix."""

    confidence: Literal["high", "medium", "low"] = Field(
        description="Confidence in this finding being a real security issue. Cap at medium if there is ambiguity."
    )
    message: str = Field(
        description="A clear, plain-English explanation of why this is a security risk and how it can be exploited."
    )
    suggested_fix: str | None = Field(
        default=None,
        description="A concrete code suggestion or step-by-step fix instructions."
    )


def enrich_semgrep_finding(
    file_path: str,
    line: int | None,
    original_message: str,
    code_context: str,
    language: str,
) -> FindingEnrichment:
    """Use the LLM to explain and fix a Semgrep violation using surrounding code context."""
    llm = get_llm()
    structured_llm = llm.with_structured_output(FindingEnrichment)

    system_prompt = (
        "You are an expert security engineer and code reviewer.\n"
        "You are given a security warning from a static analysis tool (Semgrep) "
        "and the surrounding code context. Your job is to:\n"
        "1. Evaluate if it's a real issue or a false positive.\n"
        "2. Rewrite the message to be clear, professional, and explain the threat model.\n"
        "3. Provide a concrete suggested fix if possible.\n"
        "4. Determine your confidence (high/medium/low)."
    )

    user_prompt = (
        f"File: {file_path}\n"
        f"Language: {language}\n"
        f"Line: {line}\n"
        f"Original Tool Message: {original_message}\n\n"
        f"Surrounding Code Context:\n"
        f"```\n{code_context}\n```\n"
    )

    try:
        return structured_llm.invoke([
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ])
    except Exception as e:
        logger.error("[security_agent] Enrichment LLM call failed: %s", e)
        # Safe fallback
        return FindingEnrichment(
            confidence="medium",
            message=original_message,
            suggested_fix=None,
        )


def security_agent_node(state: ReviewState) -> dict:
    """
    Real implementation of the Security Agent node.
    """
    raw_files = state.get("raw_files", [])
    owner = state.get("owner", "")
    repo = state.get("repo", "")
    commit_id = state.get("commit_id", "")
    use_strict = state.get("use_strict_semgrep", False)

    security_findings: list[Finding] = []

    # Filter out files without patches
    files_to_scan = [f.get("filename", "") for f in raw_files if f.get("filename") and f.get("patch")]
    if not files_to_scan:
        logger.info("[security_agent] No files to scan.")
        return {"security_findings": []}

    # 1. Run Semgrep if installed
    semgrep_installed = shutil.which("semgrep") is not None

    if semgrep_installed:
        logger.info("[security_agent] Running Semgrep on files: %s", files_to_scan)
        raw_findings = run_semgrep(files_to_scan, strict=use_strict)

        for rf in raw_findings:
            file_path = rf["file"]
            line = rf["line"]
            lang_name = get_language_profile(file_path).name

            # Fetch surrounding context
            code_context = ""
            if line is not None:
                full_content = fetch_file_content(owner, repo, file_path, commit_id)
                if full_content:
                    lines = full_content.splitlines()
                    # 1-indexed line number index
                    idx = line - 1
                    start_idx = max(0, idx - 5)
                    end_idx = min(len(lines), idx + 6)
                    code_context = "\n".join(lines[start_idx:end_idx])
                else:
                    logger.debug("[security_agent] Could not fetch file content for %s", file_path)

            # Enrich finding
            logger.info("[security_agent] Enriching Semgrep finding at %s:%s", file_path, line)
            enrichment = enrich_semgrep_finding(
                file_path=file_path,
                line=line,
                original_message=rf["message"],
                code_context=code_context,
                language=lang_name,
            )

            security_findings.append(
                Finding(
                    file=file_path,
                    line=line,
                    side="RIGHT",
                    category="security",
                    severity=rf["severity"],
                    confidence=enrichment.confidence,
                    message=enrichment.message,
                    suggested_fix=enrichment.suggested_fix,
                    source_tool="semgrep",
                    language=lang_name,
                    used_fallback=False,
                )
            )

        # For unknown/unsupported files, we should also run LLM fallback security review to ensure full coverage
        for f in raw_files:
            filename = f.get("filename", "")
            patch = f.get("patch", "")
            if filename and patch:
                profile = get_language_profile(filename)
                if profile.name == "unknown":
                    logger.info("[security_agent] Unsupported language for file %s. Running fallback LLM security review.", filename)
                    fallback_findings = security_review(patch, file_path=filename, language=profile.name)
                    security_findings.extend(fallback_findings)

    else:
        # 2. Fall back to LLM security review for all files
        logger.warning("[security_agent] Semgrep not installed. Falling back to LLM security review for all files.")
        for f in raw_files:
            filename = f.get("filename", "")
            patch = f.get("patch", "")
            if filename and patch:
                profile = get_language_profile(filename)
                fallback_findings = security_review(patch, file_path=filename, language=profile.name)
                security_findings.extend(fallback_findings)

    logger.info("[security_agent] Finished security scan. Generated %d findings.", len(security_findings))
    return {"security_findings": security_findings}
