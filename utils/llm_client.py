"""
utils/llm_client.py

Single source of truth for all Gemini API calls.

WHY this file exists:
  If every module made its own genai.configure() call, you'd have duplicated
  setup logic scattered everywhere. One bug in the API key loading would mean
  hunting through 6 files. Instead, every module imports `call_gemini` from
  here — one place to fix, one place to test.
"""

import os
import google.generativeai as genai
from dotenv import load_dotenv

# Load .env file so os.getenv() can see the keys.
# If .env doesn't exist (e.g. in production where env vars are injected
# directly), load_dotenv() silently does nothing — no crash.
load_dotenv()

# Try .env first (local dev), then Streamlit secrets (cloud deployment)
_api_key = os.getenv("GEMINI_API_KEY")

if not _api_key:
    try:
        import streamlit as st
        _api_key = st.secrets.get("GEMINI_API_KEY")
    except Exception:
        pass

if not _api_key:
    raise EnvironmentError(
        "GEMINI_API_KEY not found. "
        "Add it to your .env file locally, or to Streamlit Cloud secrets."
    )

genai.configure(api_key=_api_key)

# The model we use everywhere. Defined once so changing the model later
# means editing exactly one line.
MODEL_NAME = "gemini-2.5-flash"


def call_gemini(
    prompt: str,
    system_prompt: str = "",
    json_mode: bool = False,
) -> str:
    """
    Make a single Gemini API call and return the response text.

    Args:
        prompt:        The user-facing message — what you want the model to do.
        system_prompt: Optional instructions that set the model's behaviour
                       for this call (e.g. "You are a code review expert.
                       Always respond in JSON."). Sent as the system role.
        json_mode:     When True, sets response_mime_type to "application/json".
                       This tells Gemini to constrain its output to valid JSON —
                       much more reliable than just asking it nicely in the prompt.

    Returns:
        The model's response as a plain string.
        Callers are responsible for parsing JSON if they passed json_mode=True.

    Raises:
        RuntimeError: if the API call itself fails (network error, quota, etc.)
    """
    try:
        # Generation config controls HOW the model responds.
        generation_config = {}
        if json_mode:
            # Enforces JSON output at the API level — not just a prompt hint.
            # This is why we use json_mode=True in the planner/analyzer instead
            # of just saying "respond in JSON" in the prompt text.
            generation_config["response_mime_type"] = "application/json"

        model = genai.GenerativeModel(
            model_name=MODEL_NAME,
            system_instruction=system_prompt if system_prompt else None,
            generation_config=generation_config if generation_config else None,
        )

        response = model.generate_content(prompt)
        return response.text

    except Exception as e:
        # Re-raise with a clearer message so callers know where the failure came from.
        raise RuntimeError(f"Gemini API call failed: {e}") from e
