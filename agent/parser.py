"""
agent/parser.py

Breaks each file into focused chunks so the LLM reviews one logical unit at a time.

WHY chunk instead of sending full files?
  1. Focus  : "review this 30-line function" gives specific, line-referenced feedback.
              "review this 400-line file"   gives generic, hard-to-act-on feedback.
  2. Traceability : every issue can be pinned to a chunk, function name, and line range.
  3. Reliability  : one bad LLM response for one chunk doesn't kill the whole run.
  4. Context limits: focused input consistently produces better output.

Chunk format (same for every language):
{
    "chunk_name":   "calculate_total",
    "chunk_type":   "function" | "class" | "module",
    "start_line":   23,
    "end_line":     51,
    "code_content": "def calculate_total(...):\n    ...",
    "filename":     "utils/billing.py",
    "language":     "Python"
}

Structure summary format (no code — used by planner):
{
    "filename":    "utils/billing.py",
    "language":    "Python",
    "line_count":  120,
    "functions":   ["calculate_total", "apply_discount"],
    "classes":     ["Invoice"],
    "chunk_count": 4
}
"""

import ast
import re

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

MIN_CHUNK_LINES   = 3   # skip chunks smaller than this — too small to review meaningfully
FALLBACK_CHUNK_SIZE = 50  # line-block size when boundary detection fails


# ---------------------------------------------------------------------------
# Python — ast-based parsing (accurate line numbers, handles nesting)
# ---------------------------------------------------------------------------

def _parse_python(file_dict: dict) -> list[dict]:
    """
    Use Python's built-in ast module to extract functions and classes as chunks.

    WHY tree.body instead of ast.walk()?
    ast.walk() visits every node in the whole tree depth-first — in an
    unpredictable order — so it mixes top-level functions with class methods
    and produces overlapping, wrongly-ordered chunks.

    tree.body gives us ONLY the direct top-level statements of the file.
    We then manually step into each class to grab its methods separately.
    This gives clean, non-overlapping chunks in source order.
    """
    content  = file_dict["content"]
    filename = file_dict["filename"]
    language = file_dict["language"]
    lines    = content.splitlines()
    chunks   = []

    try:
        tree = ast.parse(content)
    except SyntaxError as e:
        print(f"[parser] SyntaxError in {filename}: {e} — falling back to line blocks.")
        return _chunk_by_lines(file_dict)

    for node in tree.body:
        # Only care about functions and classes at the top level of the file.
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            continue

        start = node.lineno
        end   = getattr(node, "end_lineno", node.lineno)
        block = lines[start - 1 : end]

        chunk_type = "class" if isinstance(node, ast.ClassDef) else "function"

        # Add the top-level function or whole class as one chunk.
        if len(block) >= MIN_CHUNK_LINES:
            chunks.append({
                "chunk_name":   node.name,
                "chunk_type":   chunk_type,
                "start_line":   start,
                "end_line":     end,
                "code_content": "\n".join(block),
                "filename":     filename,
                "language":     language,
            })

        # For classes, also add each method as its own chunk.
        # WHY both? The class chunk catches class-level design issues.
        # The method chunks catch logic bugs inside specific methods.
        if isinstance(node, ast.ClassDef):
            for method in node.body:
                if not isinstance(method, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    continue
                ms = method.lineno
                me = getattr(method, "end_lineno", method.lineno)
                mb = lines[ms - 1 : me]
                if len(mb) < MIN_CHUNK_LINES:
                    continue
                chunks.append({
                    "chunk_name":   f"{node.name}.{method.name}",
                    "chunk_type":   "function",
                    "start_line":   ms,
                    "end_line":     me,
                    "code_content": "\n".join(mb),
                    "filename":     filename,
                    "language":     language,
                })

    # No functions or classes found (pure script) — chunk by lines instead.
    if not chunks:
        chunks = _chunk_by_lines(file_dict, chunk_type="module")

    return chunks


def _extract_python_structure(file_dict: dict) -> dict:
    """
    Lightweight summary of a Python file — names only, no code.
    Sent to the planner so it understands the codebase without reading every line.
    """
    functions, classes = [], []
    try:
        tree = ast.parse(file_dict["content"])
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                functions.append(node.name)
            elif isinstance(node, ast.ClassDef):
                classes.append(node.name)
    except SyntaxError:
        pass

    return {
        "filename":    file_dict["filename"],
        "language":    file_dict["language"],
        "line_count":  file_dict["line_count"],
        "functions":   functions,
        "classes":     classes,
        "chunk_count": 0,  # filled in by parse_files() after chunking
    }


# ---------------------------------------------------------------------------
# Non-Python — regex boundary detection + line fallback
# ---------------------------------------------------------------------------

FUNCTION_PATTERNS = {
    "JavaScript": re.compile(
        r"^(?:export\s+)?(?:async\s+)?function\s+\w+"
        r"|^\s*(?:const|let|var)\s+\w+\s*=\s*(?:async\s*)?\(",
        re.MULTILINE,
    ),
    "TypeScript": re.compile(
        r"^(?:export\s+)?(?:async\s+)?function\s+\w+"
        r"|^\s*(?:const|let|var)\s+\w+\s*=\s*(?:async\s*)?\(",
        re.MULTILINE,
    ),
    "Java": re.compile(
        r"^\s*(?:public|private|protected|static|\s)+[\w\<\>\[\]]+\s+\w+\s*\(",
        re.MULTILINE,
    ),
    "C++": re.compile(
        r"^\w[\w\s\*\&:<>]*\s+\w+\s*\([^;]*\)\s*(?:const\s*)?\{",
        re.MULTILINE,
    ),
    "Go": re.compile(
        r"^func\s+(?:\(\w+\s+\*?\w+\)\s+)?\w+\s*\(",
        re.MULTILINE,
    ),
}


def _parse_non_python(file_dict: dict) -> list[dict]:
    content  = file_dict["content"]
    filename = file_dict["filename"]
    language = file_dict["language"]
    lines    = content.splitlines()

    pattern = FUNCTION_PATTERNS.get(language)
    if pattern is None:
        return _chunk_by_lines(file_dict)

    boundaries = [
        content[: m.start()].count("\n") + 1
        for m in pattern.finditer(content)
    ]

    if not boundaries:
        print(f"[parser] No boundaries found in {filename} — using line blocks.")
        return _chunk_by_lines(file_dict)

    chunks = []
    for i, start in enumerate(boundaries):
        end   = boundaries[i + 1] - 1 if i + 1 < len(boundaries) else len(lines)
        block = lines[start - 1 : end]
        if len(block) < MIN_CHUNK_LINES:
            continue
        chunks.append({
            "chunk_name":   block[0].strip()[:60],
            "chunk_type":   "function",
            "start_line":   start,
            "end_line":     end,
            "code_content": "\n".join(block),
            "filename":     filename,
            "language":     language,
        })
    return chunks


def _chunk_by_lines(file_dict: dict, chunk_type: str = "module") -> list[dict]:
    """Fallback: split into fixed-size line blocks."""
    lines    = file_dict["content"].splitlines()
    filename = file_dict["filename"]
    language = file_dict["language"]
    chunks   = []

    for idx, start in enumerate(range(0, len(lines), FALLBACK_CHUNK_SIZE)):
        end   = min(start + FALLBACK_CHUNK_SIZE, len(lines))
        block = lines[start:end]
        if len(block) < MIN_CHUNK_LINES:
            continue
        chunks.append({
            "chunk_name":   f"block_{idx + 1}",
            "chunk_type":   chunk_type,
            "start_line":   start + 1,
            "end_line":     end,
            "code_content": "\n".join(block),
            "filename":     filename,
            "language":     language,
        })
    return chunks


def _extract_generic_structure(file_dict: dict) -> dict:
    content  = file_dict["content"]
    language = file_dict["language"]
    pattern  = FUNCTION_PATTERNS.get(language)
    functions = []
    if pattern:
        for m in pattern.finditer(content):
            line_idx = content[: m.start()].count("\n")
            functions.append(content.splitlines()[line_idx].strip()[:60])
    return {
        "filename":    file_dict["filename"],
        "language":    language,
        "line_count":  file_dict["line_count"],
        "functions":   functions,
        "classes":     [],
        "chunk_count": 0,
    }


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def parse_files(file_list: list[dict]) -> tuple[list[dict], list[dict]]:
    """
    Parse a list of file dicts into (chunks, structure_summaries).
    This is the only function the rest of the pipeline calls.
    """
    all_chunks = []
    summaries  = []

    for file_dict in file_list:
        language = file_dict["language"]

        if language == "Python":
            chunks    = _parse_python(file_dict)
            structure = _extract_python_structure(file_dict)
        else:
            chunks    = _parse_non_python(file_dict)
            structure = _extract_generic_structure(file_dict)

        structure["chunk_count"] = len(chunks)
        all_chunks.extend(chunks)
        summaries.append(structure)

        print(f"[parser] {file_dict['filename']} → {len(chunks)} chunks")

    print(f"[parser] Total chunks: {len(all_chunks)}")
    return all_chunks, summaries


# ---------------------------------------------------------------------------
# Standalone test — run: python agent/parser.py
# ---------------------------------------------------------------------------

if __name__ == "__main__":

    SAMPLE_CODE = """\
import os
import json

SECRET_KEY = "hardcoded_secret_123"


class UserManager:
    def __init__(self, db_connection):
        self.db = db_connection
        self.cache = {}
        self.active = True

    def get_user(self, user_id):
        # SQL injection risk — no parameterized query
        query = f"SELECT * FROM users WHERE id = {user_id}"
        return self.db.execute(query)

    def delete_user(self, user_id):
        # Same injection risk here too
        query = f"DELETE FROM users WHERE id = {user_id}"
        self.db.execute(query)
        self.cache.clear()
        return True


def calculate_discount(price, discount):
    # No input validation — negative price or discount > 100 will silently misbehave
    result = price - (price * discount / 100)
    return result


def load_config(path):
    # No error handling — crashes if file is missing or JSON is malformed
    with open(path) as f:
        data = json.load(f)
    return data


def tiny():
    return 1
"""

    sample_file = {
        "filename":   "sample_app.py",
        "language":   "Python",
        "content":    SAMPLE_CODE,
        "line_count": len(SAMPLE_CODE.splitlines()),
    }

    print("=" * 60)
    print("Testing parser on sample Python file...")
    print("=" * 60)

    chunks, summaries = parse_files([sample_file])

    print(f"\n{'─' * 60}")
    print("STRUCTURE SUMMARY:")
    for s in summaries:
        print(f"  File      : {s['filename']}")
        print(f"  Language  : {s['language']}")
        print(f"  Lines     : {s['line_count']}")
        print(f"  Functions : {s['functions']}")
        print(f"  Classes   : {s['classes']}")
        print(f"  Chunks    : {s['chunk_count']}")

    print(f"\n{'─' * 60}")
    print(f"CHUNKS ({len(chunks)} total):\n")
    for i, c in enumerate(chunks):
        print(f"  [{i+1}] {c['chunk_name']}  ({c['chunk_type']})")
        print(f"       Lines : {c['start_line']} → {c['end_line']}  "
              f"({c['end_line'] - c['start_line'] + 1} lines)")
        print(f"       Preview: {c['code_content'][:55].strip()!r}...")
        print()
