"""Database and permission rules. Every write checks who is asking."""
import hashlib
import hmac
import os
import secrets
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timedelta

from places import PANCHAYATS

DB = os.environ.get("GP_DB", "gp_portal.db")
CATEGORIES = ["ನೀರು ಪೂರೈಕೆ", "ಚರಂಡಿ ಕಟ್ಟಿಕೊಂಡಿದೆ", "ರಸ್ತೆ ಹಾನಿ", "ಬೀದಿ ದೀಪ",
              "ಕಸ ಸಂಗ್ರಹಣೆ", "ಮರ ಕಡಿಯುವುದು / ಗಿಡ ನೆಡುವುದು",
              "ಸಾರ್ವಜನಿಕ ಕಾಮಗಾರಿ (ಕಟ್ಟೆ / ಮೋರಿ)"]

# Deadline (hours) to resolve a complaint, by category.
# Water supply and drainage: 6 hours. Roads: 15 days. Everything else: 24 hours.
DEFAULT_SLA_HOURS = 24
SLA_HOURS = {CATEGORIES[0]: 6, CATEGORIES[1]: 6, CATEGORIES[2]: 15 * 24}
DUE_FMT = "%Y-%m-%d %H:%M"


def due_at(category, start):
    return (start + timedelta(hours=SLA_HOURS.get(category, DEFAULT_SLA_HOURS))).strftime(DUE_FMT)


@contextmanager
def connect():
    con = sqlite3.connect(DB, timeout=10)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys = ON")
    try:
        with con:  # commits, or rolls back on error
            yield con
    finally:
        con.close()


def query(sql, args=()):
    with connect() as con:
        return [dict(r) for r in con.execute(sql, args)]


def now():
    return datetime.now().strftime("%d-%m-%Y %H:%M")


def hash_password(password, salt=None):
    salt = salt or secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), 200_000)
    return f"{salt}${digest.hex()}"


_seeded = False


def init_db():
    global _seeded
    with connect() as con:
        con.executescript("""
        CREATE TABLE IF NOT EXISTS panchayats (
          id INTEGER PRIMARY KEY, name TEXT UNIQUE NOT NULL);
        CREATE TABLE IF NOT EXISTS users (
          id INTEGER PRIMARY KEY, username TEXT UNIQUE NOT NULL,
          password TEXT NOT NULL,
          role TEXT NOT NULL CHECK (role IN ('admin','officer','worker','citizen')),
          panchayat_id INTEGER REFERENCES panchayats(id));
        CREATE TABLE IF NOT EXISTS complaints (
          id TEXT PRIMARY KEY,
          panchayat_id INTEGER NOT NULL REFERENCES panchayats(id),
          citizen_id INTEGER NOT NULL REFERENCES users(id),
          worker_id INTEGER REFERENCES users(id),
          category TEXT, ward TEXT, description TEXT,
          status TEXT NOT NULL, created_at TEXT, due_at TEXT);
        CREATE TABLE IF NOT EXISTS history (
          id INTEGER PRIMARY KEY,
          complaint_id TEXT REFERENCES complaints(id) ON DELETE CASCADE,
          status TEXT, by_user TEXT, at TEXT, note TEXT);
        CREATE TABLE IF NOT EXISTS photos (
          id INTEGER PRIMARY KEY,
          complaint_id TEXT NOT NULL REFERENCES complaints(id) ON DELETE CASCADE,
          kind TEXT NOT NULL CHECK (kind IN ('before','after')),
          image BLOB NOT NULL, lat REAL NOT NULL, lon REAL NOT NULL,
          manual INTEGER NOT NULL DEFAULT 0, taken_at TEXT,
          uploaded_by TEXT, uploaded_at TEXT,
          UNIQUE (complaint_id, kind));
        """)
        # Upgrade a database created before deadlines existed.
        cols = {r["name"] for r in con.execute("PRAGMA table_info(complaints)")}
        if "due_at" not in cols:
            con.execute("ALTER TABLE complaints ADD COLUMN due_at TEXT")
            for r in con.execute("SELECT id, category, created_at FROM complaints").fetchall():
                try:
                    start = datetime.strptime(r["created_at"], "%d-%m-%Y %H:%M")
                except (TypeError, ValueError):
                    continue
                con.execute("UPDATE complaints SET due_at=? WHERE id=?",
                            (due_at(r["category"], start), r["id"]))
        con.executemany("INSERT OR IGNORE INTO panchayats (name) VALUES (?)",
                        [(name,) for name in PANCHAYATS])
        # The first admin comes from an environment variable, never from the code.
        password = os.environ.get("ADMIN_PASSWORD") if not _seeded else None
        if password:
            con.execute("INSERT OR IGNORE INTO users (username,password,role) "
                        "VALUES ('admin',?,'admin')", (hash_password(password),))
            con.execute("UPDATE users SET password=? WHERE username='admin' AND role='admin'",
                        (hash_password(password),))
    if not _seeded:
        seed_users()
        _seeded = True


SEED_FILE = os.environ.get("SEED_FILE", "seed_users.txt")


def seed_users():
    """Create or refresh the staff accounts from the SEED_USERS env variable and/or seed_users.txt.

    One account per line (or separated by ';' in the env variable):
        username,password,role[,panchayat]
    role is officer or worker. panchayat is optional: leave it out (or put *) and the person
    can work in every panchayat; or give a panchayat number or its exact name.
    Runs on every start, so changing the environment and redeploying is all it takes.
    """
    text = os.environ.get("SEED_USERS", "").strip().strip("\"'").replace(";", "\n")
    if os.path.exists(SEED_FILE):
        with open(SEED_FILE, encoding="utf-8") as f:
            text += "\n" + f.read()
    with connect() as con:
        for line in text.splitlines():
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            parts = [p.strip().strip("\"'") for p in line.split(",", 3)]
            if len(parts) >= 3:
                parts[2] = parts[2].lower()
            if len(parts) < 3 or parts[2] not in ("officer", "worker") or len(parts[1]) < 8:
                print(f"seed_users: skipped a bad line: {parts[0]}")
                continue
            username, password, role = parts[0].lower(), parts[1], parts[2]
            village = parts[3] if len(parts) == 4 else ""
            pid = None
            if village not in ("", "*"):
                row = con.execute("SELECT id FROM panchayats WHERE name=? OR id=?",
                                  (village, int(village) if village.isdigit() else -1)).fetchone()
                if not row:
                    print(f"seed_users: unknown panchayat for {username}")
                    continue
                pid = row["id"]
            old = con.execute("SELECT role FROM users WHERE username=?", (username,)).fetchone()
            if old and old["role"] not in ("officer", "worker"):
                print(f"seed_users: {username} is already used by another kind of account")
            elif old:
                con.execute("UPDATE users SET password=?, role=?, panchayat_id=? WHERE username=?",
                            (hash_password(password), role, pid, username))
            else:
                con.execute("INSERT INTO users (username,password,role,panchayat_id) "
                            "VALUES (?,?,?,?)", (username, hash_password(password), role, pid))
            print(f"seed_users: ready {username} ({role})")


def create_user(actor, username, password, role, panchayat_id=None):
    """Anyone may register as a citizen. Only the admin creates staff."""
    if role != "citizen" and (not actor or actor["role"] != "admin"):
        raise PermissionError("ಸಿಬ್ಬಂದಿ ಖಾತೆಯನ್ನು ನಿರ್ವಾಹಕರು ಮಾತ್ರ ರಚಿಸಬಹುದು.")
    username = username.strip().lower()
    if len(username) < 3 or len(password) < 8:
        raise ValueError("ಬಳಕೆದಾರ ಹೆಸರು ಕನಿಷ್ಠ 3 ಮತ್ತು ಗುಪ್ತಪದ ಕನಿಷ್ಠ 8 ಅಕ್ಷರ ಇರಬೇಕು.")
    try:
        with connect() as con:
            con.execute("INSERT INTO users (username,password,role,panchayat_id) "
                        "VALUES (?,?,?,?)",
                        (username, hash_password(password), role, panchayat_id))
    except sqlite3.IntegrityError:
        raise ValueError("ಈ ಬಳಕೆದಾರ ಹೆಸರು ಈಗಾಗಲೇ ಬಳಕೆಯಲ್ಲಿದೆ.")


def login(username, password, role):
    rows = query("SELECT * FROM users WHERE username=? AND role=?",
                 (username.strip().lower(), role))
    if rows:
        salt = rows[0]["password"].split("$")[0]
        if hmac.compare_digest(rows[0]["password"], hash_password(password, salt)):
            user = rows[0]
            del user["password"]
            return user
    return None


def add_panchayat(actor, name):
    if actor["role"] != "admin":
        raise PermissionError("ನಿರ್ವಾಹಕರಿಗೆ ಮಾತ್ರ.")
    if not name.strip():
        raise ValueError("ಹೆಸರನ್ನು ನಮೂದಿಸಿ.")
    with connect() as con:
        con.execute("INSERT OR IGNORE INTO panchayats (name) VALUES (?)", (name.strip(),))


def add_complaint(actor, panchayat_id, category, ward, description):
    if actor["role"] != "citizen":
        raise PermissionError("ನಾಗರಿಕರು ಮಾತ್ರ ದೂರು ನೀಡಬಹುದು.")
    if not ward.strip():
        raise ValueError("ವಾರ್ಡ್ / ಪ್ರದೇಶ ಕಡ್ಡಾಯ.")
    with connect() as con:
        while True:
            ticket = f"GP-{secrets.randbelow(900000) + 100000}"
            if not con.execute("SELECT 1 FROM complaints WHERE id=?", (ticket,)).fetchone():
                break
        created = datetime.now()
        con.execute("INSERT INTO complaints (id,panchayat_id,citizen_id,worker_id,category,"
                    "ward,description,status,created_at,due_at) "
                    "VALUES (?,?,?,NULL,?,?,?,'Received',?,?)",
                    (ticket, panchayat_id, actor["id"], category, ward.strip(),
                     description.strip(), created.strftime("%d-%m-%Y %H:%M"),
                     due_at(category, created)))
        _log(con, ticket, "Received", actor, "ದೂರು ದಾಖಲಾಗಿದೆ.")
    return ticket


def _log(con, ticket, status, actor, note):
    con.execute("INSERT INTO history (complaint_id,status,by_user,at,note) "
                "VALUES (?,?,?,?,?)", (ticket, status, actor["username"], now(), note))


def assign(actor, ticket, worker_id, note=""):
    """The admin (any panchayat) or an officer (own panchayat only) gives work to a worker
    or to an officer."""
    if actor["role"] not in ("admin", "officer"):
        raise PermissionError("ನಿರ್ವಾಹಕರು ಅಥವಾ ಅಧಿಕಾರಿ ಮಾತ್ರ ಕೆಲಸ ವಹಿಸಬಹುದು.")
    with connect() as con:
        ok = con.execute(
            "UPDATE complaints SET worker_id=?, status='Assigned' "
            "WHERE id=? AND status IN ('Received','Assigned') "
            "AND (?='admin' OR ? IS NULL OR panchayat_id=?) AND EXISTS "
            "(SELECT 1 FROM users u WHERE u.id=? AND u.role IN ('worker','officer') "
            " AND (u.panchayat_id IS NULL OR u.panchayat_id=complaints.panchayat_id))",
            (worker_id, ticket, actor["role"], actor["panchayat_id"],
             actor["panchayat_id"], worker_id)).rowcount
        if not ok:
            raise ValueError("ಈ ದೂರನ್ನು ಆ ಕೆಲಸಗಾರರಿಗೆ ವಹಿಸಲಾಗುವುದಿಲ್ಲ.")
        _log(con, ticket, "Assigned", actor, note.strip())


NEXT = {"Assigned": "In Progress", "In Progress": "Resolved"}


def advance(actor, ticket, note=""):
    """Assigned -> In Progress -> Resolved, by whoever the work is assigned to, or the admin."""
    if actor["role"] not in ("admin", "worker", "officer"):
        raise PermissionError("ನಿರ್ವಾಹಕರು ಅಥವಾ ಕೆಲಸ ವಹಿಸಿದವರು ಮಾತ್ರ ಪ್ರಗತಿ ಬದಲಿಸಬಹುದು.")
    with connect() as con:
        c = con.execute("SELECT * FROM complaints WHERE id=?", (ticket,)).fetchone()
        if not c or (actor["role"] != "admin" and c["worker_id"] != actor["id"]):
            raise PermissionError("ಈ ಕೆಲಸ ನಿಮಗೆ ವಹಿಸಿಲ್ಲ.")
        if c["status"] not in NEXT:
            raise ValueError("ಈ ದೂರನ್ನು ಮುಂದಿನ ಹಂತಕ್ಕೆ ಸರಿಸಲಾಗುವುದಿಲ್ಲ.")
        new = NEXT[c["status"]]
        if new == "Resolved":  # proof of work: both geo-tagged photos must exist
            kinds = {r["kind"] for r in con.execute(
                "SELECT kind FROM photos WHERE complaint_id=?", (ticket,))}
            if kinds != {"before", "after"}:
                raise ValueError("ಪರಿಹರಿಸುವ ಮೊದಲು, ಕೆಲಸಕ್ಕೆ ಮೊದಲು ಮತ್ತು ನಂತರದ "
                                 "ಜಿಯೋ-ಟ್ಯಾಗ್ ಫೋಟೋ ಎರಡೂ ಅಗತ್ಯ.")
        ok = con.execute("UPDATE complaints SET status=? WHERE id=? AND status=?",
                         (new, ticket, c["status"])).rowcount
        if not ok:
            raise ValueError("ಬೇರೆಯವರು ಈಗಷ್ಟೇ ಇದನ್ನು ಬದಲಿಸಿದ್ದಾರೆ. ಪುಟವನ್ನು ರಿಫ್ರೆಶ್ ಮಾಡಿ.")
        _log(con, ticket, new, actor, note.strip())


def save_photo(actor, ticket, kind, image, lat, lon, manual=False, taken_at=None):
    """Whoever the work is assigned to (worker or officer) stores a before/after photo."""
    if actor["role"] not in ("worker", "officer"):
        raise PermissionError("ಕೆಲಸ ವಹಿಸಿದವರು ಮಾತ್ರ ಫೋಟೋ ಸೇರಿಸಬಹುದು.")
    if kind not in ("before", "after") or not image or len(image) > 5_000_000:
        raise ValueError("ಫೋಟೋ ಸರಿಯಿಲ್ಲ.")
    if lat is None or lon is None or not (-90 <= lat <= 90 and -180 <= lon <= 180) \
            or (lat == 0 and lon == 0):
        raise ValueError("ಸ್ಥಳದ ಮಾಹಿತಿ (GPS) ಸರಿಯಿಲ್ಲ.")
    with connect() as con:
        c = con.execute("SELECT * FROM complaints WHERE id=? AND worker_id=?",
                        (ticket, actor["id"])).fetchone()
        if not c:
            raise PermissionError("ಈ ಕೆಲಸ ನಿಮಗೆ ವಹಿಸಿಲ್ಲ.")
        if c["status"] not in ("Assigned", "In Progress"):
            raise ValueError("ಈ ಹಂತದಲ್ಲಿ ಫೋಟೋ ಸೇರಿಸಲಾಗುವುದಿಲ್ಲ.")
        con.execute("INSERT OR REPLACE INTO photos (complaint_id,kind,image,lat,lon,manual,"
                    "taken_at,uploaded_by,uploaded_at) VALUES (?,?,?,?,?,?,?,?,?)",
                    (ticket, kind, image, lat, lon, int(manual), taken_at,
                     actor["username"], now()))
        _log(con, ticket, c["status"], actor,
             "ಕೆಲಸಕ್ಕೆ ಮೊದಲಿನ ಫೋಟೋ ಸೇರಿಸಲಾಗಿದೆ." if kind == "before"
             else "ಕೆಲಸದ ನಂತರದ ಫೋಟೋ ಸೇರಿಸಲಾಗಿದೆ.")


def add_remark(actor, ticket, note):
    """Officers can comment on their own panchayat but cannot change status."""
    if actor["role"] != "officer":
        raise PermissionError("ಅಧಿಕಾರಿಗೆ ಮಾತ್ರ.")
    if not note.strip():
        raise ValueError("ಮೊದಲು ಟಿಪ್ಪಣಿ ಬರೆಯಿರಿ.")
    with connect() as con:
        c = con.execute("SELECT * FROM complaints WHERE id=? AND (? IS NULL OR panchayat_id=?)",
                        (ticket, actor["panchayat_id"], actor["panchayat_id"])).fetchone()
        if not c:
            raise PermissionError("ಇದು ನಿಮ್ಮ ಪಂಚಾಯಿತಿಯ ದೂರು ಅಲ್ಲ.")
        _log(con, ticket, c["status"], actor, "ಅಧಿಕಾರಿಯ ಟಿಪ್ಪಣಿ: " + note.strip())


def complaints(where="1=1", args=()):
    # `where` is always a fixed string written in our code, never user input.
    return query(
        "SELECT c.*, p.name AS panchayat, u.username AS citizen, w.username AS worker "
        "FROM complaints c JOIN panchayats p ON p.id=c.panchayat_id "
        "JOIN users u ON u.id=c.citizen_id LEFT JOIN users w ON w.id=c.worker_id "
        f"WHERE {where} ORDER BY c.rowid DESC", args)
