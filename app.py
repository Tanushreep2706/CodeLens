"""
app.py — CodeLens Main Application
"""

import streamlit as st

st.set_page_config(
    page_title="CodeLens",
    page_icon="🔬",
    layout="wide",
    initial_sidebar_state="collapsed",
)

from agent.fetcher      import fetch_github_repo, fetch_uploaded_file
from agent.parser       import parse_files
from agent.planner      import create_review_plan
from agent.analyzer     import analyze_chunks
from agent.deduplicator import process_issues
from agent.summarizer   import generate_summary
from agent.reporter     import compile_report

from auth.auth         import init_session_state, is_logged_in, get_current_user, logout
from auth.login_page   import render_auth_page
from auth.dashboard    import render_dashboard
from auth.storage      import save_review_to_history

# ── Accent color constant (change here to retheme everything) ──
ACCENT      = "#00CEC9"
ACCENT_DIM  = "rgba(0,206,201,0.15)"
ACCENT_BORDER = "rgba(0,206,201,0.3)"

SEVERITY_COLORS = {"Critical":"#FF4757","High":"#FF6B35","Medium":"#FFA502","Low":"#57606F"}
SEVERITY_BG     = {"Critical":"#FF475718","High":"#FF6B3518","Medium":"#FFA50218","Low":"#57606F18"}


def inject_styles():
    # Part 1: plain string CSS (no f-string variables needed)
    st.markdown("""
    <link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700;800&family=JetBrains+Mono:wght@400;500&family=Space+Grotesk:wght@700;800&display=swap" rel="stylesheet">
    <style>
    html,body,[data-testid="stAppViewContainer"],[data-testid="stMain"]{
        background:linear-gradient(160deg,#060912 0%,#0B1120 100%) !important;
        color:#E8E8E8 !important;
        font-family:'Inter',sans-serif !important;
    }
    #MainMenu,footer,header{visibility:hidden;}
    html{scroll-behavior:smooth;}
    [data-testid="InputInstructions"]{display:none !important;}
    small.e1y5xkzssl{display:none !important;}
    h1,h2,h3,h4{font-family:'Inter',sans-serif !important;color:#E8E8E8 !important;}
    p,li,label{font-family:'Inter',sans-serif !important;font-size:15px;color:#E8E8E8;}
    .card{
        background:rgba(13,19,36,0.85);
        border:1px solid rgba(255,255,255,0.07);
        border-radius:14px;padding:22px 26px;margin-bottom:18px;
        box-shadow:0 6px 28px rgba(0,0,0,0.35);
        transition:transform .2s ease,box-shadow .2s ease;
    }
    .card:hover{transform:translateY(-2px);box-shadow:0 10px 36px rgba(0,0,0,0.5);}
    .card-critical{border-left:4px solid #FF4757;box-shadow:0 0 18px rgba(255,71,87,0.18);}
    .card-high{border-left:4px solid #FF6B35;box-shadow:0 0 18px rgba(255,107,53,0.14);}
    .card-medium{border-left:4px solid #FFA502;box-shadow:0 0 18px rgba(255,165,2,0.12);}
    .card-low{border-left:4px solid #57606F;}
    .badge{display:inline-block;padding:3px 11px;border-radius:14px;font-size:11px;
           font-weight:700;font-family:'Inter',sans-serif;margin-right:6px;
           text-transform:uppercase;letter-spacing:.5px;}
    .badge-critical{background:linear-gradient(135deg,#FF4757,#FF6B87);color:#fff;}
    .badge-high{background:linear-gradient(135deg,#FF6B35,#FF8C55);color:#fff;}
    .badge-medium{background:linear-gradient(135deg,#FFA502,#FFB732);color:#000;}
    .badge-low{background:linear-gradient(135deg,#57606F,#6B7585);color:#fff;}
    .stat-pill{display:inline-block;padding:5px 14px;border-radius:18px;font-size:13px;
               font-weight:700;margin-right:8px;margin-bottom:6px;font-family:'Inter',sans-serif;}
    .step-pill{display:inline-block;padding:5px 14px;border-radius:18px;font-size:12px;
               font-weight:700;margin-right:7px;font-family:'Inter',sans-serif;}
    .step-pending{background:rgba(255,255,255,.04);color:#9BA3AF;border:1px solid rgba(255,255,255,.08);}
    .step-done{background:linear-gradient(135deg,#3B82F6,#6366F1);color:#fff;box-shadow:0 4px 10px rgba(99,102,241,.28);}
    @keyframes glow{
        from{box-shadow:0 0 4px rgba(99,102,241,.2);}
        to{box-shadow:0 0 14px rgba(99,102,241,.6);}
    }
    [data-testid="stButton"]>button,
    [data-testid="stFormSubmitButton"]>button,
    [data-testid="stPopover"]>button,
    button[kind="secondary"],
    button[kind="primary"]{
        background:linear-gradient(135deg,#3B82F6,#6366F1) !important;
        color:#fff !important;border:none !important;border-radius:10px !important;
        font-family:'Inter',sans-serif !important;font-weight:700 !important;
        font-size:15px !important;padding:12px 0 !important;width:100% !important;
        box-shadow:0 4px 18px rgba(99,102,241,.32) !important;
        transition:all .25s ease !important;
    }
    [data-testid="stButton"]>button:hover,
    [data-testid="stFormSubmitButton"]>button:hover,
    [data-testid="stPopover"]>button:hover{
        background:linear-gradient(135deg,#2563EB,#4F46E5) !important;
        box-shadow:0 8px 26px rgba(99,102,241,.5) !important;
        transform:translateY(-2px) !important;
    }
    [data-testid="stTabs"] [role="tablist"]{
        background:transparent !important;border-radius:0 !important;padding:0 !important;
        border-bottom:1px solid rgba(255,255,255,0.08) !important;
    }
    [data-testid="stTabs"] [role="tab"]{
        font-family:'Inter',sans-serif !important;color:#9BA3AF !important;
        font-size:14px !important;font-weight:600 !important;border-radius:0 !important;
        background:transparent !important;border:none !important;
        padding:10px 20px !important;
    }
    [data-testid="stTabs"] [role="tab"][aria-selected="true"]{
        background:transparent !important;color:#E8E8E8 !important;
        border-bottom:2px solid #F97316 !important;
    }
    [data-testid="stExpander"]{
        background:rgba(7,11,24,.9) !important;
        border:1px solid rgba(99,102,241,0.25) !important;border-radius:10px !important;
    }
    [data-testid="stExpander"] summary{
        color:#818CF8 !important;font-family:'Inter',sans-serif !important;
        font-size:13px !important;font-weight:600 !important;
    }
    code,pre,[data-testid="stCode"]{
        font-family:'JetBrains Mono',monospace !important;font-size:13px !important;
        background:rgba(4,7,18,.98) !important;
        border:1px solid rgba(99,102,241,0.2) !important;border-radius:8px !important;
    }
    [data-testid="stTextInput"] input{
        background:rgba(10,15,30,.95) !important;color:#E8E8E8 !important;
        border:1px solid rgba(99,102,241,0.3) !important;border-radius:10px !important;
        font-family:'Inter',sans-serif !important;font-size:15px !important;
        transition:border-color .3s,box-shadow .3s !important;
    }
    [data-testid="stTextInput"] input:focus{
        border-color:#6366F1 !important;
        box-shadow:0 0 0 3px rgba(99,102,241,0.15) !important;
    }
    [data-testid="stFileUploader"]{
        background:rgba(10,15,30,.7) !important;
        border:2px dashed rgba(99,102,241,0.3) !important;border-radius:12px !important;
    }
    .step-current{
        background:rgba(99,102,241,0.15);color:#818CF8;
        border:2px solid #6366F1;animation:glow 1s ease-in-out infinite alternate;
    }
    .card-strength{border-left:4px solid #34D399;box-shadow:0 0 18px rgba(52,211,153,0.12);}
    .badge-category{background:rgba(99,102,241,0.12);color:#818CF8;border:1px solid rgba(99,102,241,0.25);}
    .text-secondary{color:#9BA3AF;font-size:14px;}
    .fix-time{display:inline-block;background:rgba(99,102,241,0.1);color:#818CF8;
              border:1px solid rgba(99,102,241,0.25);border-radius:10px;
              padding:4px 14px;font-size:13px;font-family:'Inter',sans-serif;font-weight:600;}
    @keyframes fadeInUp{
        from{opacity:0;transform:translateY(14px);}
        to{opacity:1;transform:translateY(0);}
    }
    .fade-in{animation:fadeInUp .4s ease forwards;}
    .block-container{padding-top:1.5rem !important;}
    </style>
    """, unsafe_allow_html=True)


# ── Progress tracker ──────────────────────────────────────────────────────
STEPS = ["Fetching","Parsing","Planning","Analyzing","Compiling","Done"]

def render_progress(current_step: int, detail: str = ""):
    pills = ""
    for i, step in enumerate(STEPS):
        if i < current_step:
            pills += f'<span class="step-pill step-done">✓ {step}</span>'
        elif i == current_step:
            pills += f'<span class="step-pill step-current">⟳ {step}</span>'
        else:
            pills += f'<span class="step-pill step-pending">{step}</span>'
    det = f'<div style="margin-top:10px;color:{ACCENT};font-size:13px;font-weight:500;">↳ {detail}</div>' if detail else ""
    st.markdown(f"""
    <div class="card" style="border:1px solid {ACCENT_BORDER};margin-bottom:22px;">
        <div style="font-size:11px;color:#9BA3AF;font-weight:700;letter-spacing:1.5px;
                    text-transform:uppercase;margin-bottom:10px;">Review In Progress</div>
        {pills}{det}
    </div>""", unsafe_allow_html=True)


# ── Navbar with profile dropdown ─────────────────────────────────────────
def render_navbar():
    user    = get_current_user()
    name    = user["name"] if user else ""
    initial = name[0].upper() if name else "?"

    col_logo, col_nav, col_user = st.columns([2, 3, 2])

    with col_logo:
        st.markdown(f"""
        <div style="display:flex;align-items:center;gap:10px;padding:8px 0;">
            <div style="width:36px;height:36px;border-radius:9px;
                        background:linear-gradient(135deg,#3B82F6,#6366F1);
                        display:flex;align-items:center;justify-content:center;
                        font-size:18px;box-shadow:0 4px 12px rgba(99,102,241,.35);">🔬</div>
            <span style="font-family:'Space Grotesk',sans-serif;font-size:22px;font-weight:800;
                         color:#E8E8E8;letter-spacing:-.5px;">CodeLens</span>
        </div>""", unsafe_allow_html=True)

    with col_nav:
        n1, n2 = st.columns(2)
        with n1:
            if st.button("📋 Dashboard", key="nav_dashboard", use_container_width=True):
                st.session_state.page = "dashboard"; st.rerun()
        with n2:
            if st.button("🔍 New Review", key="nav_review", use_container_width=True):
                st.session_state.page = "review"; st.rerun()

    with col_user:
        # Profile dropdown using st.popover
        with st.popover(f"  {initial}  {name.split()[0]}", use_container_width=True):
            st.markdown(f"""
            <div style="padding:4px 0 10px 0;border-bottom:1px solid rgba(255,255,255,.08);margin-bottom:10px;">
                <div style="font-weight:700;color:#E8E8E8;font-size:15px;">{name}</div>
                <div style="color:#9BA3AF;font-size:12px;">{user['email']}</div>
            </div>""", unsafe_allow_html=True)

            if st.button("📋  My Dashboard",    key="pop_dashboard", use_container_width=True):
                st.session_state.page = "dashboard"; st.rerun()
            if st.button("🔍  New Review",       key="pop_review",    use_container_width=True):
                st.session_state.page = "review";    st.rerun()
            if st.button("⚙️  Settings",          key="pop_settings",  use_container_width=True):
                st.session_state.page = "settings";  st.rerun()
            st.markdown('<div style="height:4px;"></div>', unsafe_allow_html=True)
            if st.button("🚪  Sign Out",          key="pop_signout",   use_container_width=True):
                logout()

    st.markdown(f"""<div style="height:1px;background:linear-gradient(90deg,transparent,
                {ACCENT_BORDER},transparent);margin:6px 0 26px 0;"></div>""",
                unsafe_allow_html=True)


# ── Settings page ─────────────────────────────────────────────────────────
def render_settings():
    user = get_current_user()
    st.markdown(f"""
    <div style="font-size:24px;font-weight:800;color:#E8E8E8;margin-bottom:6px;">⚙️ Settings</div>
    <div style="color:#9BA3AF;font-size:14px;margin-bottom:28px;">Manage your account</div>
    """, unsafe_allow_html=True)

    st.markdown(f"""
    <div class="card" style="max-width:500px;">
        <div style="font-size:13px;color:{ACCENT};font-weight:700;
                    text-transform:uppercase;letter-spacing:1px;margin-bottom:14px;">Account Info</div>
        <div style="display:flex;gap:12px;align-items:center;margin-bottom:4px;">
            <div style="width:48px;height:48px;border-radius:50%;
                        background:linear-gradient(135deg,#00B894,{ACCENT});
                        display:flex;align-items:center;justify-content:center;
                        font-size:20px;font-weight:800;color:#fff;">
                {user['name'][0].upper()}
            </div>
            <div>
                <div style="font-weight:700;color:#E8E8E8;font-size:16px;">{user['name']}</div>
                <div style="color:#9BA3AF;font-size:13px;">{user['email']}</div>
            </div>
        </div>
        <div style="margin-top:14px;color:#9BA3AF;font-size:12px;">
            Member since {user.get('created_at','')[:10]}
        </div>
    </div>
    """, unsafe_allow_html=True)

    if st.button("← Back to Dashboard", use_container_width=False):
        st.session_state.page = "dashboard"; st.rerun()


# ── Score card ────────────────────────────────────────────────────────────
def render_score_card(summary, stats):
    score     = summary.get("overall_score", 0)
    reasoning = summary.get("score_reasoning", "")
    fix_time  = summary.get("estimated_fix_time", "")

    if   score >= 8: sg = "linear-gradient(135deg,#2ED573,#7BED9F)"
    elif score >= 6: sg = "linear-gradient(135deg,#FFA502,#FFD32A)"
    elif score >= 4: sg = f"linear-gradient(135deg,#FF6B35,#FF8C55)"
    else:            sg = "linear-gradient(135deg,#FF4757,#FF6B87)"

    pills = ""
    for sev,key in [("Critical","critical_count"),("High","high_count"),
                    ("Medium","medium_count"),("Low","low_count")]:
        c = stats.get(key,0)
        if c:
            col = SEVERITY_COLORS[sev]; bg = SEVERITY_BG[sev]
            pills += f'<span class="stat-pill" style="background:{bg};color:{col};border:1px solid {col}44;">{c} {sev}</span>'

    st.markdown(f"""
    <div class="card fade-in" style="border:1px solid rgba(255,255,255,.07);
         background:linear-gradient(135deg,rgba(13,19,36,.98),rgba(7,11,24,.98));">
        <div style="display:flex;align-items:center;gap:32px;flex-wrap:wrap;">
            <div style="text-align:center;min-width:110px;">
                <div style="font-family:Inter,sans-serif;font-size:72px;font-weight:800;
                             background:{sg};-webkit-background-clip:text;
                             -webkit-text-fill-color:transparent;background-clip:text;
                             line-height:1;letter-spacing:-2px;">{score}</div>
                <div style="font-size:17px;color:#9BA3AF;margin-top:2px;">/ 10</div>
                <div style="font-size:10px;color:#9BA3AF;margin-top:4px;
                             text-transform:uppercase;letter-spacing:1px;">Overall Score</div>
            </div>
            <div style="flex:1;min-width:200px;">
                <div style="margin-bottom:12px;">{pills}</div>
                <p style="color:#C8C8D0;font-size:14px;line-height:1.6;margin:0 0 12px 0;">{reasoning}</p>
                <span class="fix-time">⏱ {fix_time}</span>
            </div>
        </div>
    </div>""", unsafe_allow_html=True)


def render_top_fixes(summary):
    fixes = summary.get("top_3_critical_fixes", [])
    if not fixes: return
    st.markdown(f'<div style="font-size:11px;color:#FF6B87;font-weight:700;letter-spacing:1.5px;text-transform:uppercase;margin-bottom:10px;">🚨 Top 3 Critical Fixes</div>', unsafe_allow_html=True)
    for i, fix in enumerate(fixes[:3], 1):
        st.markdown(f"""
        <div style="display:flex;gap:12px;margin-bottom:10px;padding:12px 16px;
                    background:linear-gradient(135deg,rgba(255,71,87,.07),rgba(13,19,36,.9));
                    border:1px solid rgba(255,71,87,.22);border-radius:10px;">
            <span style="background:linear-gradient(135deg,#FF4757,#FF6B87);color:#fff;
                         border-radius:50%;width:26px;height:26px;min-width:26px;
                         display:flex;align-items:center;justify-content:center;
                         font-weight:800;font-size:12px;">{i}</span>
            <span style="color:#E8E8E8;font-size:14px;line-height:1.5;padding-top:3px;">{fix}</span>
        </div>""", unsafe_allow_html=True)


def render_strengths(summary):
    strengths = summary.get("strengths", [])
    if not strengths: return
    st.markdown(f'<div style="font-size:11px;color:{ACCENT};font-weight:700;letter-spacing:1.5px;text-transform:uppercase;margin-bottom:10px;">💪 What This Code Does Well</div>', unsafe_allow_html=True)
    for s in strengths:
        st.markdown(f"""
        <div style="display:flex;gap:10px;margin-bottom:8px;padding:11px 15px;
                    background:linear-gradient(135deg,rgba(0,206,201,.07),rgba(13,19,36,.9));
                    border:1px solid rgba(0,206,201,.18);border-radius:9px;">
            <span style="color:{ACCENT};font-size:16px;line-height:1.3;">✓</span>
            <span style="color:#C8C8D0;font-size:14px;line-height:1.5;">{s}</span>
        </div>""", unsafe_allow_html=True)


def render_issues(issues):
    if not issues:
        st.markdown('<div class="card" style="text-align:center;padding:40px;"><div style="font-size:36px;margin-bottom:10px;">🎉</div><p style="color:#9BA3AF;font-size:15px;">No issues found!</p></div>', unsafe_allow_html=True)
        return
    groups = {"Critical":[],"High":[],"Medium":[],"Low":[]}
    for issue in issues:
        groups.setdefault(issue.get("severity","Low"),[]).append(issue)
    for sev in ["Critical","High","Medium","Low"]:
        grp = groups.get(sev,[])
        if not grp: continue
        col = SEVERITY_COLORS[sev]; bg = SEVERITY_BG[sev]
        st.markdown(f'<div style="display:flex;align-items:center;gap:10px;margin:26px 0 12px 0;"><span style="background:{bg};color:{col};border:1px solid {col}55;border-radius:18px;padding:4px 14px;font-size:12px;font-weight:700;">{sev}</span><span style="color:#9BA3AF;font-size:12px;">{len(grp)} issue{"s" if len(grp)>1 else ""}</span><div style="flex:1;height:1px;background:linear-gradient(90deg,{col}33,transparent);"></div></div>', unsafe_allow_html=True)
        for issue in grp:
            _render_issue_card(issue, sev)

def _render_issue_card(issue, sev):
    color = SEVERITY_COLORS.get(sev,"#57606F")
    cat   = issue.get("category","")
    loc   = issue.get("location",{})
    fn    = loc.get("function","unknown")
    ls,le = loc.get("line_start","?"), loc.get("line_end","?")
    fname = issue.get("_source_file","")
    prob  = issue.get("problem","")
    matt  = issue.get("why_it_matters","")
    fix   = issue.get("suggested_fix",{})
    fexp  = fix.get("explanation","")
    fcode = fix.get("corrected_code","")
    lang  = issue.get("_source_language","python").lower()
    idx   = issue.get("index","")
    st.markdown(f"""<div style="background:linear-gradient(135deg,rgba(13,19,36,.98),rgba(7,11,24,.98));border:1px solid rgba(255,255,255,.06);border-left:3px solid {color};border-radius:11px;padding:16px 20px;margin-bottom:9px;box-shadow:0 3px 16px rgba(0,0,0,.3);"><div style="display:flex;align-items:center;gap:7px;margin-bottom:10px;flex-wrap:wrap;"><span style="color:#9BA3AF;font-size:10px;font-weight:700;background:rgba(255,255,255,.04);padding:2px 7px;border-radius:5px;">#{idx}</span><span class="badge badge-category">{cat}</span><span style="color:#9BA3AF;font-size:11px;">📄 <span style="color:{ACCENT};">{fname}</span> · <code style="font-family:JetBrains Mono,monospace;font-size:11px;color:#74B9FF;background:rgba(0,206,201,.08);padding:2px 5px;border-radius:4px;">{fn}</code> · lines {ls}–{le}</span></div><p style="color:#E8E8F0;font-size:14px;margin:0 0 7px 0;font-weight:600;line-height:1.5;">{prob}</p><p style="color:#9BA3AF;font-size:13px;margin:0;line-height:1.5;">{matt}</p></div>""", unsafe_allow_html=True)
    if fexp or fcode:
        with st.expander("🔧 View Fix", expanded=False):
            if fexp: st.markdown(f'<p style="color:#C8C8D0;font-size:13px;margin-bottom:10px;line-height:1.6;">{fexp}</p>', unsafe_allow_html=True)
            if fcode: st.code(fcode, language=lang)

def render_files_breakdown(files_breakdown, metadata):
    st.markdown(f'<div style="font-size:11px;color:{ACCENT};font-weight:700;letter-spacing:1.5px;text-transform:uppercase;margin-bottom:12px;">📁 Files Reviewed</div>', unsafe_allow_html=True)
    st.markdown(f'<div style="color:#9BA3AF;font-size:13px;margin-bottom:14px;">{metadata["files_reviewed"]} file{"s" if metadata["files_reviewed"]!=1 else ""} · {metadata["total_chunks_analyzed"]} chunks · {metadata["timestamp"]} UTC</div>', unsafe_allow_html=True)
    for f in files_breakdown:
        ic = "#FF4757" if f["issues_found"]>2 else "#FFA502" if f["issues_found"]>0 else ACCENT
        st.markdown(f'<div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:8px;padding:12px 18px;margin-bottom:7px;background:rgba(13,19,36,.7);border:1px solid rgba(255,255,255,.05);border-radius:9px;"><div><span style="font-family:JetBrains Mono,monospace;font-size:12px;color:{ACCENT};">{f["filename"]}</span><span style="color:#9BA3AF;font-size:10px;margin-left:9px;background:rgba(255,255,255,.04);padding:2px 7px;border-radius:5px;">{f["language"]}</span></div><div style="display:flex;gap:16px;"><span style="color:#9BA3AF;font-size:12px;">{f["chunks_analyzed"]} chunks</span><span style="color:{ic};font-size:12px;font-weight:700;">{f["issues_found"]} issue{"s" if f["issues_found"]!=1 else ""}</span></div></div>', unsafe_allow_html=True)

def render_report(report):
    summary, stats, issues = report["summary"], report["stats"], report["issues"]
    metadata, files = report["metadata"], report["files_breakdown"]
    st.markdown(f'<div style="height:1px;background:linear-gradient(90deg,transparent,{ACCENT_BORDER},transparent);margin:18px 0 26px 0;"></div>', unsafe_allow_html=True)
    c1,c2 = st.columns([3,2])
    with c1: render_score_card(summary,stats)
    with c2: render_top_fixes(summary); render_strengths(summary)
    st.markdown(f'<div style="height:1px;background:linear-gradient(90deg,transparent,{ACCENT_BORDER},transparent);margin:18px 0 22px 0;"></div>', unsafe_allow_html=True)
    st.markdown(f'<div style="font-size:11px;color:{ACCENT};font-weight:700;letter-spacing:1.5px;text-transform:uppercase;margin-bottom:4px;">📋 All Issues</div>', unsafe_allow_html=True)
    render_issues(issues)
    st.markdown(f'<div style="height:1px;background:linear-gradient(90deg,transparent,{ACCENT_BORDER},transparent);margin:22px 0;"></div>', unsafe_allow_html=True)
    render_files_breakdown(files, metadata)


# ── Pipeline ──────────────────────────────────────────────────────────────
def run_pipeline(source_type, source_identifier, file_list, progress_placeholder):
    with progress_placeholder: render_progress(1,"Parsing code into reviewable chunks...")
    chunks, summaries = parse_files(file_list)
    with progress_placeholder: render_progress(2,"Planning review based on codebase structure...")
    plan = create_review_plan(summaries)
    with progress_placeholder: render_progress(3,f"Analyzing {len(chunks)} chunks...")
    all_issues = _analyze_with_progress(chunks, plan, progress_placeholder)
    with progress_placeholder: render_progress(4,"Deduplicating and ranking issues...")
    ranked_issues, stats = process_issues(all_issues)
    with progress_placeholder: render_progress(4,"Generating summary...")
    summary = generate_summary(ranked_issues, stats)
    report  = compile_report(
        source_type=source_type, source_identifier=source_identifier,
        file_list=file_list, all_chunks=chunks,
        ranked_issues=ranked_issues, stats=stats, summary=summary,
    )
    with progress_placeholder: render_progress(5,"Review complete!")
    return report

def _analyze_with_progress(chunks, plan, pp):
    import time
    from agent.analyzer import _analyze_chunk, MIN_CHUNK_LINES, RATE_LIMIT_DELAY
    hr    = set(plan.get("high_risk_chunks",[]))
    pri   = [c for c in chunks if c["chunk_name"] in hr]
    norm  = [c for c in chunks if c["chunk_name"] not in hr]
    rev   = [c for c in (pri+norm) if (c["end_line"]-c["start_line"]+1)>=MIN_CHUNK_LINES]
    total = len(rev); all_issues = []
    for i,chunk in enumerate(rev,1):
        with pp: render_progress(3,f"Analyzing chunk {i} of {total}: {chunk['chunk_name']}")
        all_issues.extend(_analyze_chunk(chunk,plan))
        if i<total: time.sleep(RATE_LIMIT_DELAY)
    return all_issues


# ── Review page ───────────────────────────────────────────────────────────
def render_review_page():
    st.markdown(f'<div style="font-size:22px;font-weight:700;color:#E8E8E8;margin-bottom:6px;">Review Your Code</div><div style="font-size:14px;color:#9BA3AF;margin-bottom:22px;">Paste a GitHub URL or upload a file</div>', unsafe_allow_html=True)
    _, col, _ = st.columns([0.5,3,0.5])
    with col:
        t1,t2 = st.tabs(["🔗  GitHub URL","📂  Upload File"])
        github_url=""; uploaded_file=None
        with t1:
            st.markdown('<div style="height:10px;"></div>',unsafe_allow_html=True)
            github_url = st.text_input("url","",placeholder="https://github.com/username/repo",label_visibility="collapsed")
        with t2:
            st.markdown('<div style="height:10px;"></div>',unsafe_allow_html=True)
            uploaded_file = st.file_uploader("file",type=["py","js","java","cpp","ts","go"],label_visibility="collapsed")
        st.markdown('<div style="height:8px;"></div>',unsafe_allow_html=True)
        run_clicked = st.button("🔍  Run Review")

    pp = st.empty()
    if run_clicked:
        if not github_url and not uploaded_file:
            st.error("Please provide a GitHub URL or upload a file."); return
        with pp: render_progress(0,"Fetching code...")
        file_list=[]; source_type=""; source_id=""
        if github_url:
            source_type="github_url"; source_id=github_url.strip()
            try: file_list=fetch_github_repo(source_id)
            except (ValueError,RuntimeError) as e:
                st.error(f"Could not fetch repo: {e}"); pp.empty(); return
        elif uploaded_file:
            source_type="file_upload"; source_id=uploaded_file.name
            file_list=fetch_uploaded_file(uploaded_file.name,uploaded_file.read())
        if not file_list:
            st.error("No supported code files found. (.py .js .java .cpp .ts .go, under 500 lines)"); pp.empty(); return
        try:
            report = run_pipeline(source_type,source_id,file_list,pp)
        except Exception as e:
            st.error(f"Review pipeline failed: {e}"); pp.empty(); return
        user = get_current_user()
        if user: save_review_to_history(user["email"],report)
        pp.empty(); render_report(report)


# ── Main ──────────────────────────────────────────────────────────────────
def main():
    inject_styles()
    init_session_state()

    if not is_logged_in():
        render_auth_page()
        return

    render_navbar()

    if "page" not in st.session_state:
        st.session_state.page = "dashboard"

    page = st.session_state.page

    if page == "view_report":
        report = st.session_state.get("active_report")
        if report:
            if st.button("← Back to Dashboard"):
                st.session_state.page = "dashboard"; st.rerun()
            render_report(report)
    elif page == "settings":
        render_settings()
    elif page == "review":
        render_review_page()
    else:
        render_dashboard()


if __name__ == "__main__":
    main()
