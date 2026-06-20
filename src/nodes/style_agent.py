"""
nodes/style_agent.py — Style Agent Node (Real).

Dispatches files to per-language linters (Ruff, ESLint, Go vet/staticcheck).
Falls back gracefully to LLM-based style review when tools are not available or not configured.
"""

from __future__ import annotations

import logging
import os
import shutil

from src.language_profiles import get_language_profile
from src.state import Finding, ReviewState
from src.tools.eslint_runner import has_eslint_config, run_eslint
from src.tools.go_vet_runner import run_go_vet
from src.tools.llm_fallback import style_review
from src.tools.ruff_runner import run_ruff

logger = logging.getLogger(__name__)


def style_agent_node(state: ReviewState) -> dict:
    """
    Real implementation of the Style Agent node.

    Dispatches each changed file to its respective linter:
      - Python → Ruff
      - JS/TS → ESLint (if configured, else LLM fallback)
      - Go → Go vet/staticcheck (if toolchain present, else LLM fallback)
      - Unknown → LLM fallback
    """
    raw_files = state.get("raw_files", [])
    file_language_map = state.get("file_language_map", {})
    style_findings: list[Finding] = []

    logger.info("[style_agent] Running real style agent node for %d files", len(raw_files))

    for f in raw_files:
        filename = f.get("filename", "")
        patch = f.get("patch", "")
        if not filename or not patch:
            continue

        # Get language profile
        lang_name = file_language_map.get(filename) or get_language_profile(filename).name
        profile = get_language_profile(filename)

        logger.debug("[style_agent] Processing file %s (lang: %s, linter: %s)", filename, lang_name, profile.linter)

        findings_for_file = []

        if profile.linter == "ruff":
            if shutil.which("ruff"):
                violations = run_ruff(filename)
                for v in violations:
                    # Determine severity based on Ruff rule prefix
                    code = v.get("code", "")
                    severity = "low"
                    if code.startswith("F") or code.startswith("E9"):
                        severity = "medium"  # logic errors/syntax errors

                    findings_for_file.append(
                        Finding(
                            file=filename,
                            line=v.get("line"),
                            side="RIGHT",
                            category="style",
                            severity=severity,
                            confidence="high",
                            message=v.get("message", ""),
                            suggested_fix=v.get("fix_suggestion"),
                            source_tool="ruff",
                            language=lang_name,
                            used_fallback=False,
                        )
                    )
            else:
                logger.warning("[style_agent] Ruff binary not found on PATH. Falling back to LLM review for %s.", filename)
                findings_for_file = style_review(patch, file_path=filename, language=lang_name)

        elif profile.linter == "eslint":
            if has_eslint_config(os.path.dirname(filename) or ".") and shutil.which("npx"):
                violations = run_eslint(filename)
                for v in violations:
                    findings_for_file.append(
                        Finding(
                            file=filename,
                            line=v.get("line"),
                            side="RIGHT",
                            category="style",
                            severity="low",  # Default style severity
                            confidence="high",
                            message=v.get("message", ""),
                            suggested_fix=v.get("fix_suggestion"),
                            source_tool="eslint",
                            language=lang_name,
                            used_fallback=False,
                        )
                    )
            else:
                logger.info("[style_agent] ESLint not configured or npx missing. Falling back to LLM review for %s.", filename)
                findings_for_file = style_review(patch, file_path=filename, language=lang_name)

        elif profile.linter == "go_vet":
            if shutil.which("go") or shutil.which("staticcheck"):
                violations = run_go_vet(filename)
                for v in violations:
                    findings_for_file.append(
                        Finding(
                            file=filename,
                            line=v.get("line"),
                            side="RIGHT",
                            category="style",
                            severity="medium",  # go vet findings are usually correctness issues
                            confidence="high",
                            message=v.get("message", ""),
                            suggested_fix=None,
                            source_tool="staticcheck" if v.get("code") == "SA" else "go_vet",
                            language=lang_name,
                            used_fallback=False,
                        )
                    )
            else:
                logger.info("[style_agent] Go toolchain / staticcheck missing. Falling back to LLM review for %s.", filename)
                findings_for_file = style_review(patch, file_path=filename, language=lang_name)

        else:
            # profile.linter == "none" or unknown language
            logger.info("[style_agent] No native linter. Running LLM style review for %s.", filename)
            findings_for_file = style_review(patch, file_path=filename, language=lang_name)

        style_findings.extend(findings_for_file)

    logger.info("[style_agent] Finished. Produced %d findings", len(style_findings))
    return {"style_findings": style_findings}

