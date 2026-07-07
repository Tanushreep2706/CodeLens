"""
auth/login_page.py

Renders the login and registration UI.
"""

import streamlit as st
from auth.auth import register_user, login_user


def render_auth_page():
    """
    Renders the full login/register page.
    Sets st.session_state.logged_in and st.session_state.user on success.
    """
    # Hero section
    st.markdown("""
    <link href="https://fonts.googleapis.com/css2?family=Space+Grotesk:wght@700;800&family=Inter:wght@400;500;600&display=swap" rel="stylesheet">
    <div style="text-align: center; padding: 36px 0 28px 0;">
        <div style="display: inline-flex; align-items: center; gap: 13px; margin-bottom: 14px;">
            <div style="width: 50px; height: 50px; border-radius: 12px;
                        background: linear-gradient(135deg, #3B82F6 0%, #6366F1 100%);
                        display: flex; align-items: center; justify-content: center;
                        font-size: 24px; box-shadow: 0 8px 22px rgba(99,102,241,0.45);">
                🔬
            </div>
            <span style="font-family: 'Space Grotesk', sans-serif; font-size: 40px; font-weight: 800;
                         color: #E8E8E8; letter-spacing: -1.5px;">
                CodeLens
            </span>
        </div>
        <p style="font-family: Inter, sans-serif; font-size: 15px; color: #9BA3AF;
                  margin: 0; font-weight: 400;">
            AI Code Review Agent · Find bugs before they ship
        </p>
    </div>
    """, unsafe_allow_html=True)

    # Auth card — centered
    _, col, _ = st.columns([1, 2, 1])

    with col:
        tab_login, tab_register = st.tabs(["Sign In", "Create Account"])

        with tab_login:
            _render_login_form()

        with tab_register:
            _render_register_form()

    # Footer
    st.markdown("""
    <div style="text-align: center; margin-top: 40px; color: #9BA3AF; font-size: 13px;">
        No credit card required · Powered by Gemini 2.5 Flash
    </div>
    """, unsafe_allow_html=True)


def _render_login_form():
    st.markdown('<div style="height: 8px;"></div>', unsafe_allow_html=True)
    
    with st.form("login_form"):
        st.markdown("""
        <p style="font-size: 14px; color: #9BA3AF; margin-bottom: 4px;">
            Welcome back. Sign in to see your review history.
        </p>
        """, unsafe_allow_html=True)
        
        email    = st.text_input("Email", placeholder="you@example.com")
        password = st.text_input("Password", type="password", placeholder="••••••••")
        
        submitted = st.form_submit_button("Sign In →", use_container_width=True)
        
        if submitted:
            success, message, user_data = login_user(email, password)
            if success:
                st.session_state.logged_in = True
                st.session_state.user      = user_data
                st.rerun()
            else:
                st.error(message)


def _render_register_form():
    st.markdown('<div style="height: 8px;"></div>', unsafe_allow_html=True)
    
    with st.form("register_form"):
        st.markdown("""
        <p style="font-size: 14px; color: #9BA3AF; margin-bottom: 4px;">
            Create a free account to track your reviews over time.
        </p>
        """, unsafe_allow_html=True)
        
        name     = st.text_input("Full Name", placeholder="Your Name")
        email    = st.text_input("Email", placeholder="you@example.com")
        password = st.text_input("Password", type="password",
                                  placeholder="Min. 6 characters")
        
        submitted = st.form_submit_button("Create Account →", use_container_width=True)
        
        if submitted:
            success, message = register_user(name, email, password)
            if success:
                # Auto-login after registration — don't make them sign in again
                from auth.auth import login_user
                _, _, user_data = login_user(email, password)
                if user_data:
                    st.session_state.logged_in = True
                    st.session_state.user      = user_data
                    st.session_state.page      = "dashboard"
                    st.rerun()
            else:
                st.error(message)
