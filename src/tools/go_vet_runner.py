"""
tools/go_vet_runner.py — Runs staticcheck or go vet on Go files and parses compiler-like text output.
"""

from __future__ import annotations

import logging
import os
import re
import shutil
import subprocess

logger = logging.getLogger(__name__)


def run_go_vet(file_path: str) -> list[dict]:
    """
    Run staticcheck or go vet on the Go package containing the file,
    then filter results to only include findings for the given file_path.

    Returns:
        A list of dicts representing raw violations, each containing keys:
        - file: file path
        - line: 1-indexed line number (int)
        - column: 1-indexed column number (int) or None
        - code: rule code (str, e.g. 'govet' or 'SA1015')
        - message: lint error message (str)
        - fix_suggestion: optional suggestion text (str or None)
    """
    # Go package is typically identified by the directory containing the file
    dir_path = os.path.dirname(file_path) or "."
    abs_dir_path = os.path.abspath(dir_path)

    # 1. Decide which tool to run
    staticcheck_bin = shutil.which("staticcheck")
    go_bin = shutil.which("go")

    cmd = []
    tool_name = ""

    if staticcheck_bin:
        tool_name = "staticcheck"
        cmd = [staticcheck_bin, "./..."]
    elif go_bin:
        tool_name = "go vet"
        cmd = [go_bin, "vet", "./..."]
    else:
        logger.warning("[go_vet_runner] Neither staticcheck nor go command found on PATH.")
        return []

    logger.info("[go_vet_runner] Running %s in %s (for file %s)", tool_name, abs_dir_path, file_path)

    # 2. Execute the command
    try:
        # Both go vet and staticcheck exit with non-zero when findings are present.
        result = subprocess.run(
            cmd,
            cwd=abs_dir_path,
            capture_output=True,
            text=True,
            check=False,
            timeout=45,
        )
    except subprocess.TimeoutExpired:
        logger.error("[go_vet_runner] Timeout running %s in %s", tool_name, abs_dir_path)
        return []
    except Exception as e:
        logger.error("[go_vet_runner] Error executing %s in %s: %s", tool_name, abs_dir_path, e)
        return []

    # Parse stderr and stdout. go vet and staticcheck print issues to stderr or stdout.
    output = result.stdout + "\n" + result.stderr
    lines = output.splitlines()

    # Match lines like:
    # main.go:10:2: message
    # path/to/file.go:10: message
    pattern = re.compile(r"^(.+?):(\d+):(?:(\d+):)?\s*(.*)$")

    parsed_violations = []

    # Get the basename or relative path of the file to match against output
    target_basename = os.path.basename(file_path)

    for line in lines:
        match = pattern.match(line.strip())
        if not match:
            continue

        file_found, line_str, col_str, msg = match.groups()

        # Check if the output is about our target file.
        # Output paths could be relative to the package directory or absolute.
        if os.path.basename(file_found) == target_basename:
            line_no = int(line_str)
            col_no = int(col_str) if col_str else None
            code = "SA" if tool_name == "staticcheck" else "govet"

            parsed_violations.append({
                "file": file_path,
                "line": line_no,
                "column": col_no,
                "code": code,
                "message": f"[{code}] {msg}",
                "fix_suggestion": None,
            })

    logger.info(
        "[go_vet_runner] Tool %s found %d violations for %s",
        tool_name,
        len(parsed_violations),
        file_path,
    )
    return parsed_violations
