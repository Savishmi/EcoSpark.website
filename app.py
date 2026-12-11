"""
EcoSpark Innovations - Internal Hub
Flask backend + SQLite database
Run: python app.py [--host HOST] [--port PORT]
"""
import os
import io
import csv
import sqlite3
import secrets
from datetime import datetime, timedelta
from functools import wraps

from flask import (Flask, request, jsonify, session, send_file,
                   send_from_directory, abort)
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.utils import secure_filename

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
UPLOAD_DIR = os.path.join(BASE_DIR, "uploads")
DB_PATH = os.path.join(BASE_DIR, "ecospark.db")
ALLOWED_EXT = {"txt", "pdf", "png", "jpg", "jpeg", "gif", "docx", "doc",
               "xlsx", "pptx", "md", "csv", "zip"}

os.makedirs(UPLOAD_DIR, exist_ok=True)

app = Flask(__name__, static_folder="static", static_url_path="/static")
app.secret_key = secrets.token_hex(32)
app.config["MAX_CONTENT_LENGTH"] = 32 * 1024 * 1024  # 32 MB upload cap


# ---------------------------------------------------------------- database
def get_db():
    con = sqlite3.connect(DB_PATH)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys = ON")
    return con


def init_db():
    con = get_db()
    con.executescript("""
    CREATE TABLE IF NOT EXISTS users (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        username TEXT UNIQUE NOT NULL,
        password_hash TEXT NOT NULL,
        name TEXT NOT NULL,
        role TEXT NOT NULL DEFAULT 'member',
        department TEXT DEFAULT '',
        email TEXT DEFAULT '',
        color TEXT DEFAULT '#10b981'
    );
    CREATE TABLE IF NOT EXISTS items (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT NOT NULL,
        category TEXT NOT NULL,
        description TEXT DEFAULT '',
        condition_note TEXT DEFAULT '',
        base_status TEXT NOT NULL DEFAULT 'Available',  -- Available | Under Repair
        created_by INTEGER REFERENCES users(id),
        created_at TEXT NOT NULL
    );
    CREATE TABLE IF NOT EXISTS borrowings (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        item_id INTEGER NOT NULL REFERENCES items(id),
        user_id INTEGER NOT NULL REFERENCES users(id),
        borrowed_at TEXT NOT NULL,
        due_at TEXT NOT NULL,
        returned_at TEXT
    );
    CREATE TABLE IF NOT EXISTS folders (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT NOT NULL,
        color TEXT DEFAULT '#10b981',
        created_by INTEGER REFERENCES users(id)
    );
    CREATE TABLE IF NOT EXISTS files (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT NOT NULL,
        stored_name TEXT NOT NULL,
        folder_id INTEGER REFERENCES folders(id),
        size INTEGER DEFAULT 0,
        mime TEXT DEFAULT '',
        tags TEXT DEFAULT '',
        favorite INTEGER DEFAULT 0,
        deleted INTEGER DEFAULT 0,
        share_token TEXT UNIQUE,
        uploaded_by INTEGER REFERENCES users(id),
        created_at TEXT NOT NULL
    );
    CREATE TABLE IF NOT EXISTS activity (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER REFERENCES users(id),
        action TEXT NOT NULL,
        detail TEXT DEFAULT '',
        created_at TEXT NOT NULL
    );
    CREATE TABLE IF NOT EXISTS announcements (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        title TEXT NOT NULL,
        body TEXT DEFAULT '',
        pinned INTEGER DEFAULT 0,
        created_by INTEGER REFERENCES users(id),
        created_at TEXT NOT NULL
    );
    """)
    con.commit()

    if con.execute("SELECT COUNT(*) c FROM users").fetchone()["c"] == 0:
        seed(con)
    con.close()


def log(con, user_id, action, detail=""):
    con.execute(
        "INSERT INTO activity (user_id, action, detail, created_at) VALUES (?,?,?,?)",
        (user_id, action, detail, now_str()))


def now_str():
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def seed(con):
    users = [
        ("admin", generate_password_hash("eco123"), "Admin", "admin",
         "IT", "admin@ecospark.lk", "#10b981"),
        ("kasun", generate_password_hash("kasun123"), "Kasun Perera",
         "member", "Tech Team", "kasun@ecospark.lk", "#0ea5e9"),
        ("nadeesha", generate_password_hash("nadeesha123"), "Nadeesha Silva",
         "member", "Design", "nadeesha@ecospark.lk", "#f59e0b"),
    ]
    for u in users:
        con.execute("""INSERT INTO users (username, password_hash, name, role,
                       department, email, color) VALUES (?,?,?,?,?,?,?)""", u)

    items = [
        ("Epson Projector X41", "Projector", "HD projector with HDMI + USB",
         "Good", "Available"),
        ("BenQ Projector MX528", "Projector", "Portable classroom projector",
         "Good", "Available"),
        ("Dell Latitude 5420", "Laptop", "Core i5, 16GB RAM, SSD 512GB",
         "Excellent", "Available"),
        ("HP ProBook 450", "Laptop", "Core i7, 8GB RAM", "Good", "Available"),
        ("Microscope Set M200", "Lab Tool", "Biology lab microscope x10-x40",
         "Fragile", "Available"),
        ("Arduino Starter Kit", "Lab Tool", "30 sensors + board for STEM demos",
         "Good", "Available"),
        ("Wireless Mic W1", "Audio", "2-channel wireless microphone set",
         "Good", "Available"),
        ("Bluetooth Speaker S5", "Audio", "Portable speaker for events",
         "Good", "Available"),
        ("Canon DSLR 200D", "Camera", "For event photography", "Good",
         "Available"),
        ("Document Scanner S300", "Office", "Duplex A4 scanner", "Under Repair",
         "Under Repair"),
    ]
    for it in items:
        con.execute("""INSERT INTO items (name, category, description,
                       condition_note, base_status, created_by, created_at)
                       VALUES (?,?,?,?,?,1,?)""", (*it, now_str()))

    folders = [("Project Docs", "#10b981"), ("Design Notes", "#f59e0b"),
               ("Guides & Manuals", "#0ea5e9")]
    for f in folders:
        con.execute("INSERT INTO folders (name, color, created_by) VALUES (?,?,1)", f)

    con.execute("""INSERT INTO announcements (title, body, pinned, created_by,
                   created_at) VALUES (?,?,?,1,?)""",
                ("Welcome to the EcoSpark Hub!",
                 "Gear ekata borrrow karanna, files organize karanna. "
                 "Questions: admin ta message karanna.", 1, now_str()))
    con.execute("""INSERT INTO announcements (title, body, pinned, created_by,
                   created_at) VALUES (?,?,?,1,?)""",
                ("Lab closed on Friday",
                 "Science lab maintenance nisa Friday afternoon eke close.", 0,
                 now_str()))

    # a couple of borrowings (one active, one overdue)
    t = datetime.now()
    con.execute("""INSERT INTO borrowings (item_id, user_id, borrowed_at, due_at)
                   VALUES (3, 2, ?, ?)""",
                ((t - timedelta(days=1)).strftime("%Y-%m-%d %H:%M:%S"),
                 (t + timedelta(days=2)).strftime("%Y-%m-%d %H:%M:%S")))
    con.execute("""INSERT INTO borrowings (item_id, user_id, borrowed_at, due_at)
                   VALUES (7, 3, ?, ?)""",
                ((t - timedelta(days=5)).strftime("%Y-%m-%d %H:%M:%S"),
                 (t - timedelta(days=2)).strftime("%Y-%m-%d %H:%M:%S")))
    con.commit()


# ---------------------------------------------------------------- auth
def current_user():
    if "uid" not in session:
        return None
    con = get_db()
    u = con.execute("SELECT * FROM users WHERE id=?", (session["uid"],)).fetchone()
    con.close()
    return u


def login_required(f):
    @wraps(f)
    def wrapper(*a, **kw):
        if not current_user():
            return jsonify({"error": "login required"}), 401
        return f(*a, **kw)
    return wrapper


def admin_required(f):
    @wraps(f)
    def wrapper(*a, **kw):
        u = current_user()
        if not u:
            return jsonify({"error": "login required"}), 401
        if u["role"] != "admin":
            return jsonify({"error": "admin only"}), 403
        return f(*a, **kw)
    return wrapper


# ---------------------------------------------------------------- pages
@app.route("/")
def index():
    return send_from_directory("static", "index.html")


@app.route("/share/<token>")
def share_page(token):
    """Public file-share landing page."""
    con = get_db()
    f = con.execute("SELECT * FROM files WHERE share_token=? AND deleted=0",
                    (token,)).fetchone()
    con.close()
    if not f:
        abort(404)
    return send_from_directory("static", "index.html")


# ---------------------------------------------------------------- auth api
@app.route("/api/login", methods=["POST"])
def api_login():
    data = request.get_json(force=True, silent=True) or {}
    con = get_db()
    u = con.execute("SELECT * FROM users WHERE username=?",
                    (data.get("username", "").strip(),)).fetchone()
    if not u or not check_password_hash(u["password_hash"], data.get("password", "")):
        con.close()
        return jsonify({"error": "Invalid username or password"}), 401
    session["uid"] = u["id"]
    log(con, u["id"], "login", f"{u['name']} signed in")
    con.commit()
    con.close()
    return jsonify({"ok": True, "user": public_user(u)})


@app.route("/api/logout", methods=["POST"])
def api_logout():
    session.clear()
    return jsonify({"ok": True})


def public_user(u):
    return {"id": u["id"], "name": u["name"], "username": u["username"],
            "role": u["role"], "department": u["department"],
            "email": u["email"], "color": u["color"]}


@app.route("/api/me")
def api_me():
    u = current_user()
    if not u:
        return jsonify({"user": None})
    return jsonify({"user": public_user(u)})


# ---------------------------------------------------------------- helpers
def item_status(con, item_id):
    """Effective status: In Use if an open borrowing exists."""
    b = con.execute(
        "SELECT b.*, u.name AS user_name FROM borrowings b JOIN users u "
        "ON u.id=b.user_id WHERE b.item_id=? AND b.returned_at IS NULL",
        (item_id,)).fetchone()
    item = con.execute("SELECT * FROM items WHERE id=?", (item_id,)).fetchone()
    if b:
        overdue = b["due_at"] < now_str()
        return {"status": "In Use", "borrowing": dict(b), "overdue": overdue}
    return {"status": item["base_status"], "borrowing": None,
            "overdue": False}


# ---------------------------------------------------------------- dashboard
@app.route("/api/dashboard")
@login_required
def api_dashboard():
    con = get_db()
    total = con.execute("SELECT COUNT(*) c FROM items").fetchone()["c"]
    in_use = 0
    overdue = 0
    for row in con.execute("SELECT id FROM items").fetchall():
        st = item_status(con, row["id"])
        if st["status"] == "In Use":
            in_use += 1
            if st["overdue"]:
                overdue += 1
    repair = con.execute(
        "SELECT COUNT(*) c FROM items WHERE base_status='Under Repair'"
    ).fetchone()["c"]
    files = con.execute(
        "SELECT COUNT(*) c FROM files WHERE deleted=0").fetchone()["c"]
    members = con.execute(
        "SELECT COUNT(*) c FROM users WHERE role='member'").fetchone()["c"]

    # category breakdown for chart
    cats = con.execute(
        "SELECT category, COUNT(*) c FROM items GROUP BY category").fetchall()
    # weekly borrowings for chart
    week = []
    for i in range(6, -1, -1):
        day = (datetime.now() - timedelta(days=i)).strftime("%Y-%m-%d")
        c = con.execute(
            "SELECT COUNT(*) c FROM borrowings WHERE substr(borrowed_at,1,10)=?",
            (day,)).fetchone()["c"]
        week.append({"day": day[5:], "count": c})

    acts = con.execute(
        "SELECT a.*, u.name AS user_name, u.color FROM activity a "
        "LEFT JOIN users u ON u.id=a.user_id ORDER BY a.id DESC LIMIT 12"
    ).fetchall()
    anns = con.execute(
        "SELECT an.*, u.name AS user_name FROM announcements an "
        "LEFT JOIN users u ON u.id=an.created_by "
        "ORDER BY an.pinned DESC, an.id DESC LIMIT 6").fetchall()

    due_soon = []
    rows = con.execute(
        "SELECT b.*, i.name AS item_name, u.name AS user_name FROM borrowings b "
        "JOIN items i ON i.id=b.item_id JOIN users u ON u.id=b.user_id "
        "WHERE b.returned_at IS NULL ORDER BY b.due_at").fetchall()
    now = datetime.now()
    for r in rows:
        due = datetime.strptime(r["due_at"], "%Y-%m-%d %H:%M:%S")
        if due - now < timedelta(hours=48):
            due_soon.append({"item": r["item_name"], "user": r["user_name"],
                             "due_at": r["due_at"], "overdue": due < now})

    con.close()
    return jsonify({
        "stats": {"total": total, "in_use": in_use, "available": total - in_use - repair,
                  "repair": repair, "overdue": overdue, "files": files,
                  "members": members},
        "categories": [{"name": c["category"], "count": c["c"]} for c in cats],
        "weekly": week,
        "activity": [dict(a) for a in acts],
        "announcements": [dict(a) for a in anns],
        "due_soon": due_soon,
    })


# ---------------------------------------------------------------- inventory
@app.route("/api/items")
@login_required
def api_items():
    search = request.args.get("search", "").strip()
    category = request.args.get("category", "")
    status = request.args.get("status", "")
    con = get_db()
    q = "SELECT * FROM items WHERE 1=1"
    params = []
    if search:
        q += " AND (name LIKE ? OR description LIKE ?)"
        params += [f"%{search}%", f"%{search}%"]
    if category:
        q += " AND category=?"
        params.append(category)
    rows = con.execute(q + " ORDER BY name", params).fetchall()
    out = []
    for r in rows:
        d = dict(r)
        st = item_status(con, r["id"])
        d.update(st)
        if status and d["status"] != status:
            continue
        hist = con.execute(
            "SELECT b.*, u.name AS user_name FROM borrowings b JOIN users u "
            "ON u.id=b.user_id WHERE b.item_id=? ORDER BY b.id DESC LIMIT 5",
            (r["id"],)).fetchall()
        d["history"] = [dict(h) for h in hist]
        out.append(d)
    cats = [c["category"] for c in con.execute(
        "SELECT DISTINCT category FROM items ORDER BY category").fetchall()]
    con.close()
    return jsonify({"items": out, "categories": cats})


@app.route("/api/items", methods=["POST"])
@admin_required
def api_item_create():
    d = request.get_json(force=True)
    name = (d.get("name") or "").strip()
    if not name:
        return jsonify({"error": "name required"}), 400
    con = get_db()
    cur = con.execute(
        "INSERT INTO items (name, category, description, condition_note,"
        " base_status, created_by, created_at) VALUES (?,?,?,?,?,?,?)",
        (name, d.get("category", "General"), d.get("description", ""),
         d.get("condition_note", ""), "Available", session["uid"], now_str()))
    log(con, session["uid"], "add_item", f"Added '{name}'")
    con.commit()
    new_id = cur.lastrowid
    con.close()
    return jsonify({"ok": True, "id": new_id})


@app.route("/api/items/<int:iid>", methods=["PUT"])
@admin_required
def api_item_update(iid):
    d = request.get_json(force=True)
    con = get_db()
    item = con.execute("SELECT * FROM items WHERE id=?", (iid,)).fetchone()
    if not item:
        con.close()
        return jsonify({"error": "not found"}), 404
    con.execute(
        "UPDATE items SET name=?, category=?, description=?, condition_note=?,"
        " base_status=? WHERE id=?",
        (d.get("name", item["name"]), d.get("category", item["category"]),
         d.get("description", item["description"]),
         d.get("condition_note", item["condition_note"]),
         d.get("base_status", item["base_status"]), iid))
    log(con, session["uid"], "edit_item", f"Updated '{item['name']}'")
    con.commit()
    con.close()
    return jsonify({"ok": True})


@app.route("/api/items/<int:iid>", methods=["DELETE"])
@admin_required
def api_item_delete(iid):
    con = get_db()
    item = con.execute("SELECT * FROM items WHERE id=?", (iid,)).fetchone()
    if not item:
        con.close()
        return jsonify({"error": "not found"}), 404
    if item_status(con, iid)["status"] == "In Use":
        con.close()
        return jsonify({"error": "item is currently borrowed"}), 400
    con.execute("DELETE FROM borrowings WHERE item_id=?", (iid,))
    con.execute("DELETE FROM items WHERE id=?", (iid,))
    log(con, session["uid"], "delete_item", f"Deleted '{item['name']}'")
    con.commit()
    con.close()
    return jsonify({"ok": True})


@app.route("/api/items/<int:iid>/borrow", methods=["POST"])
@login_required
def api_item_borrow(iid):
    d = request.get_json(force=True, silent=True) or {}
    days = int(d.get("days", 3))
    days = max(1, min(days, 30))
    con = get_db()
    st = item_status(con, iid)
    if st["status"] != "Available":
        con.close()
        return jsonify({"error": "item is not available"}), 400
    due = (datetime.now() + timedelta(days=days)).strftime("%Y-%m-%d %H:%M:%S")
    con.execute(
        "INSERT INTO borrowings (item_id, user_id, borrowed_at, due_at)"
        " VALUES (?,?,?,?)", (iid, session["uid"], now_str(), due))
    item = con.execute("SELECT name FROM items WHERE id=?", (iid,)).fetchone()
    log(con, session["uid"], "borrow", f"Borrowed '{item['name']}' for {days} day(s)")
    con.commit()
    con.close()
    return jsonify({"ok": True, "due_at": due})


@app.route("/api/items/<int:iid>/return", methods=["POST"])
@login_required
def api_item_return(iid):
    con = get_db()
    b = con.execute(
        "SELECT b.*, i.name AS item_name, u.name AS user_name FROM borrowings b "
        "JOIN items i ON i.id=b.item_id JOIN users u ON u.id=b.user_id "
        "WHERE b.item_id=? AND b.returned_at IS NULL", (iid,)).fetchone()
    if not b:
        con.close()
        return jsonify({"error": "no active borrowing"}), 400
    admin = current_user()["role"] == "admin"
    if not admin and b["user_id"] != session["uid"]:
        con.close()
        return jsonify({"error": "not yours to return"}), 403
    con.execute("UPDATE borrowings SET returned_at=? WHERE id=?",
                (now_str(), b["id"]))
    log(con, session["uid"], "return",
        f"Returned '{b['item_name']}' (borrowed by {b['user_name']})")
    con.commit()
    con.close()
    return jsonify({"ok": True})


@app.route("/api/items/calendar")
@login_required
def api_items_calendar():
    month = request.args.get("month", datetime.now().strftime("%Y-%m"))
    con = get_db()
    rows = con.execute(
        "SELECT b.*, i.name AS item_name, i.category, u.name AS user_name,"
        " u.color FROM borrowings b JOIN items i ON i.id=b.item_id "
        "JOIN users u ON u.id=b.user_id "
        "WHERE substr(b.borrowed_at,1,7)=? OR substr(b.due_at,1,7)=? "
        "ORDER BY b.borrowed_at", (month, month)).fetchall()
    con.close()
    return jsonify({"bookings": [dict(r) for r in rows]})


@app.route("/api/export/items.csv")
@login_required
def export_items():
    con = get_db()
    rows = con.execute("SELECT * FROM items ORDER BY category, name").fetchall()
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["ID", "Name", "Category", "Description", "Condition", "Status"])
    for r in rows:
        st = item_status(con, r["id"])["status"]
        w.writerow([r["id"], r["name"], r["category"], r["description"],
                    r["condition_note"], st])
    con.close()
    return app.response_class(
        buf.getvalue(), mimetype="text/csv",
        headers={"Content-Disposition": "attachment; filename=inventory.csv"})


# ---------------------------------------------------------------- files
@app.route("/api/folders", methods=["GET", "POST"])
@login_required
def api_folders():
    con = get_db()
    if request.method == "POST":
        d = request.get_json(force=True)
        name = (d.get("name") or "").strip()
        if not name:
            con.close()
            return jsonify({"error": "name required"}), 400
        cur = con.execute(
            "INSERT INTO folders (name, color, created_by) VALUES (?,?,?)",
            (name, d.get("color", "#10b981"), session["uid"]))
        log(con, session["uid"], "add_folder", f"Created folder '{name}'")
        con.commit()
        fid = cur.lastrowid
        con.close()
        return jsonify({"ok": True, "id": fid})
    rows = con.execute(
        "SELECT f.*, COUNT(x.id) AS file_count FROM folders f "
        "LEFT JOIN files x ON x.folder_id=f.id AND x.deleted=0 "
        "GROUP BY f.id ORDER BY f.name").fetchall()
    con.close()
    return jsonify({"folders": [dict(r) for r in rows]})


@app.route("/api/folders/<int:fid>", methods=["DELETE"])
@admin_required
def api_folder_delete(fid):
    con = get_db()
    f = con.execute("SELECT * FROM folders WHERE id=?", (fid,)).fetchone()
    if not f:
        con.close()
        return jsonify({"error": "not found"}), 404
    con.execute("UPDATE files SET folder_id=NULL WHERE folder_id=?", (fid,))
    con.execute("DELETE FROM folders WHERE id=?", (fid,))
    log(con, session["uid"], "delete_folder", f"Deleted folder '{f['name']}'")
    con.commit()
    con.close()
    return jsonify({"ok": True})


@app.route("/api/files")
@login_required
def api_files():
    folder = request.args.get("folder", "")
    search = request.args.get("search", "").strip()
    view = request.args.get("view", "all")  # all | favorites | trash
    con = get_db()
    q = "SELECT x.*, f.name AS folder_name, u.name AS uploader FROM files x " \
        "LEFT JOIN folders f ON f.id=x.folder_id " \
        "LEFT JOIN users u ON u.id=x.uploaded_by WHERE 1=1"
    params = []
    if view == "trash":
        q += " AND x.deleted=1"
    else:
        q += " AND x.deleted=0"
        if view == "favorites":
            q += " AND x.favorite=1"
    if folder:
        q += " AND x.folder_id=?"
        params.append(folder)
    if search:
        q += " AND (x.name LIKE ? OR x.tags LIKE ?)"
        params += [f"%{search}%", f"%{search}%"]
    rows = con.execute(q + " ORDER BY x.created_at DESC", params).fetchall()
    counts = {
        "all": con.execute("SELECT COUNT(*) c FROM files WHERE deleted=0").fetchone()["c"],
        "favorites": con.execute("SELECT COUNT(*) c FROM files WHERE deleted=0 AND favorite=1").fetchone()["c"],
        "trash": con.execute("SELECT COUNT(*) c FROM files WHERE deleted=1").fetchone()["c"],
    }
    con.close()
    return jsonify({"files": [dict(r) for r in rows], "counts": counts})


@app.route("/api/files/upload", methods=["POST"])
@login_required
def api_file_upload():
    if "file" not in request.files:
        return jsonify({"error": "no file"}), 400
    f = request.files["file"]
    if not f.filename:
        return jsonify({"error": "no file"}), 400
    ext = f.filename.rsplit(".", 1)[-1].lower() if "." in f.filename else ""
    if ext not in ALLOWED_EXT:
        return jsonify({"error": f"file type .{ext} not allowed"}), 400
    stored = f"{secrets.token_hex(8)}_{secure_filename(f.filename)}"
    path = os.path.join(UPLOAD_DIR, stored)
    f.save(path)
    size = os.path.getsize(path)
    folder_id = request.form.get("folder_id") or None
    tags = request.form.get("tags", "")
    con = get_db()
    cur = con.execute(
        "INSERT INTO files (name, stored_name, folder_id, size, mime, tags,"
        " uploaded_by, created_at) VALUES (?,?,?,?,?,?,?,?)",
        (f.filename, stored, folder_id, size, f.mimetype or "", tags,
         session["uid"], now_str()))
    log(con, session["uid"], "upload", f"Uploaded '{f.filename}'")
    con.commit()
    fid = cur.lastrowid
    con.close()
    return jsonify({"ok": True, "id": fid})


@app.route("/api/files/<int:fid>/download")
@login_required
def api_file_download(fid):
    con = get_db()
    f = con.execute("SELECT * FROM files WHERE id=?", (fid,)).fetchone()
    con.close()
    if not f or f["deleted"]:
        abort(404)
    return send_from_directory(UPLOAD_DIR, f["stored_name"],
                               as_attachment=True, download_name=f["name"])


@app.route("/api/files/<int:fid>/delete", methods=["POST"])
@login_required
def api_file_trash(fid):
    con = get_db()
    f = con.execute("SELECT * FROM files WHERE id=?", (fid,)).fetchone()
    if not f:
        con.close()
        return jsonify({"error": "not found"}), 404
    con.execute("UPDATE files SET deleted=1 WHERE id=?", (fid,))
    log(con, session["uid"], "trash", f"Moved '{f['name']}' to trash")
    con.commit()
    con.close()
    return jsonify({"ok": True})


@app.route("/api/files/<int:fid>/restore", methods=["POST"])
@login_required
def api_file_restore(fid):
    con = get_db()
    f = con.execute("SELECT * FROM files WHERE id=?", (fid,)).fetchone()
    if not f:
        con.close()
        return jsonify({"error": "not found"}), 404
    con.execute("UPDATE files SET deleted=0 WHERE id=?", (fid,))
    log(con, session["uid"], "restore", f"Restored '{f['name']}'")
    con.commit()
    con.close()
    return jsonify({"ok": True})


@app.route("/api/files/<int:fid>/permanent", methods=["DELETE"])
@admin_required
def api_file_purge(fid):
    con = get_db()
    f = con.execute("SELECT * FROM files WHERE id=?", (fid,)).fetchone()
    if not f:
        con.close()
        return jsonify({"error": "not found"}), 404
    try:
        os.remove(os.path.join(UPLOAD_DIR, f["stored_name"]))
    except OSError:
        pass
    con.execute("DELETE FROM files WHERE id=?", (fid,))
    log(con, session["uid"], "purge", f"Permanently deleted '{f['name']}'")
    con.commit()
    con.close()
    return jsonify({"ok": True})


@app.route("/api/files/<int:fid>/favorite", methods=["POST"])
@login_required
def api_file_favorite(fid):
    con = get_db()
    f = con.execute("SELECT * FROM files WHERE id=?", (fid,)).fetchone()
    if not f:
        con.close()
        return jsonify({"error": "not found"}), 404
    con.execute("UPDATE files SET favorite=? WHERE id=?", (1 - f["favorite"], fid))
    con.commit()
    con.close()
    return jsonify({"ok": True, "favorite": 1 - f["favorite"]})


@app.route("/api/files/<int:fid>/share", methods=["POST"])
@login_required
def api_file_share(fid):
    con = get_db()
    f = con.execute("SELECT * FROM files WHERE id=?", (fid,)).fetchone()
    if not f or f["deleted"]:
        con.close()
        return jsonify({"error": "not found"}), 404
    token = f["share_token"] or secrets.token_urlsafe(16)
    con.execute("UPDATE files SET share_token=? WHERE id=?", (token, fid))
    log(con, session["uid"], "share", f"Shared '{f['name']}'")
    con.commit()
    con.close()
    return jsonify({"ok": True, "url": f"/share/{token}", "token": token})


@app.route("/api/share/<token>")
def api_share_info(token):
    con = get_db()
    f = con.execute(
        "SELECT x.id, x.name, x.size, x.mime, x.created_at, x.share_token,"
        " u.name AS uploader, fo.name AS folder_name FROM files x "
        "LEFT JOIN users u ON u.id=x.uploaded_by "
        "LEFT JOIN folders fo ON fo.id=x.folder_id "
        "WHERE x.share_token=? AND x.deleted=0", (token,)).fetchone()
    con.close()
    if not f:
        return jsonify({"error": "not found"}), 404
    return jsonify({"file": dict(f)})


@app.route("/api/share/<token>/download")
def api_share_download(token):
    con = get_db()
    f = con.execute("SELECT * FROM files WHERE share_token=? AND deleted=0",
                    (token,)).fetchone()
    con.close()
    if not f:
        abort(404)
    return send_from_directory(UPLOAD_DIR, f["stored_name"],
                               as_attachment=True, download_name=f["name"])


# ---------------------------------------------------------------- staff & misc
@app.route("/api/users")
@login_required
def api_users():
    con = get_db()
    rows = con.execute(
        "SELECT id, username, name, role, department, email, color "
        "FROM users ORDER BY role DESC, name").fetchall()
    # items currently held per user
    held = {}
    for r in con.execute(
            "SELECT b.user_id, i.name FROM borrowings b JOIN items i "
            "ON i.id=b.item_id WHERE b.returned_at IS NULL").fetchall():
        held.setdefault(r["user_id"], []).append(r["name"])
    con.close()
    users = [dict(r) for r in rows]
    for u in users:
        u["holding"] = held.get(u["id"], [])
    return jsonify({"users": users})


@app.route("/api/activity")
@login_required
def api_activity():
    con = get_db()
    rows = con.execute(
        "SELECT a.*, u.name AS user_name, u.color FROM activity a "
        "LEFT JOIN users u ON u.id=a.user_id ORDER BY a.id DESC LIMIT 100"
    ).fetchall()
    con.close()
    return jsonify({"activity": [dict(r) for r in rows]})


@app.route("/api/announcements", methods=["POST"])
@admin_required
def api_announcement_create():
    d = request.get_json(force=True)
    title = (d.get("title") or "").strip()
    if not title:
        return jsonify({"error": "title required"}), 400
    con = get_db()
    con.execute(
        "INSERT INTO announcements (title, body, pinned, created_by,"
        " created_at) VALUES (?,?,?,?,?)",
        (title, d.get("body", ""), 1 if d.get("pinned") else 0,
         session["uid"], now_str()))
    log(con, session["uid"], "announce", f"Posted announcement '{title}'")
    con.commit()
    con.close()
    return jsonify({"ok": True})


@app.route("/api/announcements/<int:aid>", methods=["DELETE"])
@admin_required
def api_announcement_delete(aid):
    con = get_db()
    con.execute("DELETE FROM announcements WHERE id=?", (aid,))
    con.commit()
    con.close()
    return jsonify({"ok": True})


@app.route("/api/export/activity.csv")
@admin_required
def export_activity():
    con = get_db()
    rows = con.execute(
        "SELECT a.created_at, u.name, a.action, a.detail FROM activity a "
        "LEFT JOIN users u ON u.id=a.user_id ORDER BY a.id DESC").fetchall()
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["Time", "User", "Action", "Detail"])
    for r in rows:
        w.writerow([r["created_at"], r["name"], r["action"], r["detail"]])
    con.close()
    return app.response_class(
        buf.getvalue(), mimetype="text/csv",
        headers={"Content-Disposition": "attachment; filename=activity.csv"})


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=7100)
    args = parser.parse_args()
    init_db()
    app.run(host=args.host, port=args.port, debug=False)
