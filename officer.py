"""Officer portal: sees the panchayat's complaints, gives work to workers, and does work
that the admin has assigned to the officer."""
import streamlit as st

import db
from common import assign_controls, photo_controls, progress_controls, run, show_complaint


def render(user):
    # An officer with no panchayat of their own covers every panchayat.
    if user["panchayat_id"] is None:
        rows = db.complaints()
    else:
        rows = db.complaints("c.panchayat_id=?", (user["panchayat_id"],))
    all_tab, mine_tab, done_tab = st.tabs(["📋 ಬಾಕಿ ದೂರುಗಳು", "🛠️ ನನಗೆ ವಹಿಸಿದ ಕೆಲಸ",
                                           "✅ ಪರಿಹರಿಸಿದವು"])
    with all_tab:
        pending = [r for r in rows if r["status"] != "Resolved"]
        if not pending:
            st.info("ಯಾವುದೇ ಬಾಕಿ ದೂರುಗಳಿಲ್ಲ.")
        for c in pending:
            with st.container(border=True):
                show_complaint(c)
                assign_controls(user, c)
                note = st.text_input("🗒️ ಅಧಿಕಾರಿಯ ಟಿಪ್ಪಣಿ", key=f"remark_{c['id']}")
                if st.button("ಟಿಪ್ಪಣಿ ಸೇರಿಸಿ", key=f"addremark_{c['id']}"):
                    run(db.add_remark, user, c["id"], note)
    with mine_tab:
        mine = [r for r in db.complaints("c.worker_id=?", (user["id"],))
                if r["status"] != "Resolved"]
        if not mine:
            st.info("ನಿಮಗೆ ಯಾವುದೇ ಕೆಲಸ ವಹಿಸಿಲ್ಲ.")
        for c in mine:
            with st.container(border=True):
                show_complaint(c)
                photo_controls(user, c)
                progress_controls(user, c)
    with done_tab:
        for c in [r for r in rows if r["status"] == "Resolved"]:
            with st.container(border=True):
                show_complaint(c)
