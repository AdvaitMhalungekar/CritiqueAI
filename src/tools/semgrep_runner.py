"""
tools/semgrep_runner.py — Runs Semgrep locally on a list of file paths.
Supports auto configuration and strict security audit config (for escalation).
"""

from __future__ import annotations

import json
import logging
import shutil
import subprocess

logger = logging.getLogger(__name__)


def run_semgrep(file_paths: list[str], strict: bool = False) -> list[dict]:
    """
    Run semgrep on the specified files.

    Args:
        file_paths: List of repo-relative or absolute file paths to scan.
        strict:     If True, uses --config=p/security-audit (escalation).
                    If False, uses --config=auto.

    Returns:
        A list of dicts representing raw violations, each containing keys:
        - file: file path
        - line: 1-indexed line number (int)
        - code: check ID (str)
        - message: rule description (str)
        - severity: mapped severity string (critical/high/medium/low/info)
    """
    if not file_paths:
        return []

    # 1. Check if Semgrep is installed
    semgrep_bin = shutil.which("semgrep")
    if not semgrep_bin:
        logger.warning("[semgrep_runner] Semgrep executable not found on PATH.")
        return []

    config = "p/security-audit" if strict else "auto"
    logger.info("[semgrep_runner] Running semgrep (config=%s) on %d files", config, len(file_paths))

    # 2. Prepare command
    cmd = [
        semgrep_bin,
        "scan",
        "--json",
        f"--config={config}",
    ]
    # Add files to the end
    cmd.extend(file_paths)

    try:
        # Semgrep returns:
        # - 0: ran successfully, no findings
        # - 1: ran successfully, findings found
        # - 2+: error occurred
        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            check=False,
            timeout=120,
        )
    except subprocess.TimeoutExpired:
        logger.error("[semgrep_runner] Timeout running Semgrep on files: %s", file_paths)
        return []
    except Exception as e:
        logger.error("[semgrep_runner] Error executing Semgrep: %s", e)
        return []

    # 3. Handle errors
    if result.returncode >= 2:
        logger.warning(
            "[semgrep_runner] Semgrep exited with error code %d. stderr: %s",
            result.returncode,
            result.stderr[:500],
        )
        # We can still try parsing stdout if it contains valid JSON
        if not result.stdout.strip():
            return []

    stdout = result.stdout.strip()
    if not stdout:
        return []

    try:
        data = json.loads(stdout)
    except json.JSONDecodeError as e:
        logger.warning(
            "[semgrep_runner] Failed to parse Semgrep JSON output. error: %s",
            e,
        )
        return []

    results = data.get("results", [])
    parsed_findings = []

    # Mapping: Semgrep severity to Finding severity
    # Semgrep native severities: "ERROR", "WARNING", "INFO"
    severity_map = {
        "ERROR": "high",
        "WARNING": "medium",
        "INFO": "low",
    }

    for r in results:
        path = r.get("path", "")
        start = r.get("start", {})
        line = start.get("line")
        check_id = r.get("check_id", "unknown")

        extra = r.get("extra", {})
        msg = extra.get("message", "")
        semgrep_sev = extra.get("severity", "WARNING").upper()
        severity = severity_map.get(semgrep_sev, "medium")

        parsed_findings.append({
            "file": path,
            "line": line if line is not None else None,
            "code": check_id,
            "message": msg,
            "severity": severity,
        })

    logger.info("[semgrep_runner] Found %d findings across files", len(parsed_findings))
    return parsed_findings
