"""
tools/eslint_runner.py — Runs ESLint linter on JS/TS files and parses JSON output.
"""

from __future__ import annotations

import json
import logging
import os
import shutil
import subprocess

logger = logging.getLogger(__name__)


def has_eslint_config(dir_path: str = ".") -> bool:
    """Check if any eslint configuration file exists in the directory or its parents."""
    # Common eslint config files
    config_filenames = [
        "eslint.config.js", "eslint.config.mjs", "eslint.config.cjs",
        "eslint.config.ts", "eslint.config.mts", "eslint.config.cts",
        ".eslintrc.js", ".eslintrc.cjs", ".eslintrc.yaml", ".eslintrc.yml",
        ".eslintrc.json", ".eslintrc"
    ]

    current_dir = os.path.abspath(dir_path)
    while True:
        # Check files
        for name in config_filenames:
            if os.path.exists(os.path.join(current_dir, name)):
                return True

        # Check package.json for eslintConfig
        package_json = os.path.join(current_dir, "package.json")
        if os.path.exists(package_json):
            try:
                with open(package_json, errors="replace") as f:
                    data = json.load(f)
                    if "eslintConfig" in data:
                        return True
            except Exception:
                pass

        parent_dir = os.path.dirname(current_dir)
        if parent_dir == current_dir:
            break
        current_dir = parent_dir

    return False


def run_eslint(file_path: str) -> list[dict]:
    """
    Run eslint via npx --format json on the specified file.

    Returns:
        A list of dicts representing raw violations, each containing keys:
        - file: file path
        - line: 1-indexed line number (int)
        - column: 1-indexed column number (int)
        - code: rule code (str, e.g. 'no-unused-vars')
        - message: lint error message (str)
        - fix_suggestion: optional suggestion text (str or None)
    """
    # 1. Guard: Check if eslint config exists
    if not has_eslint_config(os.path.dirname(file_path) or "."):
        logger.warning(
            "[eslint_runner] No ESLint configuration file found. "
            "Skipping ESLint runner for %s.",
            file_path,
        )
        return []

    # 2. Check if npx is available
    npx_bin = shutil.which("npx")
    if not npx_bin:
        logger.warning("[eslint_runner] npx executable not found on PATH.")
        return []

    logger.info("[eslint_runner] Running ESLint via npx on %s", file_path)

    # 3. Execute ESLint
    # Use shell=True on Windows if necessary, but list format with shutil.which should work.
    # We want to run: npx eslint --format json file_path
    cmd = [npx_bin, "eslint", "--format", "json", file_path]
    try:
        # Eslint returns non-zero exit code if lint errors are found.
        # We capture stdout and ignore exit code.
        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            check=False,
            timeout=30,
            shell=os.name == "nt",  # Use shell on Windows for npx
        )
    except subprocess.TimeoutExpired:
        logger.error("[eslint_runner] Timeout running ESLint on %s", file_path)
        return []
    except Exception as e:
        logger.error("[eslint_runner] Error executing ESLint on %s: %s", file_path, e)
        return []

    stdout = result.stdout.strip()
    if not stdout:
        return []

    # 4. Parse JSON output
    try:
        results = json.loads(stdout)
    except json.JSONDecodeError as e:
        logger.warning(
            "[eslint_runner] Failed to parse ESLint JSON output. stdout: %s, error: %s",
            stdout[:200],
            e,
        )
        return []

    parsed_violations = []
    # ESLint output is an array of file results
    for file_result in results:
        messages = file_result.get("messages", [])
        for msg_item in messages:
            line = msg_item.get("line")
            col = msg_item.get("column")
            code = msg_item.get("ruleId", "unknown")
            msg = msg_item.get("message", "")

            # If rule has a fix/suggestions
            fix_suggestion = None
            if msg_item.get("fix"):
                fix_suggestion = "Apply automatic fix"

            parsed_violations.append({
                "file": file_path,
                "line": line if line is not None else None,
                "column": col if col is not None else None,
                "code": code,
                "message": f"[{code}] {msg}",
                "fix_suggestion": fix_suggestion,
            })

    logger.info("[eslint_runner] Found %d violations on %s", len(parsed_violations), file_path)
    return parsed_violations
