"""
auth/dashboard.py

Personal dashboard shown after login.
Displays user stats and full review history.
"""

import streamlit as st
from auth.storage import get_user_stats, load_review_history
from auth.auth    import get_current_user


def render_dashboard():
    """Render the personal dashboard for the logged-in user."""
    user  = get_current_user()
    email = user["email"]
    name  = user["name"]
    stats = get_user_stats(email)

    # ── Greeting ──
    st.markdown(f"""
    <div style="margin-bottom: 28px;">
        <div style="font-size: 28px; font-weight: 800; color: #E8E8E8;
                    letter-spacing: -0.5px; margin-bottom: 6px;">
            Welcome back, {name.split()[0]} 👋
        </div>
        <div style="font-size: 14px; color: #9BA3AF;">
            Here's your code review history
        </div>
    </div>
    """, unsafe_allow_html=True)

    # ── Stats row ──
    c1, c2, c3, c4 = st.columns(4)

    _stat_card(c1, "Total Reviews",     str(stats["total_reviews"]),        "#818CF8", "📋")
    _stat_card(c2, "Average Score",     f"{stats['avg_score']}/10",         "#60A5FA", "⭐")
    _stat_card(c3, "Critical Issues",   str(stats["total_critical_issues"]), "#FF4757", "🚨")
    _stat_card(c4, "High Issues",       str(stats["total_high_issues"]),     "#FF6B35", "⚠️")

    st.markdown("""
    <div style="height:1px; background: linear-gradient(90deg, transparent,
                rgba(108,92,231,0.4), transparent); margin: 28px 0;"></div>
    """, unsafe_allow_html=True)

    # ── New Review button ──
    col_btn, _ = st.columns([1, 3])
    with col_btn:
        if st.button("🔍  New Review", key="dash_new_review_btn", use_container_width=True):
            st.session_state.page = "review"
            st.rerun()

    # ── Review history ──
    history = load_review_history(email)

    if not history:
        st.markdown("""
        <div style="text-align: center; padding: 60px 20px;
                    background: rgba(26,29,39,0.6); border-radius: 16px;
                    border: 1px dashed rgba(108,92,231,0.3); margin-top: 16px;">
            <div style="font-size: 40px; margin-bottom: 12px;">📭</div>
            <div style="font-size: 16px; color: #9BA3AF; font-weight: 500;">
                No reviews yet
            </div>
            <div style="font-size: 13px; color: #57606F; margin-top: 6px;">
                Run your first review to see results here
            </div>
        </div>
        """, unsafe_allow_html=True)
        return

    st.markdown("""
    <div style="font-size: 11px; color: #A29BFE; font-weight: 700;
                letter-spacing: 1.5px; text-transform: uppercase; margin: 20px 0 14px 0;">
        Review History
    </div>
    """, unsafe_allow_html=True)

    # Show newest first
    for i, entry in enumerate(reversed(history)):
        _render_history_card(entry, i)


def _stat_card(col, label: str, value: str, color: str, icon: str):
    with col:
        st.markdown(f"""
        <div style="background: linear-gradient(135deg, rgba(26,29,39,0.95),
                    rgba(20,18,35,0.95));
                    border: 1px solid rgba(255,255,255,0.07);
                    border-top: 3px solid {color};
                    border-radius: 14px; padding: 20px;
                    box-shadow: 0 4px 20px rgba(0,0,0,0.3);">
            <div style="font-size: 24px; margin-bottom: 8px;">{icon}</div>
            <div style="font-size: 28px; font-weight: 800; color: {color};
                        line-height: 1; margin-bottom: 6px;">{value}</div>
            <div style="font-size: 12px; color: #9BA3AF; font-weight: 500;
                        text-transform: uppercase; letter-spacing: 0.5px;">{label}</div>
        </div>
        """, unsafe_allow_html=True)


def _render_history_card(entry: dict, idx: int):
    """Render one review history entry."""
    from datetime import datetime

    # Parse timestamp
    try:
        dt  = datetime.fromisoformat(entry["timestamp"])
        date_str = dt.strftime("%b %d, %Y · %H:%M")
    except Exception:
        date_str = entry["timestamp"][:16]

    score   = entry["score"]
    stats   = entry["stats"]
    source  = entry["source_identifier"]
    s_type  = "📁" if entry["source_type"] == "file_upload" else "🔗"

    # Score color
    if   score >= 8: score_color = "#2ED573"
    elif score >= 6: score_color = "#FFA502"
    elif score >= 4: score_color = "#FF6B35"
    else:            score_color = "#FF4757"

    st.markdown(f"""
    <div style="background: rgba(26,29,39,0.8);
                border: 1px solid rgba(255,255,255,0.07);
                border-radius: 12px; padding: 16px 20px;
                margin-bottom: 10px; transition: all 0.2s ease;">
        <div style="display:flex; justify-content:space-between;
                    align-items:center; flex-wrap:wrap; gap:10px;">
            <div>
                <div style="display:flex; align-items:center; gap:8px; margin-bottom:6px;">
                    <span>{s_type}</span>
                    <span style="font-family: JetBrains Mono, monospace; font-size:13px;
                                 color:#A29BFE;">{source}</span>
                </div>
                <div style="font-size:12px; color:#9BA3AF;">{date_str}</div>
            </div>
            <div style="display:flex; align-items:center; gap:16px;">
                <div style="text-align:center;">
                    <div style="font-size:22px; font-weight:800;
                                color:{score_color};">{score}</div>
                    <div style="font-size:10px; color:#9BA3AF;">/10</div>
                </div>
                <div style="display:flex; gap:8px; flex-wrap:wrap;">
                    {_mini_badge(stats.get('critical_count',0), '#FF4757', 'C')}
                    {_mini_badge(stats.get('high_count',0), '#FF6B35', 'H')}
                    {_mini_badge(stats.get('medium_count',0), '#FFA502', 'M')}
                </div>
            </div>
        </div>
    </div>
    """, unsafe_allow_html=True)

    # Re-open report button
    if st.button(f"View Report", key=f"view_report_{idx}"):
        st.session_state.page          = "view_report"
        st.session_state.active_report = entry["full_report"]
        st.rerun()


def _mini_badge(count: int, color: str, label: str) -> str:
    if count == 0:
        return ""
    return (
        f'<span style="background:{color}22; color:{color}; '
        f'border:1px solid {color}44; border-radius:8px; '
        f'padding:2px 8px; font-size:11px; font-weight:700;">'
        f'{count}{label}</span>'
    )
