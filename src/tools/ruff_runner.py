"""
tools/ruff_runner.py — Runs Ruff linter on a file and parses JSON output.
"""

from __future__ import annotations

import json
import logging
import shutil
import subprocess

logger = logging.getLogger(__name__)


def run_ruff(file_path: str) -> list[dict]:
    """
    Run Ruff check --format json on the specified file.

    Returns:
        A list of dicts representing raw violations, each containing keys:
        - file: file path
        - line: 1-indexed line number (int)
        - column: 1-indexed column number (int)
        - code: rule code (str, e.g. 'E501')
        - message: lint error message (str)
        - fix_suggestion: optional suggestion text (str or None)
    """
    # 1. Check if ruff is available
    ruff_bin = shutil.which("ruff")
    if not ruff_bin:
        logger.warning("[ruff_runner] Ruff executable not found on PATH.")
        return []

    logger.info("[ruff_runner] Running ruff on %s", file_path)

    # 2. Execute Ruff
    cmd = [ruff_bin, "check", "--format", "json", file_path]
    try:
        # Ruff returns non-zero exit code if violations are found.
        # We capture stdout and ignore exit code.
        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            check=False,
            timeout=30,
        )
    except subprocess.TimeoutExpired:
        logger.error("[ruff_runner] Timeout running Ruff on %s", file_path)
        return []
    except Exception as e:
        logger.error("[ruff_runner] Error executing Ruff on %s: %s", file_path, e)
        return []

    # 3. Parse JSON output
    stdout = result.stdout.strip()
    if not stdout:
        return []

    try:
        violations = json.loads(stdout)
    except json.JSONDecodeError as e:
        logger.warning(
            "[ruff_runner] Failed to parse Ruff JSON output. stdout: %s, error: %s",
            stdout[:200],
            e,
        )
        return []

    parsed_violations = []
    for v in violations:
        location = v.get("location", {})
        row = location.get("row")
        col = location.get("column")
        code = v.get("code", "unknown")
        msg = v.get("message", "")

        # Ruff sometimes provides a fix suggestion object, let's extract standard details
        fix = v.get("fix")
        fix_suggestion = None
        if fix and isinstance(fix, dict):
            description = fix.get("description")
            if description:
                fix_suggestion = f"Apply auto-fix: {description}"

        parsed_violations.append({
            "file": file_path,
            "line": row if row is not None else None,
            "column": col if col is not None else None,
            "code": code,
            "message": f"[{code}] {msg}",
            "fix_suggestion": fix_suggestion,
        })

    logger.info("[ruff_runner] Found %d violations on %s", len(parsed_violations), file_path)
    return parsed_violations
