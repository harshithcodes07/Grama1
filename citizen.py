"""Citizen portal: report and view own complaints. No status controls."""
import streamlit as st

import db
from common import pick_panchayat, run, show_complaint

ICONS = ["💧", "🚰", "🛣️", "💡", "🗑️", "🌳", "🏗️"]


def render(user):
    report, mine = st.tabs(["📢 ದೂರು ನೀಡಿ", "📋 ನನ್ನ ದೂರುಗಳು"])
    with report:
        panchayat_id = pick_panchayat("report")
        with st.form("report", clear_on_submit=False):
            category = st.radio("⚠️ ಸಮಸ್ಯೆಯ ವಿಧ", db.CATEGORIES,
                                    format_func=lambda c: f"{ICONS[db.CATEGORIES.index(c)]} {c}")
            ward = st.text_input("📍 ವಾರ್ಡ್ / ಪ್ರದೇಶ *")
            text = st.text_area("✍️ ಸಮಸ್ಯೆಯನ್ನು ವಿವರಿಸಿ", max_chars=500)
            if st.form_submit_button("📤 ದೂರು ಸಲ್ಲಿಸಿ"):
                if panchayat_id is None:
                    st.error("ಮೊದಲು ಗ್ರಾಮ ಪಂಚಾಯಿತಿ ಆಯ್ಕೆಮಾಡಿ.")
                else:
                    run(db.add_complaint, user, panchayat_id, category, ward, text)
    with mine:
        rows = db.complaints("c.citizen_id=?", (user["id"],))
        if not rows:
            st.info("ಇನ್ನೂ ಯಾವುದೇ ದೂರುಗಳಿಲ್ಲ.")
        for c in rows:
            with st.container(border=True):
                show_complaint(c)
