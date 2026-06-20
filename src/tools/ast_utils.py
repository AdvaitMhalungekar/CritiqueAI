"""
tools/ast_utils.py — tree-sitter AST utilities for function extraction and performance analysis.
"""

from __future__ import annotations

import logging
from typing import Any

import tree_sitter
from tree_sitter import Language, Parser

logger = logging.getLogger(__name__)

# Cache language objects so we don't load them repeatedly
_LANGUAGES: dict[str, Language] = {}


def _get_language(grammar_name: str) -> Language | None:
    """Load and return the tree-sitter Language for the given grammar name."""
    if grammar_name in _LANGUAGES:
        return _LANGUAGES[grammar_name]

    try:
        if grammar_name == "python":
            import tree_sitter_python
            lang = Language(tree_sitter_python.language())
        elif grammar_name == "javascript":
            import tree_sitter_javascript
            lang = Language(tree_sitter_javascript.language())
        elif grammar_name == "typescript":
            import tree_sitter_typescript
            lang = Language(tree_sitter_typescript.language())
        elif grammar_name == "go":
            import tree_sitter_go
            lang = Language(tree_sitter_go.language())
        else:
            logger.warning("[ast_utils] Unsupported grammar name: %s", grammar_name)
            return None

        _LANGUAGES[grammar_name] = lang
        return lang
    except Exception as e:
        logger.error("[ast_utils] Failed to load tree-sitter grammar for %s: %s", grammar_name, e)
        return None


def parse_file(content: str, language: str) -> tree_sitter.Tree | None:
    """
    Parse file contents into a tree-sitter Tree.

    Args:
        content:  The full content of the file.
        language: The canonical language identifier (e.g. 'python', 'javascript', 'typescript', 'go').

    Returns:
        tree_sitter.Tree or None on parsing/loading failure.
    """
    # Map TS to ts grammar
    grammar_name = language
    lang = _get_language(grammar_name)
    if not lang:
        return None

    try:
        parser = Parser(lang)
        # tree-sitter parse expects bytes
        tree = parser.parse(content.encode("utf-8"))
        return tree
    except Exception as e:
        logger.error("[ast_utils] Failed to parse content for %s: %s", language, e)
        return None


def get_node_text(node: Any, content_bytes: bytes) -> str:
    """Retrieve text of a tree-sitter node using raw byte offsets."""
    return content_bytes[node.start_byte:node.end_byte].decode("utf-8", errors="replace")


def extract_functions(tree: tree_sitter.Tree, content: str) -> list[str]:
    """Extract all function/method definition names from the AST."""
    if not tree or not tree.root_node:
        return []

    names: list[str] = []
    content_bytes = content.encode("utf-8")

    function_types = {
        "function_definition",
        "function_declaration",
        "method_definition",
        "method_declaration",
        "generator_function",
        "generator_function_declaration",
    }

    def traverse(node: Any) -> None:
        if node.type in function_types:
            name_node = node.child_by_field_name("name")
            if name_node:
                names.append(get_node_text(name_node, content_bytes))
        for child in node.children:
            traverse(child)

    traverse(tree.root_node)
    return names


def get_loop_depth(tree: tree_sitter.Tree) -> int:
    """Determine the maximum loop nesting depth in the AST."""
    if not tree or not tree.root_node:
        return 0

    max_depth = 0
    loop_types = {
        "for_statement",
        "while_statement",
        "do_statement",
        "for_in_statement",
        "for_of_statement",
        "for_each_statement",
    }

    def traverse(node: Any, current_depth: int) -> None:
        nonlocal max_depth
        is_loop = node.type in loop_types
        if is_loop:
            current_depth += 1
            if current_depth > max_depth:
                max_depth = current_depth

        for child in node.children:
            traverse(child, current_depth)

    traverse(tree.root_node, 0)
    return max_depth


def find_calls_in_loops(
    tree: tree_sitter.Tree,
    content: str,
    io_keywords: list[str] | None = None,
) -> list[dict]:
    """
    Find function/method calls inside loops.
    Optionally flags them if the function name matches an I/O keyword.

    Returns:
        List of dicts:
        {
          "line": 1-indexed line number (int),
          "name": function name (str),
          "is_io": bool
        }
    """
    if not tree or not tree.root_node:
        return []

    results = []
    content_bytes = content.encode("utf-8")
    io_set = {k.lower() for k in (io_keywords or [])}

    loop_types = {
        "for_statement",
        "while_statement",
        "do_statement",
        "for_in_statement",
        "for_of_statement",
        "for_each_statement",
    }

    def traverse(node: Any, inside_loop: bool) -> None:
        is_loop = node.type in loop_types
        current_inside = inside_loop or is_loop

        if current_inside and node.type == "call_expression":
            # Extract the function name node.
            # In JS/TS/Go/Python, function identifier is usually the 'function' child,
            # or it's a member expression/attribute.
            func_node = node.child_by_field_name("function")
            if not func_node and node.children:
                # Fallback: check first child
                func_node = node.children[0]

            if func_node:
                func_name = get_node_text(func_node, content_bytes)
                # Keep only the last part if it is a method call (e.g. conn.execute -> execute)
                simple_name = func_name.split(".")[-1].split("->")[-1]

                # Check if it looks like I/O
                is_io = simple_name.lower() in io_set or any(kw in simple_name.lower() for kw in io_set)

                # Get 1-indexed line number (tree-sitter start_point is 0-indexed row)
                line_no = node.start_point[0] + 1

                results.append({
                    "line": line_no,
                    "name": func_name,
                    "is_io": is_io,
                })

        for child in node.children:
            traverse(child, current_inside)

    traverse(tree.root_node, False)
    return results
