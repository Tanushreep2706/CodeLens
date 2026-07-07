"""
agent/fetcher.py

Handles two input paths — GitHub URL and local file upload — and normalizes
both into the same list-of-dicts format so the rest of the pipeline doesn't
need to know where the code came from.

Output format (both paths return this):
[
    {
        "filename":   "utils/helper.py",
        "language":   "Python",
        "content":    "def foo(): ...",
        "line_count": 42
    },
    ...
]
"""

import requests

# ---------------------------------------------------------------------------
# Language detection
# ---------------------------------------------------------------------------

# Maps file extensions to human-readable language names.
# Defined once here so both GitHub and upload paths use identical detection.
EXTENSION_TO_LANGUAGE = {
    ".py":   "Python",
    ".js":   "JavaScript",
    ".java": "Java",
    ".cpp":  "C++",
    ".ts":   "TypeScript",
    ".go":   "Go",
}

# Files longer than this will be skipped.
# WHY 500? Gemini's context window is large, but sending huge files produces
# vague, low-quality feedback. Keeping files small means the LLM can focus.
# In Stage 3 we chunk further, but this is the first gate.
MAX_LINE_COUNT = 500


def _detect_language(filename: str) -> str | None:
    """
    Return the language name for a given filename, or None if unsupported.
    Works by checking the file extension against our known map.
    """
    # Extract extension including the dot, e.g. "helper.py" → ".py"
    dot_index = filename.rfind(".")
    if dot_index == -1:
        return None  # No extension at all
    ext = filename[dot_index:].lower()
    return EXTENSION_TO_LANGUAGE.get(ext)  # Returns None if not in map


def _build_file_dict(filename: str, content: str, language: str) -> dict:
    """
    Package a file's data into the standard format the pipeline expects.
    Centralizing this means if we ever add a new field, we add it in one place.
    """
    lines = content.splitlines()
    return {
        "filename":   filename,
        "language":   language,
        "content":    content,
        "line_count": len(lines),
    }


# ---------------------------------------------------------------------------
# PATH A — GitHub URL
# ---------------------------------------------------------------------------

def fetch_github_repo(url: str) -> list[dict]:
    """
    Fetch all supported code files from a public GitHub repository.

    Args:
        url: A GitHub repo URL, e.g. "https://github.com/username/repo"
             Also handles URLs with trailing slashes or extra path segments.

    Returns:
        List of file dicts in the standard format.
        Returns an empty list if the repo is unreachable or has no valid files.

    Raises:
        ValueError: if the URL doesn't look like a GitHub repo URL.
    """
    # --- Parse owner and repo name from the URL ---
    # We need these to build GitHub API calls.
    # e.g. "https://github.com/pallets/flask" → owner="pallets", repo="flask"
    try:
        # Strip trailing slashes, then split on "github.com/"
        clean_url = url.strip().rstrip("/")
        parts = clean_url.split("github.com/")
        if len(parts) < 2:
            raise ValueError("Not a GitHub URL")
        path_parts = parts[1].split("/")
        owner = path_parts[0]
        repo  = path_parts[1]
    except (IndexError, ValueError):
        raise ValueError(
            f"Could not parse GitHub URL: '{url}'. "
            "Expected format: https://github.com/username/repo"
        )

    # --- Fetch the full file tree using GitHub's Git Trees API ---
    # WHY use the tree API instead of scraping the web page?
    # The API gives us a structured list of every file path in the repo —
    # no HTML parsing, no rate-limit tricks. It's the official way.
    # "recursive=1" means we get files in subdirectories too, not just root.
    tree_url = f"https://api.github.com/repos/{owner}/{repo}/git/trees/HEAD?recursive=1"

    headers = {
        # GitHub strongly recommends sending this header. Without it, you get
        # an older API version that may behave differently.
        "Accept": "application/vnd.github+json"
    }

    print(f"[fetcher] Fetching file tree for {owner}/{repo}...")
    tree_response = requests.get(tree_url, headers=headers, timeout=15)

    if tree_response.status_code == 404:
        raise ValueError(f"Repo not found: {owner}/{repo}. Is it public?")
    if tree_response.status_code != 200:
        raise RuntimeError(
            f"GitHub API error {tree_response.status_code}: {tree_response.text[:200]}"
        )

    tree_data = tree_response.json()
    all_files = tree_data.get("tree", [])

    # --- Filter to only code files we support ---
    code_files = [
        f for f in all_files
        if f.get("type") == "blob"           # "blob" = file, "tree" = directory
        and _detect_language(f["path"])       # extension is in our supported list
    ]

    print(f"[fetcher] Found {len(code_files)} supported code files in repo.")

    # --- Fetch the content of each file ---
    results = []
    for file_info in code_files:
        filepath = file_info["path"]
        language = _detect_language(filepath)

        # Fetch raw file content directly — simpler than base64-decoding the
        # contents API response.
        raw_url = f"https://raw.githubusercontent.com/{owner}/{repo}/HEAD/{filepath}"

        try:
            content_response = requests.get(raw_url, headers=headers, timeout=15)
            if content_response.status_code != 200:
                print(f"[fetcher] Skipping {filepath} — could not fetch (status {content_response.status_code})")
                continue

            content = content_response.text
            line_count = len(content.splitlines())

            # Skip files that are too long — context window protection.
            if line_count > MAX_LINE_COUNT:
                print(f"[fetcher] Skipping {filepath} — {line_count} lines exceeds limit of {MAX_LINE_COUNT}")
                continue

            file_dict = _build_file_dict(filepath, content, language)
            results.append(file_dict)
            print(f"[fetcher] ✓ {filepath} ({language}, {line_count} lines)")

        except requests.RequestException as e:
            # One bad file shouldn't kill the whole fetch — log and move on.
            print(f"[fetcher] Skipping {filepath} — network error: {e}")
            continue

    print(f"[fetcher] Done. {len(results)} files ready for analysis.")
    return results


# ---------------------------------------------------------------------------
# PATH B — File Upload
# ---------------------------------------------------------------------------

def fetch_uploaded_file(filename: str, content_bytes: bytes) -> list[dict]:
    """
    Process a single file uploaded through Streamlit's file uploader.

    Args:
        filename:      Original filename, e.g. "my_script.py"
        content_bytes: Raw bytes from Streamlit's UploadedFile.read()

    Returns:
        A single-item list in the same format as fetch_github_repo().
        Returns empty list if the file type isn't supported.

    WHY return a list even for a single file?
    Because the rest of the pipeline always expects a list. If we returned
    a plain dict here, every downstream function would need an if/else to
    handle both cases. Uniform output = simpler pipeline.
    """
    language = _detect_language(filename)

    if language is None:
        print(f"[fetcher] Unsupported file type: '{filename}'")
        return []

    # Decode bytes to string. We try UTF-8 first (covers nearly all code files).
    # If that fails, we fall back to latin-1 which never raises on any byte value.
    try:
        content = content_bytes.decode("utf-8")
    except UnicodeDecodeError:
        content = content_bytes.decode("latin-1")

    line_count = len(content.splitlines())

    if line_count > MAX_LINE_COUNT:
        print(
            f"[fetcher] Warning: file is {line_count} lines — "
            f"exceeds {MAX_LINE_COUNT} line limit. It will still be processed "
            "but results may be less precise."
        )
        # For uploads we warn but don't skip — the user explicitly chose this file.

    file_dict = _build_file_dict(filename, content, language)
    print(f"[fetcher] ✓ Uploaded file: {filename} ({language}, {line_count} lines)")
    return [file_dict]


# ---------------------------------------------------------------------------
# Quick standalone test — run this file directly to verify it works
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    # Replace with any small public repo to test.
    # This one is a simple Python project — fast to fetch.
    TEST_URL = "https://github.com/pallets/click"

    print("=" * 60)
    print("Testing GitHub fetch...")
    print("=" * 60)

    try:
        files = fetch_github_repo(TEST_URL)

        if not files:
            print("No files returned — check the URL or the repo's file types.")
        else:
            print(f"\n{'─'*60}")
            print(f"RESULT: {len(files)} files fetched\n")
            for f in files:
                print(f"  📄 {f['filename']}")
                print(f"     Language  : {f['language']}")
                print(f"     Lines     : {f['line_count']}")
                print(f"     Content   : {f['content'][:80].strip()!r}...")
                print()
    except (ValueError, RuntimeError) as e:
        print(f"ERROR: {e}")
