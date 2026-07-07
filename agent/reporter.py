"""
agent/reporter.py

Assembles all pipeline outputs into one clean report object.

WHY a separate reporter instead of just passing dicts around?
  Every stage produces its own output format. The UI shouldn't need to
  know about all of them — it should get one object with a clear, stable
  structure. If we ever change how the analyzer stores issues, we only
  update the reporter, not the UI.

  This is the "single source of truth" for what the UI renders.

Final report structure:
{
    "metadata": {
        "source":               "github_url" | "file_upload",
        "source_identifier":    "https://github.com/..." or "filename.py",
        "files_reviewed":       3,
        "total_chunks_analyzed": 18,
        "timestamp":            "2024-01-15T10:30:00"
    },
    "summary": {
        "overall_score":        6.5,
        "score_reasoning":      "...",
        "top_3_critical_fixes": ["...", "...", "..."],
        "strengths":            ["...", "..."],
        "estimated_fix_time":   "2-3 hours"
    },
    "stats": {
        "total_issues":    8,
        "critical_count":  2,
        "high_count":      3,
        "medium_count":    2,
        "low_count":       1
    },
    "issues": [ ...ranked, deduplicated issue list... ],
    "files_breakdown": [
        {
            "filename":       "utils/billing.py",
            "language":       "Python",
            "chunks_analyzed": 4,
            "issues_found":   3
        },
        ...
    ]
}
"""

from datetime import datetime, timezone


def compile_report(
    source_type: str,
    source_identifier: str,
    file_list: list[dict],
    all_chunks: list[dict],
    ranked_issues: list[dict],
    stats: dict,
    summary: dict,
) -> dict:
    """
    Assemble the final report object from all pipeline outputs.

    Args:
        source_type:       "github_url" or "file_upload"
        source_identifier: the URL or filename the user provided
        file_list:         output of fetcher — list of file dicts
        all_chunks:        output of parser — list of chunk dicts
        ranked_issues:     output of deduplicator — clean, ranked issues
        stats:             output of deduplicator — severity counts
        summary:           output of summarizer — score, reasoning, etc.

    Returns:
        A single report dict ready for the UI to render.
    """

    # --- Metadata ---
    metadata = {
        "source":                source_type,
        "source_identifier":     source_identifier,
        "files_reviewed":        len(file_list),
        "total_chunks_analyzed": len(all_chunks),
        "timestamp":             datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S"),
    }

    # --- Per-file breakdown ---
    # For each file, count how many chunks and issues belong to it.
    # WHY include this? The UI shows a "Files Reviewed" section at the
    # bottom — users want to see which files had the most problems.
    files_breakdown = _build_files_breakdown(file_list, all_chunks, ranked_issues)

    report = {
        "metadata":        metadata,
        "summary":         summary,
        "stats":           stats,
        "issues":          ranked_issues,
        "files_breakdown": files_breakdown,
    }

    print(f"[reporter] Report compiled.")
    print(f"[reporter]   Files    : {metadata['files_reviewed']}")
    print(f"[reporter]   Chunks   : {metadata['total_chunks_analyzed']}")
    print(f"[reporter]   Issues   : {stats['total_issues']} "
          f"({stats['critical_count']} Critical, "
          f"{stats['high_count']} High, "
          f"{stats['medium_count']} Medium, "
          f"{stats['low_count']} Low)")
    print(f"[reporter]   Score    : {summary.get('overall_score', '?')}/10")

    return report


def _build_files_breakdown(
    file_list: list[dict],
    all_chunks: list[dict],
    ranked_issues: list[dict],
) -> list[dict]:
    """
    Build a per-file summary showing chunk count and issue count.

    We derive this from the existing data — no extra API calls needed.
    """
    breakdown = []

    for file_dict in file_list:
        filename = file_dict["filename"]

        # Count chunks that belong to this file
        chunks_for_file = [
            c for c in all_chunks
            if c["filename"] == filename
        ]

        # Count issues that came from this file
        # Issues are stamped with _source_file by the analyzer
        issues_for_file = [
            issue for issue in ranked_issues
            if issue.get("_source_file") == filename
        ]

        breakdown.append({
            "filename":        filename,
            "language":        file_dict["language"],
            "chunks_analyzed": len(chunks_for_file),
            "issues_found":    len(issues_for_file),
        })

    # Sort by issues found descending — most problematic files first
    breakdown.sort(key=lambda x: x["issues_found"], reverse=True)

    return breakdown


# ---------------------------------------------------------------------------
# Standalone test — run: python -m agent.reporter
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    import json

    # Simulate all the inputs the reporter receives from prior stages
    mock_file_list = [
        {"filename": "app/models/user.py",    "language": "Python", "line_count": 95,  "content": ""},
        {"filename": "app/utils/billing.py",  "language": "Python", "line_count": 60,  "content": ""},
    ]

    mock_chunks = [
        {"chunk_name": "UserManager",         "filename": "app/models/user.py",   "chunk_type": "class"},
        {"chunk_name": "UserManager.get_user","filename": "app/models/user.py",   "chunk_type": "function"},
        {"chunk_name": "UserManager.delete",  "filename": "app/models/user.py",   "chunk_type": "function"},
        {"chunk_name": "calculate_discount",  "filename": "app/utils/billing.py", "chunk_type": "function"},
        {"chunk_name": "process_payment",     "filename": "app/utils/billing.py", "chunk_type": "function"},
    ]

    mock_issues = [
        {
            "index": 1, "severity": "Critical", "category": "Security",
            "location": {"function": "get_user", "line_start": 13, "line_end": 16},
            "problem": "SQL injection via f-string.",
            "why_it_matters": "Attacker can read all data.",
            "suggested_fix": {"explanation": "Use parameterized queries.", "corrected_code": "..."},
            "_source_file": "app/models/user.py",
            "_source_chunk": "UserManager.get_user",
            "_source_language": "Python",
        },
        {
            "index": 2, "severity": "Critical", "category": "Bug",
            "location": {"function": "load_config", "line_start": 32, "line_end": 36},
            "problem": "No error handling for missing file.",
            "why_it_matters": "App crashes on deployment.",
            "suggested_fix": {"explanation": "Add try/except.", "corrected_code": "..."},
            "_source_file": "app/utils/billing.py",
            "_source_chunk": "process_payment",
            "_source_language": "Python",
        },
        {
            "index": 3, "severity": "High", "category": "Bug",
            "location": {"function": "calculate_discount", "line_start": 26, "line_end": 29},
            "problem": "No input validation.",
            "why_it_matters": "Silent wrong results.",
            "suggested_fix": {"explanation": "Validate inputs.", "corrected_code": "..."},
            "_source_file": "app/utils/billing.py",
            "_source_chunk": "calculate_discount",
            "_source_language": "Python",
        },
    ]

    mock_stats = {
        "total_issues": 3, "critical_count": 2,
        "high_count": 1,   "medium_count": 0, "low_count": 0,
    }

    mock_summary = {
        "overall_score":        4.0,
        "score_reasoning":      "Two critical issues pose serious security and reliability risks.",
        "top_3_critical_fixes": [
            "Fix SQL injection in get_user()",
            "Add error handling to load_config()",
            "Add input validation to calculate_discount()",
        ],
        "strengths":           ["Clear function naming", "Logical class structure"],
        "estimated_fix_time":  "2-3 hours",
    }

    print("=" * 60)
    print("Testing reporter...")
    print("=" * 60)

    report = compile_report(
        source_type="github_url",
        source_identifier="https://github.com/example/myapp",
        file_list=mock_file_list,
        all_chunks=mock_chunks,
        ranked_issues=mock_issues,
        stats=mock_stats,
        summary=mock_summary,
    )

    print("\n" + "─" * 60)
    print("REPORT STRUCTURE (pretty-printed):\n")
    # Print everything except the full issues list to keep output readable
    preview = {k: v for k, v in report.items() if k != "issues"}
    preview["issues"] = f"[{len(report['issues'])} issues — omitted for brevity]"
    print(json.dumps(preview, indent=2))
