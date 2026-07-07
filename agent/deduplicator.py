"""
agent/deduplicator.py

Cleans up the raw issue list from the analyzer:
  1. Deduplicates — removes issues that describe the same problem
  2. Ranks — sorts by severity, then by category within each severity
  3. Indexes — assigns a final position number to each issue

WHY deduplicate?
  The parser intentionally creates overlapping chunks — a class chunk and
  its method chunks cover some of the same lines. Gemini often catches the
  same issue twice (once in the class chunk, once in the method chunk).
  Without deduplication, the report would show the same SQL injection
  warning 2-3 times, which looks sloppy and wastes the reader's attention.

WHY this deduplication approach (fingerprint) vs fuzzy matching?
  Fuzzy string matching (e.g. difflib, rapidfuzz) would be more accurate
  but adds a dependency and is slower. A fingerprint based on
  category + function + problem prefix catches the vast majority of
  duplicates we actually see in practice — same bug flagged from two
  overlapping chunks. It's fast, dependency-free, and good enough.
"""

# ---------------------------------------------------------------------------
# Severity and category ordering
# ---------------------------------------------------------------------------

# Lower number = higher priority = appears first in the report.
SEVERITY_ORDER = {
    "Critical": 0,
    "High":     1,
    "Medium":   2,
    "Low":      3,
}

CATEGORY_ORDER = {
    "Bug":          0,
    "Security":     1,
    "Performance":  2,
    "Bad Practice": 3,
    "Style":        4,
}


# ---------------------------------------------------------------------------
# Fingerprinting
# ---------------------------------------------------------------------------

def _fingerprint(issue: dict) -> str:
    """
    Create a short string that uniquely identifies an issue's core meaning.

    We combine:
      - category     : "Security"
      - function name: "get_user"
      - problem text : first 60 chars of the problem description

    WHY 60 chars of problem text?
    The same bug described twice will have very similar opening words
    ("SQL query is built using f-strings..." appears in both duplicates).
    60 chars is enough to catch near-identical descriptions while still
    allowing genuinely different issues in the same function to differ.
    """
    category = issue.get("category", "").strip().lower()
    function = issue.get("location", {}).get("function", "").strip().lower()
    problem  = issue.get("problem", "")[:60].strip().lower()

    return f"{category}|{function}|{problem}"


def _fix_detail_score(issue: dict) -> int:
    """
    Score how detailed an issue's suggested fix is.
    Used to pick the best duplicate to keep — we always keep the most
    specific/actionable version of a duplicated issue.

    Higher score = more detailed = keep this one.
    """
    fix = issue.get("suggested_fix", {})
    explanation    = fix.get("explanation", "")
    corrected_code = fix.get("corrected_code", "")

    # Simple heuristic: total character count of the fix content.
    # A fix with actual code will score much higher than one with just
    # a vague explanation.
    return len(explanation) + len(corrected_code)


# ---------------------------------------------------------------------------
# Core deduplication
# ---------------------------------------------------------------------------

def deduplicate(issues: list[dict]) -> tuple[list[dict], int]:
    """
    Remove duplicate issues, keeping the most detailed version of each.

    Args:
        issues: flat list of issue dicts from analyzer.analyze_chunks()

    Returns:
        (deduplicated_list, duplicates_removed_count)
    """
    seen: dict[str, dict] = {}   # fingerprint → best issue seen so far

    for issue in issues:
        fp = _fingerprint(issue)

        if fp not in seen:
            # First time we've seen this issue — add it.
            seen[fp] = issue
        else:
            # We've seen this before — keep whichever has the better fix.
            existing_score = _fix_detail_score(seen[fp])
            new_score      = _fix_detail_score(issue)
            if new_score > existing_score:
                seen[fp] = issue  # replace with more detailed version

    deduplicated   = list(seen.values())
    duplicates_removed = len(issues) - len(deduplicated)

    if duplicates_removed > 0:
        print(f"[deduplicator] Removed {duplicates_removed} duplicate(s). "
              f"{len(deduplicated)} unique issues remain.")
    else:
        print(f"[deduplicator] No duplicates found. {len(deduplicated)} issues.")

    return deduplicated, duplicates_removed


# ---------------------------------------------------------------------------
# Ranking
# ---------------------------------------------------------------------------

def rank_issues(issues: list[dict]) -> list[dict]:
    """
    Sort issues by severity (Critical first), then by category within
    each severity level.

    Also assigns a 1-based index to each issue so the UI can reference
    them by number (Issue #1, Issue #2, etc.)
    """
    def sort_key(issue: dict):
        severity = issue.get("severity", "Low")
        category = issue.get("category", "Style")
        # Unknown severities/categories go to the end
        sev_rank = SEVERITY_ORDER.get(severity, 99)
        cat_rank = CATEGORY_ORDER.get(category, 99)
        return (sev_rank, cat_rank)

    ranked = sorted(issues, key=sort_key)

    # Assign final index numbers (used by the UI for display)
    for i, issue in enumerate(ranked, start=1):
        issue["index"] = i

    return ranked


# ---------------------------------------------------------------------------
# Stats
# ---------------------------------------------------------------------------

def compute_stats(issues: list[dict]) -> dict:
    """
    Count issues by severity level.
    Returns a stats dict that the reporter and UI use for the summary bar.
    """
    stats = {
        "total_issues":    len(issues),
        "critical_count":  0,
        "high_count":      0,
        "medium_count":    0,
        "low_count":       0,
    }

    for issue in issues:
        severity = issue.get("severity", "Low")
        if severity == "Critical":
            stats["critical_count"] += 1
        elif severity == "High":
            stats["high_count"] += 1
        elif severity == "Medium":
            stats["medium_count"] += 1
        else:
            stats["low_count"] += 1

    return stats


# ---------------------------------------------------------------------------
# Public API — single entry point
# ---------------------------------------------------------------------------

def process_issues(raw_issues: list[dict]) -> tuple[list[dict], dict]:
    """
    Full pipeline: deduplicate → rank → compute stats.

    Args:
        raw_issues: flat list of issues from analyzer.analyze_chunks()

    Returns:
        (ranked_issues, stats)
        - ranked_issues : clean, sorted, indexed list ready for the report
        - stats         : dict with total/critical/high/medium/low counts
    """
    # Step 1: remove duplicates
    deduped, _ = deduplicate(raw_issues)

    # Step 2: sort by severity + category
    ranked = rank_issues(deduped)

    # Step 3: count by severity
    stats = compute_stats(ranked)

    print(f"[deduplicator] Final: {stats['total_issues']} issues — "
          f"{stats['critical_count']} Critical, "
          f"{stats['high_count']} High, "
          f"{stats['medium_count']} Medium, "
          f"{stats['low_count']} Low")

    return ranked, stats


# ---------------------------------------------------------------------------
# Standalone test — run: python -m agent.deduplicator
# ---------------------------------------------------------------------------

if __name__ == "__main__":

    # Simulate the kind of raw issue list the analyzer produces —
    # including intentional duplicates to verify deduplication works.
    sample_issues = [
        {
            "severity": "Critical",
            "category": "Security",
            "location": {"function": "get_user", "line_start": 13, "line_end": 16},
            "problem": "SQL query built with f-string allows injection.",
            "why_it_matters": "Attacker can read or delete arbitrary data.",
            "suggested_fix": {
                "explanation": "Use parameterized queries.",
                "corrected_code": 'db.execute("SELECT * FROM users WHERE id = ?", (user_id,))',
            },
            "_source_chunk": "UserManager",
            "_source_file": "sample_app.py",
            "_source_language": "Python",
        },
        {
            # Duplicate of above — same function, same problem, less detail
            "severity": "Critical",
            "category": "Security",
            "location": {"function": "get_user", "line_start": 14, "line_end": 15},
            "problem": "SQL query built with f-string allows injection.",
            "why_it_matters": "Injection vulnerability.",
            "suggested_fix": {
                "explanation": "Use parameterized queries.",
                "corrected_code": "",   # less detail — this one should be dropped
            },
            "_source_chunk": "UserManager.get_user",
            "_source_file": "sample_app.py",
            "_source_language": "Python",
        },
        {
            "severity": "High",
            "category": "Bug",
            "location": {"function": "calculate_discount", "line_start": 26, "line_end": 29},
            "problem": "No input validation on price or discount parameter.",
            "why_it_matters": "Negative price or discount > 100 produces wrong results.",
            "suggested_fix": {
                "explanation": "Validate inputs before calculation.",
                "corrected_code": (
                    "if price < 0 or not (0 <= discount <= 100):\n"
                    "    raise ValueError('Invalid price or discount')"
                ),
            },
            "_source_chunk": "calculate_discount",
            "_source_file": "sample_app.py",
            "_source_language": "Python",
        },
        {
            "severity": "Critical",
            "category": "Bug",
            "location": {"function": "load_config", "line_start": 32, "line_end": 36},
            "problem": "No error handling for missing file or malformed JSON.",
            "why_it_matters": "App crashes on missing config with no useful error message.",
            "suggested_fix": {
                "explanation": "Wrap in try/except for FileNotFoundError and json.JSONDecodeError.",
                "corrected_code": (
                    "try:\n"
                    "    with open(path) as f:\n"
                    "        return json.load(f)\n"
                    "except (FileNotFoundError, json.JSONDecodeError) as e:\n"
                    "    raise RuntimeError(f'Config error: {e}') from e"
                ),
            },
            "_source_chunk": "load_config",
            "_source_file": "sample_app.py",
            "_source_language": "Python",
        },
        {
            "severity": "Medium",
            "category": "Bad Practice",
            "location": {"function": "calculate_discount", "line_start": 26, "line_end": 26},
            "problem": "Function has no type hints, making the expected input types unclear.",
            "why_it_matters": "Callers may pass wrong types, causing silent bugs.",
            "suggested_fix": {
                "explanation": "Add type hints to the function signature.",
                "corrected_code": "def calculate_discount(price: float, discount: float) -> float:",
            },
            "_source_chunk": "calculate_discount",
            "_source_file": "sample_app.py",
            "_source_language": "Python",
        },
        {
            "severity": "Low",
            "category": "Style",
            "location": {"function": "UserManager.__init__", "line_start": 8, "line_end": 11},
            "problem": "No docstring on __init__ explaining the expected db_connection type.",
            "why_it_matters": "Reduces readability for future maintainers.",
            "suggested_fix": {
                "explanation": "Add a short docstring.",
                "corrected_code": '"""Initialize UserManager with a database connection."""',
            },
            "_source_chunk": "UserManager.__init__",
            "_source_file": "sample_app.py",
            "_source_language": "Python",
        },
    ]

    print("=" * 60)
    print("Testing deduplicator with 6 issues (1 duplicate)...")
    print("=" * 60)

    ranked, stats = process_issues(sample_issues)

    print("\n" + "─" * 60)
    print("STATS:")
    print(f"  Total    : {stats['total_issues']}")
    print(f"  Critical : {stats['critical_count']}")
    print(f"  High     : {stats['high_count']}")
    print(f"  Medium   : {stats['medium_count']}")
    print(f"  Low      : {stats['low_count']}")

    print("\n" + "─" * 60)
    print("RANKED ISSUES (after dedup):\n")
    for issue in ranked:
        print(f"  #{issue['index']} [{issue['severity']}] {issue['category']}")
        print(f"       {issue['location']['function']} — {issue['problem'][:70]}...")
        print()
