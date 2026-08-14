"""Sample test cases for the Smart Attendance backend.

Run with:  python test_cases.py

These tests exercise the database + reporting layers directly (no Flask
server needed) and print PASS/FAIL for each case. They create a temporary
test database so your real data is never touched.
"""
import os
import sys
import tempfile

import db
import reports

# Point the DB at a temp file so we never touch real data.
_TMP = tempfile.mkdtemp()
db.DB_PATH = os.path.join(_TMP, "test_attendance.db")
db.init_db()


def run(name, fn):
    try:
        fn()
        print(f"PASS  {name}")
    except Exception as e:
        print(f"FAIL  {name}: {e}")
        sys.exit_code = 1


def test_register_student():
    sid = db.add_student("Alice", "101", "10", "A", None, None)
    s = db.get_student(sid)
    assert s["name"] == "Alice" and s["roll_number"] == "101"
    assert s["class"] == "10" and s["section"] == "A"


def test_duplicate_roll_rejected():
    db.add_student("Bob", "102", "10", "A", None, None)
    try:
        db.add_student("Bob2", "102", "10", "A", None, None)
        raise AssertionError("duplicate roll should have failed")
    except Exception:
        pass  # expected


def test_mark_and_read_attendance():
    sid = db.add_student("Carol", "103", "10", "A", None, None)
    db.mark_attendance(sid, "2026-01-01", "09:00:00", "10", "A", "Math", "present", "manual", "admin")
    rows = db.get_attendance_for_class_section_date("10", "A", "2026-01-01")
    assert len(rows) == 1 and rows[0]["status"] == "present"


def test_invalid_status_rejected():
    sid = db.add_student("Dave", "104", "10", "A", None, None)
    try:
        db.mark_attendance(sid, "2026-01-02", "09:00:00", "10", "A", "Math", "late", "manual", "admin")
        raise AssertionError("invalid status should have failed")
    except Exception:
        pass


def test_daily_summary():
    sid = db.add_student("Eve", "105", "9", "B", None, None)
    db.mark_attendance(sid, "2026-01-03", "09:00:00", "9", "B", None, "present", "manual", "admin")
    df = reports.daily_summary("9", "B", "2026-01-03")
    assert not df.empty
    row = df.iloc[0]
    assert row["present"] == 1 and row["pct"] == 100.0


def test_school_wide_percentage():
    s1 = db.add_student("F1", "201", "8", "A", None, None)
    s2 = db.add_student("F2", "202", "8", "A", None, None)
    db.mark_attendance(s1, "2026-01-04", "09:00:00", "8", "A", None, "present", "manual", "admin")
    db.mark_attendance(s2, "2026-01-04", "09:00:00", "8", "A", None, "absent", "manual", "admin")
    pct, counts = db.get_school_wide_percentage("2026-01-04")
    assert pct == 50.0, f"expected 50 got {pct}"
    assert counts.get("present") == 1 and counts.get("absent") == 1


def test_student_history_percentage():
    sid = db.add_student("G", "301", "7", "A", None, None)
    for i in range(4):
        db.mark_attendance(sid, f"2026-01-{i+10:02d}", "09:00:00", "7", "A", None, "present", "manual", "admin")
    db.mark_attendance(sid, "2026-01-14", "09:00:00", "7", "A", None, "absent", "manual", "admin")
    df, pct = reports.student_history(sid)
    assert len(df) == 5
    assert pct == 80.0, f"expected 80 got {pct}"


def test_leave_flow():
    sid = db.add_student("H", "401", "6", "C", None, None)
    db.create_leave_request(sid, "2026-02-01", "2026-02-03", "fever")
    leaves = db.list_leave_requests("pending")
    assert len(leaves) == 1
    db.update_leave_status(leaves[0]["id"], "approved")
    approved = db.list_leave_requests("approved")
    assert len(approved) == 1


def test_user_auth():
    import auth
    h = auth.hash_password("secret")
    assert auth.verify_password(h, "secret")
    assert not auth.verify_password(h, "wrong")


def test_csv_export():
    sid = db.add_student("I", "501", "5", "A", None, None)
    db.mark_attendance(sid, "2026-01-05", "09:00:00", "5", "A", None, "present", "manual", "admin")
    df = reports.daily_summary("5", "A", "2026-01-05")
    path = reports.export_csv(df, "test_export.csv")
    assert os.path.exists(path)
    with open(path) as f:
        assert "present" in f.read()


if __name__ == "__main__":
    sys.exit_code = 0
    run("Register student", test_register_student)
    run("Duplicate roll rejected", test_duplicate_roll_rejected)
    run("Mark + read attendance", test_mark_and_read_attendance)
    run("Invalid status rejected", test_invalid_status_rejected)
    run("Daily summary", test_daily_summary)
    run("School-wide percentage", test_school_wide_percentage)
    run("Student history %", test_student_history_percentage)
    run("Leave flow", test_leave_flow)
    run("Password hashing", test_user_auth)
    run("CSV export", test_csv_export)
    print("\nDone.")
    sys.exit(sys.exit_code)
