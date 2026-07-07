"""
agent/planner.py

The planning step — what makes this an agent rather than a simple loop.

WHY have a planning step at all?
  Without it, every chunk gets reviewed with the same generic prompt:
  "find bugs in this code." That works, but it misses context.

  With a planning step, the agent first looks at the WHOLE codebase structure
  (function names, class names, file names — no actual code yet) and decides:
    - What categories matter most for THIS codebase? (Security? Performance?)
    - Which specific functions are highest risk and need extra scrutiny?
    - What language-specific pitfalls should we watch for?

  Then every chunk in Stage 5 is analyzed with that plan as context.
  The LLM isn't reviewing blindly — it knows what to look for and why.

  Analogy: a doctor doesn't run every test on every patient. They look at
  the symptoms first, form a hypothesis, then run targeted tests.
  The planner is the hypothesis step.
"""

import json

from utils.llm_client import call_gemini

# ---------------------------------------------------------------------------
# Default fallback plan
# Used when Gemini returns invalid JSON even after a retry.
# We never crash — we fall back to a sensible generic plan.
# ---------------------------------------------------------------------------

DEFAULT_PLAN = {
    "review_focus": ["Bugs", "Security", "Error Handling", "Performance", "Bad Practices"],
    "high_risk_chunks": [],
    "language_specific_pitfalls": [
        "Unhandled exceptions",
        "Missing input validation",
        "Hardcoded credentials or secrets",
    ],
    "overall_complexity": "Unknown",
    "estimated_issues": 5,
}


# ---------------------------------------------------------------------------
# Prompt builders
# ---------------------------------------------------------------------------

def _build_planning_prompt(structure_summaries: list[dict]) -> str:
    """
    Format the structure summaries into a clear prompt for Gemini.
    We send names and counts — not full code — to keep this call fast and cheap.
    """
    lines = ["Here is the structure of a codebase to be reviewed:\n"]

    for s in structure_summaries:
        lines.append(f"File: {s['filename']}  ({s['language']}, {s['line_count']} lines)")
        if s.get("classes"):
            lines.append(f"  Classes   : {', '.join(s['classes'])}")
        if s.get("functions"):
            # Cap at 20 names to avoid an enormous prompt for large repos
            shown = s["functions"][:20]
            suffix = f" ... +{len(s['functions']) - 20} more" if len(s["functions"]) > 20 else ""
            lines.append(f"  Functions : {', '.join(shown)}{suffix}")
        lines.append("")

    lines.append(
        "Based on this structure, produce a JSON review plan with these exact keys:\n"
        "{\n"
        '  "review_focus": ["list of 3-5 review categories most relevant to this codebase"],\n'
        '  "high_risk_chunks": ["list of function/class names that look highest risk"],\n'
        '  "language_specific_pitfalls": ["list of 3-5 pitfalls specific to the languages used"],\n'
        '  "overall_complexity": "Low | Medium | High",\n'
        '  "estimated_issues": <integer estimate of likely issues>\n'
        "}\n\n"
        "Return ONLY the JSON object. No explanation, no markdown, no extra text."
    )

    return "\n".join(lines)


PLANNING_SYSTEM_PROMPT = (
    "You are a senior software engineer conducting a code review. "
    "You have been given the structure of a codebase — file names, class names, "
    "and function names. Your job is to produce a focused review plan that will "
    "guide a detailed line-by-line review of each function. "
    "Always respond with valid JSON only. No prose, no markdown code fences."
)


# ---------------------------------------------------------------------------
# Core planning function
# ---------------------------------------------------------------------------

def create_review_plan(structure_summaries: list[dict]) -> dict:
    """
    Send the codebase structure to Gemini and get back a focused review plan.

    Args:
        structure_summaries: list of structure dicts from parser.parse_files()
                             Each has: filename, language, line_count,
                             functions, classes, chunk_count

    Returns:
        A review plan dict with keys:
          review_focus, high_risk_chunks, language_specific_pitfalls,
          overall_complexity, estimated_issues

    Never raises — falls back to DEFAULT_PLAN if both attempts fail.
    """
    prompt = _build_planning_prompt(structure_summaries)

    # --- Attempt 1 ---
    print("[planner] Sending structure to Gemini for review planning...")
    try:
        response_text = call_gemini(
            prompt=prompt,
            system_prompt=PLANNING_SYSTEM_PROMPT,
            json_mode=True,   # tells Gemini API to enforce JSON output
        )
        plan = _parse_plan_response(response_text)
        if plan:
            print(f"[planner] Plan received. Focus: {plan.get('review_focus', [])}")
            print(f"[planner] High-risk chunks: {plan.get('high_risk_chunks', [])}")
            print(f"[planner] Complexity: {plan.get('overall_complexity', '?')}  "
                  f"Estimated issues: {plan.get('estimated_issues', '?')}")
            return plan
    except RuntimeError as e:
        print(f"[planner] First attempt failed: {e}")

    # --- Attempt 2 (stricter prompt) ---
    # WHY retry with a stricter prompt?
    # Sometimes Gemini wraps the JSON in a markdown code fence (```json ... ```)
    # even when told not to. A second attempt with even more explicit instructions
    # usually fixes it. We only retry once — two failures means fall back.
    print("[planner] Retrying with stricter prompt...")
    strict_prompt = (
        "IMPORTANT: Respond with a raw JSON object only. "
        "No markdown, no code fences, no explanation.\n\n" + prompt
    )
    try:
        response_text = call_gemini(
            prompt=strict_prompt,
            system_prompt=PLANNING_SYSTEM_PROMPT,
            json_mode=True,
        )
        plan = _parse_plan_response(response_text)
        if plan:
            print(f"[planner] Retry succeeded. Using plan from retry.")
            return plan
    except RuntimeError as e:
        print(f"[planner] Retry also failed: {e}")

    # --- Fallback ---
    print("[planner] Both attempts failed. Using default review plan.")
    return DEFAULT_PLAN


def _parse_plan_response(response_text: str) -> dict | None:
    """
    Try to parse Gemini's response as JSON.
    Returns the parsed dict if valid and has the required keys, else None.

    WHY validate the keys?
    Even with json_mode=True, Gemini might return valid JSON that doesn't
    match our expected schema (e.g. it invents different key names).
    We check for required keys so the analyzer always gets a reliable structure.
    """
    if not response_text or not response_text.strip():
        return None

    text = response_text.strip()

    # Strip markdown code fences if present — Gemini sometimes adds them
    # even when instructed not to.
    if text.startswith("```"):
        lines = text.splitlines()
        # Remove first line (```json or ```) and last line (```)
        text = "\n".join(lines[1:-1]) if lines[-1].strip() == "```" else "\n".join(lines[1:])

    try:
        data = json.loads(text)
    except json.JSONDecodeError as e:
        print(f"[planner] JSON parse error: {e}")
        return None

    # Validate that required keys are present
    required_keys = {
        "review_focus", "high_risk_chunks",
        "language_specific_pitfalls", "overall_complexity", "estimated_issues"
    }
    missing = required_keys - set(data.keys())
    if missing:
        print(f"[planner] Response missing keys: {missing}. Treating as invalid.")
        return None

    return data


# ---------------------------------------------------------------------------
# Standalone test — run: python agent/planner.py
# ---------------------------------------------------------------------------

if __name__ == "__main__":

    # Simulate the structure summaries that parser.py would produce
    sample_summaries = [
        {
            "filename":    "app/models/user.py",
            "language":    "Python",
            "line_count":  95,
            "functions":   ["__init__", "get_user", "delete_user",
                            "update_password", "validate_email"],
            "classes":     ["UserManager"],
            "chunk_count": 6,
        },
        {
            "filename":    "app/utils/billing.py",
            "language":    "Python",
            "line_count":  60,
            "functions":   ["calculate_discount", "apply_tax",
                            "process_payment", "load_config"],
            "classes":     [],
            "chunk_count": 4,
        },
    ]

    print("=" * 60)
    print("Testing planner with simulated codebase structure...")
    print("=" * 60)

    plan = create_review_plan(sample_summaries)

    print("\n" + "─" * 60)
    print("REVIEW PLAN:")
    print(f"  Focus areas    : {plan['review_focus']}")
    print(f"  High-risk      : {plan['high_risk_chunks']}")
    print(f"  Pitfalls       : {plan['language_specific_pitfalls']}")
    print(f"  Complexity     : {plan['overall_complexity']}")
    print(f"  Est. issues    : {plan['estimated_issues']}")
