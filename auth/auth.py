"""
auth/auth.py

Handles user authentication: registration, login, password hashing, sessions.
"""

import bcrypt
import streamlit as st
from auth.storage import user_exists, create_user, get_user


def hash_password(password: str) -> str:
    """Hash a password using bcrypt. Returns the hash as a string."""
    salt = bcrypt.gensalt()
    hashed = bcrypt.hashpw(password.encode("utf-8"), salt)
    return hashed.decode("utf-8")


def verify_password(password: str, password_hash: str) -> bool:
    """Verify a password against a stored hash."""
    return bcrypt.checkpw(password.encode("utf-8"), password_hash.encode("utf-8"))


def register_user(name: str, email: str, password: str) -> tuple[bool, str]:
    """
    Register a new user.
    Returns: (success: bool, message: str)
    """
    # Validate inputs
    if not name or not email or not password:
        return False, "All fields are required"
    
    if len(password) < 6:
        return False, "Password must be at least 6 characters"
    
    if user_exists(email):
        return False, "An account with this email already exists"
    
    # Create user
    password_hash = hash_password(password)
    create_user(name, email, password_hash)
    
    return True, "Account created successfully! Please log in."


def login_user(email: str, password: str) -> tuple[bool, str, dict | None]:
    """
    Attempt to log in a user.
    Returns: (success: bool, message: str, user_data: dict | None)
    """
    if not email or not password:
        return False, "Email and password are required", None
    
    user = get_user(email)
    
    if not user:
        return False, "No account found with this email", None
    
    if not verify_password(password, user["password_hash"]):
        return False, "Incorrect password", None
    
    return True, "Login successful!", user


def init_session_state():
    """Initialize session state variables for authentication."""
    if "logged_in" not in st.session_state:
        st.session_state.logged_in = False
    if "user" not in st.session_state:
        st.session_state.user = None


def logout():
    """Log out the current user."""
    st.session_state.logged_in = False
    st.session_state.user = None
    st.rerun()


def is_logged_in() -> bool:
    """Check if a user is currently logged in."""
    return st.session_state.get("logged_in", False)


def get_current_user() -> dict | None:
    """Get the currently logged-in user's data."""
    return st.session_state.get("user")
