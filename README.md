# CodeLens — AI Code Review Agent

CodeLens is a project I built to learn how to combine LLMs with real software engineering workflows. You paste a GitHub repo URL or upload a code file, and the agent reviews it chunk by chunk, finds real bugs, tags them by severity, and compiles everything into a structured report with fix suggestions.

It's not a linter. It reasons about your code — security risks, logic bugs, missing error handling — and tells you specifically what to fix and why.

---

## How it works

The agent runs in 6 steps, not just one big prompt:

1. **Fetch** — pulls code from a public GitHub repo via the REST API, or reads an uploaded file
2. **Parse** — splits each file into logical chunks (functions and classes) using Python's `ast` module for Python files, regex for others
3. **Plan** — sends just the function/class names (not the full code) to Gemini and asks it to make a focused review plan: what categories matter most, which functions are high risk
4. **Analyze** — loops through every chunk and calls Gemini once per chunk, passing the review plan as context so it knows what to look for
5. **Deduplicate** — removes duplicate issues (the same bug found in overlapping chunks), keeps the most detailed version, ranks by severity
6. **Summarize** — one final Gemini call over the full issue list to generate an overall score, top 3 fixes, and strengths

**Why chunk the code instead of sending everything at once?**
Focused input gets better output. "Review this 30-line function" produces specific, line-referenced feedback. "Review this 400-line file" produces generic suggestions. Chunking also means one bad API response doesn't kill the whole review.

**Why the planning step?**
Without it, every chunk gets the same generic prompt. With a planning step, the agent first looks at the codebase structure and decides what to look for — SQL injection risks, missing error handling, etc. — before reviewing a single line. That's what makes it an agent rather than just a "review my code" button.

---

## Setup

**What you need:**
- Python 3.10+
- A Gemini API key (free at [aistudio.google.com/app/apikey](https://aistudio.google.com/app/apikey))

**Steps:**

```bash
# Clone the repo
git clone https://github.com/yourusername/code-review-agent
cd code-review-agent

# Create and activate virtual environment
python -m venv venv
venv\Scripts\activate       # Windows
source venv/bin/activate    # Mac/Linux

# Install dependencies
pip install -r requirements.txt

# Add your API key
# Create a .env file with:
GEMINI_API_KEY=your_key_here

# Run the app
streamlit run app.py
```

Then open `http://localhost:8501` in your browser.

---

## Supported languages

- Python (.py)
- JavaScript (.js)
- TypeScript (.ts)
- Java (.java)
- C++ (.cpp)
- Go (.go)

Python gets the most accurate analysis because we use the built-in `ast` module to extract exact function boundaries. Other languages use regex-based boundary detection with a line-block fallback.

---

## Features

- **User accounts** — register, log in, review history saved per user
- **Personal dashboard** — total reviews, average score, issue counts across all sessions
- **GitHub URL input** — paste any public repo URL, the agent fetches and filters code files automatically
- **File upload** — upload a single file for a quick review
- **Structured issues** — every issue has severity (Critical/High/Medium/Low), category, exact line numbers, and a corrected code snippet
- **Score** — honest 1–10 score with reasoning, not inflated
- **Dark themed UI** — built with Streamlit and custom CSS

---

## Current limitations

- **Public repos only** — no GitHub authentication, so private repos won't work
- **Files under 500 lines work best** — longer files get skipped when fetching from GitHub (uploaded files still process but with less precision)
- **Free tier rate limits** — Gemini's free tier allows 20 requests/day. A repo with 15 files might use up your daily quota. Larger repos work better if you have a paid API key
- **Non-Python analysis is less precise** — regex can't understand code the way `ast` does, so JS/Java/Go boundary detection occasionally misses some functions

---

## What I'd add with more time

- Export report as PDF
- Side-by-side diff view showing original vs fixed code
- Support for private GitHub repos via personal access token
- Persistent storage with a real database (currently uses local JSON files)
- Webhook integration — trigger a review automatically on every git push

---

## Tech stack

- **Python 3.10+**
- **Google Gemini 2.5 Flash** — all LLM calls
- **Streamlit** — UI
- **python-dotenv** — API key management
- **bcrypt** — password hashing
- **requests** — GitHub API calls
- **pygments** — syntax highlighting helpers
