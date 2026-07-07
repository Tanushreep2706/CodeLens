"""
auth/storage.py

Handles all file-based storage for users and review history.
Uses JSON files — no database setup needed, perfect for a showcase project.
"""

import json
import os
from pathlib import Path
from datetime import datetime, timezone

# Storage paths
STORAGE_DIR   = Path("data")
USERS_FILE    = STORAGE_DIR / "users.json"
REVIEWS_DIR   = STORAGE_DIR / "reviews"

# Ensure directories exist
STORAGE_DIR.mkdir(exist_ok=True)
REVIEWS_DIR.mkdir(exist_ok=True)


# ---------------------------------------------------------------------------
# Users
# ---------------------------------------------------------------------------

def load_users() -> dict:
    """Load all users from users.json. Returns empty dict if file doesn't exist."""
    if not USERS_FILE.exists():
        return {}
    with open(USERS_FILE, "r") as f:
        return json.load(f)


def save_users(users: dict):
    """Save users dict to users.json."""
    with open(USERS_FILE, "w") as f:
        json.dump(users, f, indent=2)


def user_exists(email: str) -> bool:
    """Check if a user with this email already exists."""
    users = load_users()
    return email in users


def create_user(name: str, email: str, password_hash: str):
    """Create a new user account."""
    users = load_users()
    users[email] = {
        "name": name,
        "email": email,
        "password_hash": password_hash,
        "created_at": datetime.now(timezone.utc).isoformat(),
    }
    save_users(users)


def get_user(email: str) -> dict | None:
    """Get user data by email. Returns None if not found."""
    users = load_users()
    return users.get(email)


# ---------------------------------------------------------------------------
# Review history
# ---------------------------------------------------------------------------

def get_review_history_path(email: str) -> Path:
    """Get the path to a user's review history file."""
    # Use email hash as filename to avoid special characters in filenames
    safe_email = email.replace("@", "_at_").replace(".", "_")
    return REVIEWS_DIR / f"{safe_email}.json"


def load_review_history(email: str) -> list[dict]:
    """Load all reviews for a user. Returns empty list if file doesn't exist."""
    path = get_review_history_path(email)
    if not path.exists():
        return []
    with open(path, "r") as f:
        return json.load(f)


def save_review_to_history(email: str, report: dict):
    """
    Append a review to a user's history.
    Stores: timestamp, source, score, stats, and the full report for re-rendering.
    """
    history = load_review_history(email)
    
    # Extract key info for the dashboard view
    entry = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "source_type": report["metadata"]["source"],
        "source_identifier": report["metadata"]["source_identifier"],
        "score": report["summary"]["overall_score"],
        "stats": report["stats"],
        "full_report": report,  # store everything so we can re-render later
    }
    
    history.append(entry)
    
    # Keep only last 50 reviews to avoid massive files
    if len(history) > 50:
        history = history[-50:]
    
    path = get_review_history_path(email)
    with open(path, "w") as f:
        json.dump(history, f, indent=2)


def get_user_stats(email: str) -> dict:
    """
    Calculate aggregate stats across all of a user's reviews.
    Returns: total_reviews, avg_score, total_critical_issues, total_high_issues
    """
    history = load_review_history(email)
    
    if not history:
        return {
            "total_reviews": 0,
            "avg_score": 0.0,
            "total_critical_issues": 0,
            "total_high_issues": 0,
        }
    
    total_score = sum(r["score"] for r in history)
    total_critical = sum(r["stats"]["critical_count"] for r in history)
    total_high = sum(r["stats"]["high_count"] for r in history)
    
    return {
        "total_reviews": len(history),
        "avg_score": round(total_score / len(history), 1),
        "total_critical_issues": total_critical,
        "total_high_issues": total_high,
    }
