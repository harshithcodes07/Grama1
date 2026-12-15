"""Gram Panchayat Seva: login page and portal router."""
import streamlit as st

import admin
import citizen
import db
import officer
import worker
from theme import show_header

PORTALS = {"citizen": citizen, "worker": worker, "officer": officer, "admin": admin}
LABELS = {"citizen": "ನಾಗರಿಕ", "worker": "ಕೆಲಸಗಾರ",
          "officer": "ಪಂಚಾಯಿತಿ ಅಧಿಕಾರಿ", "admin": "ನಿರ್ವಾಹಕ"}

st.set_page_config(page_title="ಗ್ರಾಮ ಪಂಚಾಯಿತಿ ಸೇವಾ", layout="centered")
db.init_db()
show_header()
if "flash" in st.session_state:
    st.success(st.session_state.pop("flash"))

user = st.session_state.get("user")

if not user:
    role = st.radio("ಯಾರಾಗಿ ಲಾಗಿನ್ ಆಗುವಿರಿ?", list(PORTALS), format_func=LABELS.get,
                    horizontal=True)
    with st.form("login"):
        name = st.text_input("ಬಳಕೆದಾರ ಹೆಸರು")
        password = st.text_input("ಗುಪ್ತಪದ", type="password")
        if st.form_submit_button("ಲಾಗಿನ್"):
            found = db.login(name, password, role)
            if found:
                st.session_state.user = found
                st.rerun()
            st.error("ಬಳಕೆದಾರ ಹೆಸರು ಅಥವಾ ಗುಪ್ತಪದ ತಪ್ಪಾಗಿದೆ.")
    if role == "citizen":
        with st.expander("ಹೊಸ ನಾಗರಿಕರೇ? ನೋಂದಾಯಿಸಿ"):
            with st.form("register"):
                name = st.text_input("ಬಳಕೆದಾರ ಹೆಸರು ಆಯ್ಕೆಮಾಡಿ")
                password = st.text_input("ಗುಪ್ತಪದ ರಚಿಸಿ (ಕನಿಷ್ಠ 8 ಅಕ್ಷರ)", type="password")
                if st.form_submit_button("ನೋಂದಾಯಿಸಿ"):
                    try:
                        db.create_user(None, name, password, "citizen")
                        st.success("ನೋಂದಣಿ ಆಯಿತು. ಈಗ ಮೇಲೆ ಲಾಗಿನ್ ಆಗಿ.")
                    except ValueError as e:
                        st.error(str(e))
else:
    st.subheader(f"{LABELS[user['role']]} ವಿಭಾಗ: {user['username']}")
    if st.button("ಲಾಗ್ ಔಟ್"):
        st.session_state.clear()
        st.rerun()
    PORTALS[user["role"]].render(user)
