"""
agent/analyzer.py

The core analysis loop — calls Gemini once per chunk and collects
structured issues with severity, category, location, and fix suggestions.

WHY one API call per chunk?
  - Precision : issues are attributed to exact functions and line numbers.
  - Resilience: one bad response doesn't kill the whole review.
  - Quality   : focused prompts ("review this 30-line function") produce
                better feedback than "review this 400-line file."

Issue format returned per chunk:
{
    "issues": [
        {
            "severity": "Critical | High | Medium | Low",
            "category": "Bug | Security | Performance | Bad Practice | Style",
            "location": {
                "function":   "calculate_total",
                "line_start": 23,
                "line_end":   31
            },
            "problem":        "One clear sentence describing the issue.",
            "why_it_matters": "One sentence explaining the impact.",
            "suggested_fix": {
                "explanation":    "What to change and why.",
                "corrected_code": "actual corrected code snippet"
            }
        }
    ]
}
"""

import json
import time

from utils.llm_client import call_gemini

# Delay between API calls to respect rate limits.
# WHY 0.5s? Gemini free tier allows ~15 requests/min = one every 4s to be safe,
# but 0.5s works well in practice for smaller repos. Increase if you see 429 errors.
RATE_LIMIT_DELAY = 0.5

# Chunks smaller than this are skipped — too small for meaningful review.
# Matches the threshold in parser.py.
MIN_CHUNK_LINES = 3

# ---------------------------------------------------------------------------
# Prompt builders
# ---------------------------------------------------------------------------

ANALYSIS_SYSTEM_PROMPT = (
    "You are a senior software engineer performing a thorough code review. "
    "You will be given a single code chunk and a review plan. "
    "Identify all real issues — not style nitpicks unless they cause bugs. "
    "For each issue, provide a specific corrected code snippet. "
    "Always respond with valid JSON only. No prose, no markdown, no code fences."
)


def _build_analysis_prompt(chunk: dict, review_plan: dict) -> str:
    """
    Build the prompt for a single chunk analysis call.
    Includes: the code, its metadata, and the review plan for context.
    """
    # Format the review plan into a concise context block
    focus      = ", ".join(review_plan.get("review_focus", []))
    pitfalls   = "\n  - ".join(review_plan.get("language_specific_pitfalls", []))
    high_risk  = ", ".join(review_plan.get("high_risk_chunks", []))

    prompt = f"""Review the following {chunk['language']} code chunk.

FILE     : {chunk['filename']}
FUNCTION : {chunk['chunk_name']} ({chunk['chunk_type']})
LINES    : {chunk['start_line']} to {chunk['end_line']}

REVIEW PLAN CONTEXT:
- Focus on: {focus}
- High-risk functions in this codebase: {high_risk}
- Language-specific pitfalls to watch for:
  - {pitfalls}

CODE TO REVIEW:
```{chunk['language'].lower()}
{chunk['code_content']}
```

Return a JSON object with this exact structure:
{{
  "issues": [
    {{
      "severity": "Critical | High | Medium | Low",
      "category": "Bug | Security | Performance | Bad Practice | Style",
      "location": {{
        "function":   "{chunk['chunk_name']}",
        "line_start": <integer>,
        "line_end":   <integer>
      }},
      "problem":        "One clear sentence describing the issue.",
      "why_it_matters": "One sentence explaining the real-world impact.",
      "suggested_fix": {{
        "explanation":    "What to change and why.",
        "corrected_code": "the corrected code snippet here"
      }}
    }}
  ]
}}

If there are no issues, return: {{"issues": []}}
Return ONLY the JSON. No explanation, no markdown, no code fences."""

    return prompt


def _strict_retry_prompt(chunk: dict) -> str:
    """
    A simpler, more direct prompt used when the first attempt returns invalid JSON.
    Sometimes Gemini gets confused by a complex prompt — stripping it down helps.
    """
    return f"""Review this code and return ONLY a JSON object.

CODE:
```
{chunk['code_content']}
```

JSON format required:
{{
  "issues": [
    {{
      "severity": "Critical | High | Medium | Low",
      "category": "Bug | Security | Performance | Bad Practice | Style",
      "location": {{"function": "{chunk['chunk_name']}", "line_start": {chunk['start_line']}, "line_end": {chunk['end_line']}}},
      "problem": "description",
      "why_it_matters": "impact",
      "suggested_fix": {{"explanation": "what to fix", "corrected_code": "fixed code"}}
    }}
  ]
}}

Return ONLY valid JSON. Nothing else."""


# ---------------------------------------------------------------------------
# Response parsing
# ---------------------------------------------------------------------------

def _parse_issues_response(response_text: str, chunk: dict) -> list[dict] | None:
    """
    Parse Gemini's response into a list of issue dicts.
    Returns None if the response can't be parsed as valid issues JSON.
    """
    if not response_text or not response_text.strip():
        return None

    text = response_text.strip()

    # Strip markdown code fences — Gemini sometimes adds them despite instructions
    if text.startswith("```"):
        lines = text.splitlines()
        text  = "\n".join(lines[1:-1]) if lines[-1].strip() == "```" else "\n".join(lines[1:])

    try:
        data = json.loads(text)
    except json.JSONDecodeError as e:
        print(f"[analyzer] JSON parse error for chunk '{chunk['chunk_name']}': {e}")
        return None

    if not isinstance(data, dict) or "issues" not in data:
        print(f"[analyzer] Unexpected response shape for '{chunk['chunk_name']}': missing 'issues' key")
        return None

    if not isinstance(data["issues"], list):
        return None

    # Stamp each issue with the source chunk metadata so we can trace it later
    for issue in data["issues"]:
        issue["_source_chunk"]    = chunk["chunk_name"]
        issue["_source_file"]     = chunk["filename"]
        issue["_source_language"] = chunk["language"]

    return data["issues"]


# ---------------------------------------------------------------------------
# Single chunk analysis
# ---------------------------------------------------------------------------

def _analyze_chunk(chunk: dict, review_plan: dict) -> list[dict]:
    """
    Analyze one chunk with Gemini. Returns a list of issues (may be empty).
    Retries once with a stricter prompt if the first response is invalid.
    Logs and returns [] if both attempts fail — never crashes the run.
    """
    chunk_label = f"{chunk['filename']}::{chunk['chunk_name']}"

    # --- Attempt 1: full contextual prompt ---
    try:
        response = call_gemini(
            prompt=_build_analysis_prompt(chunk, review_plan),
            system_prompt=ANALYSIS_SYSTEM_PROMPT,
            json_mode=True,
        )
        issues = _parse_issues_response(response, chunk)
        if issues is not None:
            return issues
    except RuntimeError as e:
        print(f"[analyzer] API error on first attempt for '{chunk_label}': {e}")

    # --- Attempt 2: stripped-down prompt ---
    # WHY retry with a simpler prompt?
    # Complex prompts with lots of context occasionally cause Gemini to
    # respond with explanation text instead of JSON. A minimal prompt
    # usually gets a clean JSON response.
    print(f"[analyzer] Retrying '{chunk_label}' with strict prompt...")
    try:
        response = call_gemini(
            prompt=_strict_retry_prompt(chunk),
            system_prompt="Respond with valid JSON only. No markdown. No explanation.",
            json_mode=True,
        )
        issues = _parse_issues_response(response, chunk)
        if issues is not None:
            return issues
    except RuntimeError as e:
        print(f"[analyzer] API error on retry for '{chunk_label}': {e}")

    # --- Both failed ---
    # Log it but don't crash. The rest of the chunks still get reviewed.
    print(f"[analyzer] ⚠ Could not review '{chunk_label}' after 2 attempts. Skipping.")
    return []


# ---------------------------------------------------------------------------
# Public API — the main analysis loop
# ---------------------------------------------------------------------------

def analyze_chunks(chunks: list[dict], review_plan: dict) -> list[dict]:
    """
    Analyze every chunk and return a flat list of all issues found.

    Args:
        chunks:      list of chunk dicts from parser.parse_files()
        review_plan: plan dict from planner.create_review_plan()

    Returns:
        Flat list of issue dicts from all chunks combined.
        Each issue has been stamped with _source_chunk, _source_file,
        _source_language for traceability.
    """
    if not chunks:
        print("[analyzer] No chunks to analyze.")
        return []

    # --- Reorder: high-risk chunks first ---
    # WHY? If the run hits a rate limit or the user cancels early, we've
    # already reviewed the most important functions.
    high_risk = set(review_plan.get("high_risk_chunks", []))

    priority_chunks = [c for c in chunks if c["chunk_name"] in high_risk]
    normal_chunks   = [c for c in chunks if c["chunk_name"] not in high_risk]
    ordered_chunks  = priority_chunks + normal_chunks

    if priority_chunks:
        print(f"[analyzer] Prioritizing {len(priority_chunks)} high-risk chunks.")

    # --- Skip chunks that are too small ---
    reviewable = [
        c for c in ordered_chunks
        if (c["end_line"] - c["start_line"] + 1) >= MIN_CHUNK_LINES
    ]
    skipped = len(ordered_chunks) - len(reviewable)
    if skipped:
        print(f"[analyzer] Skipping {skipped} chunks under {MIN_CHUNK_LINES} lines.")

    print(f"[analyzer] Analyzing {len(reviewable)} chunks...")

    all_issues = []

    for i, chunk in enumerate(reviewable, start=1):
        label = f"{chunk['filename']}::{chunk['chunk_name']}"
        print(f"[analyzer] ({i}/{len(reviewable)}) {label}")

        issues = _analyze_chunk(chunk, review_plan)
        all_issues.extend(issues)

        if issues:
            print(f"[analyzer]   → {len(issues)} issue(s) found")
        else:
            print(f"[analyzer]   → no issues")

        # Respect rate limits between calls.
        # Skip the delay after the last chunk — no point waiting then.
        if i < len(reviewable):
            time.sleep(RATE_LIMIT_DELAY)

    print(f"\n[analyzer] Done. Total issues found: {len(all_issues)}")
    return all_issues


# ---------------------------------------------------------------------------
# Standalone test — run: python -m agent.analyzer
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    from agent.parser  import parse_files
    from agent.planner import create_review_plan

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
    print("Stage 5 test — parsing, planning, then analyzing...")
    print("=" * 60)

    # Step 1: parse into chunks
    chunks, summaries = parse_files([sample_file])

    # Step 2: create a review plan
    plan = create_review_plan(summaries)

    # Step 3: analyze all chunks
    issues = analyze_chunks(chunks, plan)

    # Print results
    print("\n" + "─" * 60)
    print(f"ISSUES FOUND ({len(issues)} total):\n")
    for i, issue in enumerate(issues, 1):
        print(f"  [{i}] [{issue.get('severity','?')}] {issue.get('category','?')}")
        print(f"       Location : {issue.get('_source_file')} → "
              f"{issue['location'].get('function','?')} "
              f"(lines {issue['location'].get('line_start','?')}–{issue['location'].get('line_end','?')})")
        print(f"       Problem  : {issue.get('problem','?')}")
        print(f"       Impact   : {issue.get('why_it_matters','?')}")
        fix = issue.get("suggested_fix", {})
        print(f"       Fix      : {fix.get('explanation','?')}")
        print()
