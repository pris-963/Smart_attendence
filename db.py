"""SQLite database layer for the Smart Attendance app.

All schema creation and data access lives here so the rest of the app stays
thin. Uses parameterized queries throughout to avoid SQL injection.
"""
#this is a comment
import os
import sqlite3
from datetime import datetime

DB_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "attendance.db")


def get_conn():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db():
    conn = get_conn()
    cur = conn.cursor()
    cur.executescript(
        """
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT UNIQUE NOT NULL,
            password_hash TEXT NOT NULL,
            role TEXT NOT NULL CHECK (role IN ('admin','teacher','student','parent')),
            name TEXT NOT NULL,
            class TEXT,
            section TEXT,
            student_id INTEGER,
            FOREIGN KEY (student_id) REFERENCES students(id)
        );

        CREATE TABLE IF NOT EXISTS students (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            roll_number TEXT NOT NULL,
            class TEXT NOT NULL,
            section TEXT NOT NULL,
            photo_path TEXT,
            face_encoding TEXT,
            created_at TEXT NOT NULL,
            UNIQUE (class, section, roll_number)
        );

        CREATE TABLE IF NOT EXISTS subjects (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            class TEXT NOT NULL,
            UNIQUE (name, class)
        );

        CREATE TABLE IF NOT EXISTS attendance (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            student_id INTEGER NOT NULL,
            date TEXT NOT NULL,
            time TEXT NOT NULL,
            class TEXT NOT NULL,
            section TEXT NOT NULL,
            subject TEXT,
            status TEXT NOT NULL CHECK (status IN ('present','absent','leave')),
            method TEXT NOT NULL CHECK (method IN ('manual','auto')),
            marked_by TEXT,
            FOREIGN KEY (student_id) REFERENCES students(id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS leave_requests (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            student_id INTEGER NOT NULL,
            from_date TEXT NOT NULL,
            to_date TEXT NOT NULL,
            reason TEXT,
            status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending','approved','rejected')),
            created_at TEXT NOT NULL,
            FOREIGN KEY (student_id) REFERENCES students(id) ON DELETE CASCADE
        );

        CREATE INDEX IF NOT EXISTS idx_attendance_student ON attendance(student_id);
        CREATE INDEX IF NOT EXISTS idx_attendance_date ON attendance(date);
        CREATE INDEX IF NOT EXISTS idx_attendance_class ON attendance(class, section);
        """
    )
    conn.commit()
    conn.close()


# ---------- Users ----------
def create_user(username, password_hash, role, name, class_=None, section=None, student_id=None):
    conn = get_conn()
    try:
        conn.execute(
            "INSERT INTO users (username, password_hash, role, name, class, section, student_id) "
            "VALUES (?,?,?,?,?,?,?)",
            (username, password_hash, role, name, class_, section, student_id),
        )
        conn.commit()
    finally:
        conn.close()


def get_user(username):
    conn = get_conn()
    try:
        row = conn.execute("SELECT * FROM users WHERE username = ?", (username,)).fetchone()
        return dict(row) if row else None
    finally:
        conn.close()


def get_user_by_id(user_id):
    conn = get_conn()
    try:
        row = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
        return dict(row) if row else None
    finally:
        conn.close()


def list_users():
    conn = get_conn()
    try:
        return [dict(r) for r in conn.execute("SELECT * FROM users ORDER BY id").fetchall()]
    finally:
        conn.close()


def delete_user(user_id):
    conn = get_conn()
    try:
        conn.execute("DELETE FROM users WHERE id = ?", (user_id,))
        conn.commit()
    finally:
        conn.close()


# ---------- Students ----------
def add_student(name, roll_number, class_, section, photo_path, face_encoding):
    conn = get_conn()
    try:
        cur = conn.execute(
            "INSERT INTO students (name, roll_number, class, section, photo_path, face_encoding, created_at) "
            "VALUES (?,?,?,?,?,?,?)",
            (name, roll_number, class_, section, photo_path, face_encoding, datetime.now().isoformat()),
        )
        conn.commit()
        return cur.lastrowid
    finally:
        conn.close()


def list_students(class_=None, section=None):
    conn = get_conn()
    try:
        if class_ and section:
            rows = conn.execute(
                "SELECT * FROM students WHERE class=? AND section=? ORDER BY roll_number",
                (class_, section),
            ).fetchall()
        elif class_:
            rows = conn.execute(
                "SELECT * FROM students WHERE class=? ORDER BY roll_number", (class_,)
            ).fetchall()
        else:
            rows = conn.execute("SELECT * FROM students ORDER BY class, section, roll_number").fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def get_student(student_id):
    conn = get_conn()
    try:
        row = conn.execute("SELECT * FROM students WHERE id = ?", (student_id,)).fetchone()
        return dict(row) if row else None
    finally:
        conn.close()


def delete_student(student_id):
    conn = get_conn()
    try:
        conn.execute("DELETE FROM students WHERE id = ?", (student_id,))
        conn.commit()
    finally:
        conn.close()


def list_classes():
    conn = get_conn()
    try:
        rows = conn.execute("SELECT DISTINCT class, section FROM students ORDER BY class, section").fetchall()
        return [(r["class"], r["section"]) for r in rows]
    finally:
        conn.close()


# ---------- Subjects ----------
def add_subject(name, class_):
    conn = get_conn()
    try:
        conn.execute("INSERT OR IGNORE INTO subjects (name, class) VALUES (?, ?)", (name, class_))
        conn.commit()
    finally:
        conn.close()


def list_subjects(class_=None):
    conn = get_conn()
    try:
        if class_:
            rows = conn.execute("SELECT * FROM subjects WHERE class=? ORDER BY name", (class_,)).fetchall()
        else:
            rows = conn.execute("SELECT * FROM subjects ORDER BY class, name").fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


# ---------- Attendance ----------
def mark_attendance(student_id, date, time_, class_, section, subject, status, method, marked_by):
    conn = get_conn()
    try:
        conn.execute(
            "INSERT INTO attendance (student_id, date, time, class, section, subject, status, method, marked_by) "
            "VALUES (?,?,?,?,?,?,?,?,?)",
            (student_id, date, time_, class_, section, subject, status, method, marked_by),
        )
        conn.commit()
    finally:
        conn.close()


def upsert_attendance(student_id, date, time_, class_, section, subject, status, method, marked_by):
    """Replace any existing attendance row for this student/date/subject."""
    conn = get_conn()
    try:
        conn.execute(
            "DELETE FROM attendance WHERE student_id=? AND date=? AND (subject IS ? OR subject = ?)",
            (student_id, date, subject, subject),
        )
        mark_attendance(student_id, date, time_, class_, section, subject, status, method, marked_by)
        conn.commit()
    finally:
        conn.close()


def get_attendance_for_class_section_date(class_, section, date):
    conn = get_conn()
    try:
        rows = conn.execute(
            "SELECT a.*, s.name as student_name, s.roll_number "
            "FROM attendance a JOIN students s ON a.student_id = s.id "
            "WHERE a.class=? AND a.section=? AND a.date=? ORDER BY s.roll_number",
            (class_, section, date),
        ).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def get_attendance_for_student(student_id):
    conn = get_conn()
    try:
        rows = conn.execute(
            "SELECT * FROM attendance WHERE student_id=? ORDER BY date, time", (student_id,)
        ).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def get_attendance_summary(class_=None, section=None, date=None):
    """Return aggregate counts grouped by class/section (and optionally date)."""
    conn = get_conn()
    try:
        query = (
            "SELECT class, section, status, COUNT(*) as cnt FROM attendance WHERE 1=1"
        )
        params = []
        if class_:
            query += " AND class=?"
            params.append(class_)
        if section:
            query += " AND section=?"
            params.append(section)
        if date:
            query += " AND date=?"
            params.append(date)
        query += " GROUP BY class, section, status"
        rows = conn.execute(query, params).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def get_school_wide_percentage(date=None):
    conn = get_conn()
    try:
        query = "SELECT status, COUNT(*) as cnt FROM attendance WHERE 1=1"
        params = []
        if date:
            query += " AND date=?"
            params.append(date)
        query += " GROUP BY status"
        rows = conn.execute(query, params).fetchall()
        counts = {r["status"]: r["cnt"] for r in rows}
        total = sum(counts.values())
        present = counts.get("present", 0)
        return (present / total * 100) if total else 0.0, counts
    finally:
        conn.close()


# ---------- Leave ----------
def create_leave_request(student_id, from_date, to_date, reason):
    conn = get_conn()
    try:
        conn.execute(
            "INSERT INTO leave_requests (student_id, from_date, to_date, reason, status, created_at) "
            "VALUES (?,?,?,?,?,?)",
            (student_id, from_date, to_date, reason, "pending", datetime.now().isoformat()),
        )
        conn.commit()
    finally:
        conn.close()


def list_leave_requests(status=None):
    conn = get_conn()
    try:
        if status:
            rows = conn.execute(
                "SELECT lr.*, s.name as student_name, s.class, s.section "
                "FROM leave_requests lr JOIN students s ON lr.student_id = s.id "
                "WHERE lr.status=? ORDER BY lr.created_at DESC",
                (status,),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT lr.*, s.name as student_name, s.class, s.section "
                "FROM leave_requests lr JOIN students s ON lr.student_id = s.id "
                "ORDER BY lr.created_at DESC"
            ).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def update_leave_status(leave_id, status):
    conn = get_conn()
    try:
        conn.execute("UPDATE leave_requests SET status=? WHERE id=?", (status, leave_id))
        conn.commit()
    finally:
        conn.close()


# ---------- Backup helpers ----------
def get_db_path():
    return DB_PATH
