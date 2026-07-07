"""
agent/summarizer.py

One final Gemini call — not per chunk, but over the full ranked issue list —
to generate a high-level human-readable summary of the entire review.

WHY a separate summary step instead of just showing the issue list?
  The issue list tells you WHAT is wrong. The summary tells you:
    - How bad is this codebase overall? (score)
    - What are the 3 most important things to fix RIGHT NOW?
    - What does this code actually do well? (strengths)
    - How long will fixing this realistically take?

  That's the difference between a raw lint output and an actual code review.
  The summary is what makes this feel like feedback from a senior engineer,
  not just a list of complaints.

Summary JSON format:
{
    "overall_score":       6.5,
    "score_reasoning":     "Honest 2-3 sentence explanation...",
    "top_3_critical_fixes": ["Fix X", "Fix Y", "Fix Z"],
    "strengths":           ["Good naming", "Consistent style"],
    "estimated_fix_time":  "2-3 hours for critical issues"
}
"""

import json

from utils.llm_client import call_gemini

# ---------------------------------------------------------------------------
# Default fallback summary
# Used when Gemini fails both attempts — we never crash the whole run.
# ---------------------------------------------------------------------------

DEFAULT_SUMMARY = {
    "overall_score":        5.0,
    "score_reasoning":      (
        "Could not generate an automated summary. "
        "Please review the issue list directly."
    ),
    "top_3_critical_fixes": [],
    "strengths":            ["Review completed — see issue list for details."],
    "estimated_fix_time":   "Unknown",
}


# ---------------------------------------------------------------------------
# Prompt builder
# ---------------------------------------------------------------------------

def _build_summary_prompt(ranked_issues: list[dict], stats: dict) -> str:
    """
    Format the full issue list into a prompt for the summary call.
    We send the complete ranked issues so Gemini can reason about
    severity distribution, patterns, and what to prioritize.
    """
    # Build a compact text representation of the issues
    # We don't send corrected_code here — just the problem descriptions.
    # This keeps the prompt focused on the "what's wrong" picture.
    issue_lines = []
    for issue in ranked_issues:
        loc      = issue.get("location", {})
        fn       = loc.get("function", "unknown")
        sev      = issue.get("severity", "?")
        cat      = issue.get("category", "?")
        problem  = issue.get("problem", "")
        matters  = issue.get("why_it_matters", "")
        issue_lines.append(f"  [{sev}] [{cat}] in {fn}: {problem} — {matters}")

    issues_text = "\n".join(issue_lines) if issue_lines else "  No issues found."

    prompt = f"""You have completed a code review. Here is the full list of issues found:

STATS:
  Total issues : {stats['total_issues']}
  Critical     : {stats['critical_count']}
  High         : {stats['high_count']}
  Medium       : {stats['medium_count']}
  Low          : {stats['low_count']}

ISSUES:
{issues_text}

Based on this review, produce a JSON summary with these exact keys:
{{
  "overall_score": <float between 1.0 and 10.0 — be honest, not generous>,
  "score_reasoning": "<2-3 sentences explaining the score fairly>",
  "top_3_critical_fixes": [
    "<most important fix>",
    "<second most important fix>",
    "<third most important fix>"
  ],
  "strengths": ["<something the code does well>", "<another strength>"],
  "estimated_fix_time": "<realistic time estimate like '1-2 hours' or '3-4 hours'>"
}}

Scoring guide:
  9-10 : Excellent code, minor style issues only
  7-8  : Good code, a few real bugs or one security issue
  5-6  : Several real issues including at least one High severity
  3-4  : Multiple Critical issues, significant security or reliability problems
  1-2  : Severe problems throughout, major rework needed

Be honest. If the code has critical security issues, don't score it above 6.
Always include at least one strength — even problematic code usually has
something done well (naming, structure, comments, etc.).

Return ONLY the JSON object. No explanation, no markdown, no code fences."""

    return prompt


SUMMARY_SYSTEM_PROMPT = (
    "You are a senior software engineer giving honest, balanced feedback "
    "after a code review. You give fair scores — not inflated ones. "
    "You always find something genuinely positive to say alongside the criticism. "
    "Respond with valid JSON only. No prose, no markdown."
)


# ---------------------------------------------------------------------------
# Response parsing
# ---------------------------------------------------------------------------

def _parse_summary_response(response_text: str) -> dict | None:
    """
    Parse and validate Gemini's summary response.
    Returns None if the response is missing required keys or isn't valid JSON.
    """
    if not response_text or not response_text.strip():
        return None

    text = response_text.strip()

    # Strip markdown fences if present
    if text.startswith("```"):
        lines = text.splitlines()
        text  = "\n".join(lines[1:-1]) if lines[-1].strip() == "```" else "\n".join(lines[1:])

    try:
        data = json.loads(text)
    except json.JSONDecodeError as e:
        print(f"[summarizer] JSON parse error: {e}")
        return None

    required = {"overall_score", "score_reasoning", "top_3_critical_fixes",
                "strengths", "estimated_fix_time"}
    missing  = required - set(data.keys())
    if missing:
        print(f"[summarizer] Response missing keys: {missing}")
        return None

    # Ensure score is a number in range
    try:
        data["overall_score"] = round(float(data["overall_score"]), 1)
        data["overall_score"] = max(1.0, min(10.0, data["overall_score"]))
    except (TypeError, ValueError):
        data["overall_score"] = 5.0

    return data


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def generate_summary(ranked_issues: list[dict], stats: dict) -> dict:
    """
    Generate a high-level summary of the full review.

    Args:
        ranked_issues: clean, ranked issue list from deduplicator.process_issues()
        stats:         stats dict from deduplicator.process_issues()

    Returns:
        Summary dict with: overall_score, score_reasoning, top_3_critical_fixes,
        strengths, estimated_fix_time.
        Never raises — falls back to DEFAULT_SUMMARY if both attempts fail.
    """
    # Edge case: no issues found at all
    if not ranked_issues:
        print("[summarizer] No issues to summarize — returning clean bill of health.")
        return {
            "overall_score":        9.0,
            "score_reasoning":      "No issues were found in the reviewed code.",
            "top_3_critical_fixes": [],
            "strengths":            ["No significant issues detected."],
            "estimated_fix_time":   "None needed",
        }

    prompt = _build_summary_prompt(ranked_issues, stats)

    print("[summarizer] Generating overall summary...")

    # --- Attempt 1 ---
    try:
        response = call_gemini(
            prompt=prompt,
            system_prompt=SUMMARY_SYSTEM_PROMPT,
            json_mode=True,
        )
        summary = _parse_summary_response(response)
        if summary:
            print(f"[summarizer] Score: {summary['overall_score']}/10")
            return summary
    except RuntimeError as e:
        print(f"[summarizer] First attempt failed: {e}")

    # --- Attempt 2 ---
    print("[summarizer] Retrying...")
    try:
        response = call_gemini(
            prompt="Return ONLY valid JSON. No markdown.\n\n" + prompt,
            system_prompt=SUMMARY_SYSTEM_PROMPT,
            json_mode=True,
        )
        summary = _parse_summary_response(response)
        if summary:
            print(f"[summarizer] Retry succeeded. Score: {summary['overall_score']}/10")
            return summary
    except RuntimeError as e:
        print(f"[summarizer] Retry also failed: {e}")

    print("[summarizer] Both attempts failed. Using default summary.")
    return DEFAULT_SUMMARY


# ---------------------------------------------------------------------------
# Standalone test — run: python -m agent.summarizer
# ---------------------------------------------------------------------------

if __name__ == "__main__":

    # Simulate the ranked issue list + stats that deduplicator produces
    sample_issues = [
        {
            "index": 1, "severity": "Critical", "category": "Bug",
            "location": {"function": "load_config", "line_start": 32, "line_end": 36},
            "problem": "No error handling for missing file or malformed JSON.",
            "why_it_matters": "App crashes on missing config with no useful error message.",
            "suggested_fix": {"explanation": "Wrap in try/except.", "corrected_code": "..."},
        },
        {
            "index": 2, "severity": "Critical", "category": "Security",
            "location": {"function": "get_user", "line_start": 13, "line_end": 16},
            "problem": "SQL query built with f-string allows injection.",
            "why_it_matters": "Attacker can read or delete arbitrary data.",
            "suggested_fix": {"explanation": "Use parameterized queries.", "corrected_code": "..."},
        },
        {
            "index": 3, "severity": "High", "category": "Bug",
            "location": {"function": "calculate_discount", "line_start": 26, "line_end": 29},
            "problem": "No input validation on price or discount parameter.",
            "why_it_matters": "Negative values produce silently wrong results.",
            "suggested_fix": {"explanation": "Validate inputs.", "corrected_code": "..."},
        },
        {
            "index": 4, "severity": "Medium", "category": "Bad Practice",
            "location": {"function": "calculate_discount", "line_start": 26, "line_end": 26},
            "problem": "No type hints on function parameters.",
            "why_it_matters": "Reduces code clarity and IDE support.",
            "suggested_fix": {"explanation": "Add type hints.", "corrected_code": "..."},
        },
        {
            "index": 5, "severity": "Low", "category": "Style",
            "location": {"function": "UserManager.__init__", "line_start": 8, "line_end": 11},
            "problem": "No docstring on __init__.",
            "why_it_matters": "Reduces readability.",
            "suggested_fix": {"explanation": "Add docstring.", "corrected_code": "..."},
        },
    ]

    sample_stats = {
        "total_issues":   5,
        "critical_count": 2,
        "high_count":     1,
        "medium_count":   1,
        "low_count":      1,
    }

    print("=" * 60)
    print("Testing summarizer...")
    print("=" * 60)

    summary = generate_summary(sample_issues, sample_stats)

    print("\n" + "─" * 60)
    print("SUMMARY:")
    print(f"  Score          : {summary['overall_score']} / 10")
    print(f"  Reasoning      : {summary['score_reasoning']}")
    print(f"  Top 3 fixes    :")
    for fix in summary["top_3_critical_fixes"]:
        print(f"    → {fix}")
    print(f"  Strengths      :")
    for s in summary["strengths"]:
        print(f"    ✓ {s}")
    print(f"  Est. fix time  : {summary['estimated_fix_time']}")
