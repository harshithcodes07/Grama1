"""Screen parts shared by all portals."""
from datetime import datetime

import streamlit as st

import db
import photos
from places import DISTRICT, DISTRICTS, TALUK

STATUS = {"Received": "📥 ಸ್ವೀಕರಿಸಲಾಗಿದೆ", "Assigned": "👷 ವಹಿಸಲಾಗಿದೆ",
          "In Progress": "🛠️ ಪ್ರಗತಿಯಲ್ಲಿದೆ", "Resolved": "✅ ಪರಿಹರಿಸಲಾಗಿದೆ"}


KIND = {"before": "ಕೆಲಸಕ್ಕೆ ಮೊದಲು", "after": "ಕೆಲಸದ ನಂತರ"}


def _due_text(c):
    """A line showing the deadline, with a warning once it has passed."""
    if not c.get("due_at"):
        return ""
    due = datetime.strptime(c["due_at"], db.DUE_FMT)
    late = c["status"] != "Resolved" and datetime.now() > due
    return f"ಗಡುವು: {due:%d-%m-%Y %H:%M}" + ("  ⚠️ ಗಡುವು ಮೀರಿದೆ" if late else "") + "\n"


def pick_panchayat(key):
    """District -> Taluk -> Gram Panchayat. Returns the panchayat id, or None."""
    district = st.selectbox("🗺️ ಜಿಲ್ಲೆ", DISTRICTS, index=DISTRICTS.index(DISTRICT), key=f"d_{key}",
                            format_func=lambda d: f"🗺️ {d}")
    if district != DISTRICT:
        st.info("ಈ ಜಿಲ್ಲೆಯ ಮಾಹಿತಿಯನ್ನು ಇನ್ನೂ ಸೇರಿಸಿಲ್ಲ. ತುಮಕೂರು ಜಿಲ್ಲೆ ಆಯ್ಕೆಮಾಡಿ.")
        return None
    st.selectbox("📍 ತಾಲ್ಲೂಕು", [TALUK], key=f"t_{key}", format_func=lambda t: f"📍 {t}")
    villages = {p["name"]: p["id"] for p in db.query("SELECT * FROM panchayats ORDER BY name")}
    return villages[st.selectbox("🏘️ ಗ್ರಾಮ ಪಂಚಾಯಿತಿ", list(villages), key=f"p_{key}",
                                  format_func=lambda v: f"🏡 {v}")]


def show_complaint(c):
    st.markdown(f"**{c['id']}** · {c['category']} · `{STATUS[c['status']]}`")
    # st.text shows typed text as plain text (no HTML or markdown)
    due = _due_text(c)
    st.text(f"{DISTRICT} ಜಿಲ್ಲೆ, {TALUK} ತಾಲ್ಲೂಕು\n"
            f"ಗ್ರಾಮ ಪಂಚಾಯಿತಿ: {c['panchayat']}, ವಾರ್ಡ್/ಪ್ರದೇಶ: {c['ward']}\n"
            f"ನಾಗರಿಕ: {c['citizen']} | ಕೆಲಸಗಾರ: {c['worker'] or 'ಇನ್ನೂ ವಹಿಸಿಲ್ಲ'}\n"
            f"{due}"
            f"{c['description']}")
    shots = db.query("SELECT kind,image,lat,lon,manual,taken_at FROM photos "
                     "WHERE complaint_id=? ORDER BY kind", (c["id"],))
    if shots:
        with st.expander("📷 ಜಿಯೋ-ಟ್ಯಾಗ್ ಫೋಟೋಗಳು"):
            for p, col in zip(shots, st.columns(len(shots))):
                with col:
                    st.image(p["image"])
                    st.caption(f"{KIND[p['kind']]}\n📍 {p['lat']:.5f}, {p['lon']:.5f}"
                               + (" (ಕೈಯಿಂದ)" if p["manual"] else ""))
                    st.markdown(f"[ನಕ್ಷೆ](https://www.google.com/maps?q={p['lat']},{p['lon']})")
    with st.expander("🕒 ಪ್ರಗತಿಯ ವಿವರ"):
        for h in db.query("SELECT * FROM history WHERE complaint_id=? ORDER BY id",
                          (c["id"],)):
            st.text(f"{h['at']}  {STATUS[h['status']]}  ({h['by_user']})  {h['note']}")


def run(action, *args):
    """Call a db action and show its error instead of crashing."""
    try:
        action(*args)
    except (ValueError, PermissionError) as e:
        st.error(str(e))
        return
    st.session_state.flash = "ಉಳಿಸಲಾಗಿದೆ."
    st.rerun()


def progress_controls(user, c):
    new = db.NEXT.get(c["status"])
    if new:
        note = st.text_input("🗒️ ಟಿಪ್ಪಣಿ", key=f"note_{c['id']}")
        if st.button(f"ಸ್ಥಿತಿ ಬದಲಿಸಿ: {STATUS[new]}", key=f"move_{c['id']}"):
            run(db.advance, user, c["id"], note)


def assign_controls(user, c):
    """Pick a worker or an officer for the complaint's panchayat and give them the work."""
    if c["status"] not in ("Received", "Assigned"):
        return
    staff = db.query("SELECT * FROM users WHERE role IN ('worker','officer') "
                     "AND (panchayat_id=? OR panchayat_id IS NULL) ORDER BY role DESC, username",
                     (c["panchayat_id"],))
    if not staff:
        st.warning("ಮೊದಲು ಈ ಪಂಚಾಯಿತಿಗೆ ಕೆಲಸಗಾರ ಅಥವಾ ಅಧಿಕಾರಿಯ ಖಾತೆ ರಚಿಸಿ.")
        return
    ids = {w["username"]: w["id"] for w in staff}
    icon = {w["username"]: "🧑‍💼" if w["role"] == "officer" else "👷" for w in staff}
    who = st.selectbox("ಕೆಲಸ ವಹಿಸಬೇಕಾದವರು", list(ids), key=f"w_{c['id']}",
                       format_func=lambda w: f"{icon[w]} {w}")
    if st.button("📌 ಕೆಲಸ ವಹಿಸಿ", key=f"assign_{c['id']}"):
        run(db.assign, user, c["id"], ids[who])


def photo_controls(user, c):
    """Worker uploads the before and after photos; each must carry a GPS location."""
    if c["status"] not in ("Assigned", "In Progress"):
        return
    have = {p["kind"] for p in db.query("SELECT kind FROM photos WHERE complaint_id=?",
                                        (c["id"],))}
    for kind, label in KIND.items():
        with st.expander(f"{'✅' if kind in have else '⬜'} 📷 {label} ಫೋಟೋ"):
            key = f"{kind}_{c['id']}"
            f = st.file_uploader("ಜಿಯೋ-ಟ್ಯಾಗ್ ಫೋಟೋ (JPG). ಕ್ಯಾಮೆರಾದಲ್ಲಿ ಲೊಕೇಶನ್ ಆನ್ ಮಾಡಿ.",
                                 type=["jpg", "jpeg"], key=f"up_{key}")
            if not f:
                continue
            try:
                jpeg, lat, lon, taken = photos.prepare(f.getvalue())
            except ValueError as e:
                st.error(str(e))
                continue
            manual = lat is None
            if manual:
                st.warning("ಈ ಫೋಟೋದಲ್ಲಿ GPS ಇಲ್ಲ. ಸ್ಥಳದ ನಿರ್ದೇಶಾಂಕ ನಮೂದಿಸಿ (Google Maps ನಿಂದ).")
                lat = st.number_input("ಅಕ್ಷಾಂಶ (Latitude)", value=0.0, format="%.6f", key=f"lat_{key}")
                lon = st.number_input("ರೇಖಾಂಶ (Longitude)", value=0.0, format="%.6f", key=f"lon_{key}")
            else:
                st.caption(f"📍 {lat:.5f}, {lon:.5f}")
            if st.button("💾 ಫೋಟೋ ಉಳಿಸಿ", key=f"save_{key}"):
                run(db.save_photo, user, c["id"], kind, jpeg, lat, lon, manual, taken)
