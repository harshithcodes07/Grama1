"""Worker portal: only the work assigned to this worker."""
import streamlit as st

import db
from common import photo_controls, progress_controls, show_complaint


def render(user):
    rows = db.complaints("c.worker_id=?", (user["id"],))
    pending, done = st.tabs(["ನನ್ನ ಕೆಲಸ", "ಪೂರ್ಣಗೊಂಡಿವೆ"])
    with pending:
        for c in [r for r in rows if r["status"] != "Resolved"]:
            with st.container(border=True):
                show_complaint(c)
                photo_controls(user, c)
                progress_controls(user, c)
    with done:
        for c in [r for r in rows if r["status"] == "Resolved"]:
            with st.container(border=True):
                show_complaint(c)
