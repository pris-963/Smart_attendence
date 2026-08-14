"""Smart Attendance — Flask web application.

Local-first: SQLite database, on-disk photos, no cloud calls.
Run with:  python app.py   then open http://127.0.0.1:5000
"""
import io
import os
import secrets
import shutil
from datetime import datetime, date

from flask import (
    Flask, render_template, request, redirect, url_for, session, flash,
    send_file, jsonify,
)

import auth
import db
import face_utils
import reports

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
UPLOAD_DIR = os.path.join(BASE_DIR, "static", "uploads")
FACE_DIR = os.path.join(BASE_DIR, "static", "face_data")
BACKUP_DIR = os.path.join(BASE_DIR, "backups")
os.makedirs(UPLOAD_DIR, exist_ok=True)
os.makedirs(FACE_DIR, exist_ok=True)
os.makedirs(BACKUP_DIR, exist_ok=True)


def web_rel_path(abs_path):
    """Convert an absolute filesystem path to a forward-slash path relative to BASE_DIR."""
    if not abs_path:
        return None
    rel = os.path.relpath(abs_path, BASE_DIR)
    return rel.replace(os.sep, "/")

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", secrets.token_hex(32))
app.config["MAX_CONTENT_LENGTH"] = 16 * 1024 * 1024

db.init_db()


def seed_admin_if_empty():
    """Create a default admin account on first run so you can log in."""
    if not db.list_users():
        db.create_user("admin", auth.hash_password("admin123"), "admin", "Administrator")


seed_admin_if_empty()


# ---------------- Auth routes ----------------
@app.route("/")
def index():
    if "user_id" in session:
        return redirect(url_for("dashboard"))
    return redirect(url_for("login"))


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")
        user = db.get_user(username)
        if user and auth.verify_password(user["password_hash"], password):
            session["user_id"] = user["id"]
            session["role"] = user["role"]
            session["name"] = user["name"]
            session["username"] = user["username"]
            flash(f"Welcome, {user['name']}!", "success")
            return redirect(url_for("dashboard"))
        flash("Invalid username or password.", "error")
    return render_template("login.html")


@app.route("/logout")
def logout():
    session.clear()
    flash("Signed out.", "info")
    return redirect(url_for("login"))


@app.route("/dashboard")
@auth.login_required
def dashboard():
    role = session.get("role")
    pct, counts = reports.school_wide_percentage()
    trend = reports.school_trend_chart()
    today = date.today().isoformat()
    summary = reports.daily_summary(date=today)
    return render_template(
        "dashboard.html", role=role, name=session.get("name"),
        pct=round(pct, 2), counts=counts, summary=summary.to_dict("records"),
        trend=trend, today=today,
    )


# ---------------- User management (admin) ----------------
@app.route("/users")
@auth.role_required("admin")
def users():
    users_list = db.list_users()
    return render_template("users.html", users=users_list)


@app.route("/users/add", methods=["POST"])
@auth.role_required("admin")
def add_user():
    username = request.form.get("username", "").strip()
    password = request.form.get("password", "")
    role = request.form.get("role", "teacher")
    name = request.form.get("name", "").strip()
    class_ = request.form.get("class") or None
    section = request.form.get("section") or None
    if not username or not password or not name:
        flash("Username, password and name are required.", "error")
        return redirect(url_for("users"))
    if db.get_user(username):
        flash("Username already exists.", "error")
        return redirect(url_for("users"))
    db.create_user(username, auth.hash_password(password), role, name, class_, section)
    flash("User created.", "success")
    return redirect(url_for("users"))


@app.route("/users/delete/<int:user_id>", methods=["POST"])
@auth.role_required("admin")
def remove_user(user_id):
    db.delete_user(user_id)
    flash("User deleted.", "success")
    return redirect(url_for("users"))


# ---------------- Students ----------------
@app.route("/students")
@auth.login_required
def students():
    role = session.get("role")
    class_ = request.args.get("class")
    section = request.args.get("section")
    if role == "teacher":
        class_ = session.get("class") or class_
        section = session.get("section") or section
    elif role in ("student", "parent"):
        class_ = session.get("class") or class_
        section = session.get("section") or section
    students_list = db.list_students(class_, section)
    classes = db.list_classes()
    return render_template(
        "students.html", students=students_list, classes=classes,
        sel_class=class_, sel_section=section, role=role,
    )


@app.route("/students/register", methods=["GET", "POST"])
@auth.role_required("admin", "teacher")
def register_student():
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        roll = request.form.get("roll_number", "").strip()
        class_ = request.form.get("class", "").strip()
        section = request.form.get("section", "").strip()
        if not all([name, roll, class_, section]):
            flash("All fields are required.", "error")
            return redirect(url_for("register_student"))
        photo_path = None
        encoding = None
        file = request.files.get("photo")
        if file and file.filename:
            try:
                photo_path = face_utils.capture_from_upload(file, UPLOAD_DIR)
            except Exception as e:
                flash(f"Photo error: {e}", "error")
                return redirect(url_for("register_student"))
        elif request.form.get("capture") == "webcam":
            try:
                paths = face_utils.capture_from_webcam(UPLOAD_DIR, count=1)
                photo_path = paths[0] if paths else None
            except Exception as e:
                flash(f"Webcam error: {e}", "error")
                return redirect(url_for("register_student"))
        if photo_path and face_utils.face_lib_available():
            try:
                encoding = face_utils.encode_face(photo_path)
            except face_utils.MultipleFacesError as e:
                if photo_path and os.path.exists(photo_path):
                    os.remove(photo_path)
                flash(str(e), "error")
                return redirect(url_for("register_student"))
            except Exception as e:
                flash(f"Face encoding note: {e}", "info")
        # store relative path for template use
        rel_path = web_rel_path(photo_path) if photo_path else None
        try:
            sid = db.add_student(name, roll, class_, section, rel_path, encoding)
        except Exception as e:
            # Roll number already exists for this class+section
            if photo_path and os.path.exists(photo_path):
                os.remove(photo_path)
            flash(f"Could not register: a student with roll number {roll} already exists in class {class_} section {section}.", "error")
            return redirect(url_for("register_student"))
        flash(f"Student {name} registered (ID {sid}).", "success")
        return redirect(url_for("students"))
    return render_template("register_student.html", has_webcam=face_utils.webcam_available())


@app.route("/students/delete/<int:student_id>", methods=["POST"])
@auth.role_required("admin")
def remove_student(student_id):
    student = db.get_student(student_id)
    if student and student.get("photo_path"):
        full = os.path.join(BASE_DIR, student["photo_path"])
        if os.path.exists(full):
            os.remove(full)
    db.delete_student(student_id)
    flash("Student deleted.", "success")
    return redirect(url_for("students"))


# ---------------- Attendance ----------------
@app.route("/attendance", methods=["GET", "POST"])
@auth.role_required("admin", "teacher")
def attendance():
    role = session.get("role")
    class_ = request.args.get("class") or (session.get("class") if role == "teacher" else None)
    section = request.args.get("section") or (session.get("section") if role == "teacher" else None)
    date_str = request.args.get("date") or date.today().isoformat()
    subjects = db.list_subjects(class_)
    students_list = db.list_students(class_, section)
    existing = {r["student_id"]: r for r in db.get_attendance_for_class_section_date(class_, section, date_str)} if class_ and section else {}
    return render_template(
        "attendance.html", students=students_list, subjects=subjects,
        sel_class=class_, sel_section=section, date=date_str,
        existing=existing, role=role,
    )


@app.route("/attendance/mark", methods=["POST"])
@auth.role_required("admin", "teacher")
def mark_attendance_route():
    class_ = request.form.get("class")
    section = request.form.get("section")
    date_str = request.form.get("date")
    subject = request.form.get("subject") or None
    marked_by = session.get("username")
    now = datetime.now().time().strftime("%H:%M:%S")
    for key, value in request.form.items():
        if key.startswith("status_"):
            sid = int(key.replace("status_", ""))
            if value in ("present", "absent", "leave"):
                student = db.get_student(sid)
                if student:
                    db.upsert_attendance(
                        sid, date_str, now, class_, section, subject, value, "manual", marked_by
                    )
    flash("Attendance saved.", "success")
    return redirect(f"{url_for('attendance')}?class={class_}&section={section}&date={date_str}")


@app.route("/attendance/auto", methods=["GET", "POST"])
@auth.role_required("admin", "teacher")
def auto_attendance():
    role = session.get("role")
    class_ = request.args.get("class") or (session.get("class") if role == "teacher" else None)
    section = request.args.get("section") or (session.get("section") if role == "teacher" else None)
    date_str = request.args.get("date") or date.today().isoformat()
    subjects = db.list_subjects(class_)
    matched = []
    annotated_path = None
    if request.method == "POST":
        class_ = request.form.get("class")
        section = request.form.get("section")
        date_str = request.form.get("date")
        subject = request.form.get("subject") or None
        marked_by = session.get("username")
        now = datetime.now().time().strftime("%H:%M:%S")
        students_list = db.list_students(class_, section)
        known = [
            {"id": s["id"], "encoding": s["face_encoding"], "name": s["name"]}
            for s in students_list if s["face_encoding"]
        ]
        image_path = None
        file = request.files.get("photo")
        if file and file.filename:
            try:
                image_path = face_utils.capture_from_upload(file, UPLOAD_DIR)
            except Exception as e:
                flash(f"Image error: {e}", "error")
                return redirect(f"{url_for('auto_attendance')}?class={class_}&section={section}&date={date_str}")
        elif request.form.get("capture") == "webcam":
            try:
                paths = face_utils.capture_from_webcam(UPLOAD_DIR, count=1)
                image_path = paths[0] if paths else None
            except Exception as e:
                flash(f"Webcam error: {e}", "error")
                return redirect(f"{url_for('auto_attendance')}?class={class_}&section={section}&date={date_str}")
        if image_path:
            if not known:
                flash("No registered students with face data found. Register students first.", "error")
                return redirect(f"{url_for('auto_attendance')}?class={class_}&section={section}&date={date_str}")
            try:
                matched = face_utils.recognize_faces(image_path, known)
            except Exception as e:
                flash(f"Recognition error: {e}", "error")
                return redirect(f"{url_for('auto_attendance')}?class={class_}&section={section}&date={date_str}")
            # annotate
            out_name = f"annotated_{date_str}.jpg"
            out_path = os.path.join(UPLOAD_DIR, out_name)
            try:
                face_utils.draw_boxes(image_path, matched, out_path)
                annotated_path = "static/uploads/" + out_name
            except Exception:
                annotated_path = web_rel_path(image_path)
            # mark present for matched, absent for rest
            matched_set = {m["id"] for m in matched if m.get("id") is not None}
            for s in students_list:
                status = "present" if s["id"] in matched_set else "absent"
                db.upsert_attendance(
                    s["id"], date_str, now, class_, section, subject, status, "auto", marked_by
                )
            recognized_count = len(matched_set)
            unknown_count = sum(1 for m in matched if m.get("id") is None)
            msg = f"Recognized {recognized_count} student(s)"
            if unknown_count:
                msg += f", {unknown_count} unknown face(s)"
            msg += ". Attendance marked."
            flash(msg, "success")
    students_list = db.list_students(class_, section)
    return render_template(
        "auto_attendance.html", students=students_list, subjects=subjects,
        sel_class=class_, sel_section=section, date=date_str,
        matched=matched, annotated=annotated_path, role=role,
    )


# ---------------- Reports ----------------
@app.route("/reports")
@auth.login_required
def reports_view():
    role = session.get("role")
    class_ = request.args.get("class")
    section = request.args.get("section")
    date_str = request.args.get("date") or date.today().isoformat()
    if role == "teacher":
        class_ = session.get("class") or class_
        section = session.get("section") or section
    summary = reports.daily_summary(class_, section, date_str)
    pct, counts = reports.school_wide_percentage(date_str)
    pie = None
    if class_ and section:
        pie = reports.class_attendance_pie(class_, section, date_str)
    classes = db.list_classes()
    return render_template(
        "reports.html", summary=summary.to_dict("records"),
        pct=round(pct, 2), counts=counts, pie=pie,
        classes=classes, sel_class=class_, sel_section=section, date=date_str,
        role=role,
    )


@app.route("/reports/export", methods=["POST"])
@auth.role_required("admin", "teacher")
def export_report():
    fmt = request.form.get("format", "csv")
    class_ = request.form.get("class") or None
    section = request.form.get("section") or None
    date_str = request.form.get("date") or None
    df = reports.daily_summary(class_, section, date_str)
    if df.empty:
        flash("No data to export.", "error")
        return redirect(url_for("reports_view"))
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    if fmt == "excel":
        path = reports.export_excel(df, f"report_{stamp}.xlsx")
    else:
        path = reports.export_csv(df, f"report_{stamp}.csv")
    return send_file(path, as_attachment=True, download_name=os.path.basename(path))


# ---------------- Student history ----------------
@app.route("/student/<int:student_id>")
@auth.login_required
def student_detail(student_id):
    role = session.get("role")
    student = db.get_student(student_id)
    if not student:
        flash("Student not found.", "error")
        return redirect(url_for("students"))
    # enforce scoping for teachers
    if role == "teacher":
        if session.get("class") and student["class"] != session.get("class"):
            flash("Not in your class.", "error")
            return redirect(url_for("students"))
    df, pct = reports.student_history(student_id)
    return render_template(
        "student_detail.html", student=student,
        history=df.to_dict("records"), pct=pct, role=role,
    )


@app.route("/student/<int:student_id>/export", methods=["POST"])
@auth.login_required
def export_student_history(student_id):
    df, _ = reports.student_history(student_id)
    if df.empty:
        flash("No attendance records yet.", "error")
        return redirect(url_for("student_detail", student_id=student_id))
    fmt = request.form.get("format", "csv")
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    name = db.get_student(student_id)["name"].replace(" ", "_")
    if fmt == "excel":
        path = reports.export_excel(df, f"{name}_history_{stamp}.xlsx")
    else:
        path = reports.export_csv(df, f"{name}_history_{stamp}.csv")
    return send_file(path, as_attachment=True, download_name=os.path.basename(path))


# ---------------- Leave management ----------------
@app.route("/leave")
@auth.login_required
def leave_view():
    role = session.get("role")
    status = request.args.get("status")
    leaves = db.list_leave_requests(status)
    return render_template("leave.html", leaves=leaves, role=role, sel_status=status)


@app.route("/leave/create", methods=["POST"])
@auth.role_required("admin", "teacher")
def leave_create():
    student_id = request.form.get("student_id", type=int)
    from_date = request.form.get("from_date")
    to_date = request.form.get("to_date")
    reason = request.form.get("reason", "")
    if not all([student_id, from_date, to_date]):
        flash("Student, from and to dates are required.", "error")
        return redirect(url_for("leave_view"))
    db.create_leave_request(student_id, from_date, to_date, reason)
    flash("Leave request submitted.", "success")
    return redirect(url_for("leave_view"))


@app.route("/leave/<int:leave_id>/<status>", methods=["POST"])
@auth.role_required("admin", "teacher")
def leave_update(leave_id, status):
    if status not in ("approved", "rejected"):
        flash("Invalid status.", "error")
        return redirect(url_for("leave_view"))
    db.update_leave_status(leave_id, status)
    flash(f"Leave {status}.", "success")
    return redirect(url_for("leave_view"))


# ---------------- Subjects ----------------
@app.route("/subjects", methods=["GET", "POST"])
@auth.role_required("admin", "teacher")
def subjects():
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        class_ = request.form.get("class", "").strip()
        if name and class_:
            db.add_subject(name, class_)
            flash("Subject added.", "success")
        else:
            flash("Subject name and class required.", "error")
        return redirect(url_for("subjects"))
    subs = db.list_subjects()
    return render_template("subjects.html", subjects=subs)


# ---------------- Backup / restore ----------------
@app.route("/backup", methods=["POST"])
@auth.role_required("admin")
def backup():
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    dest = os.path.join(BACKUP_DIR, f"attendance_backup_{stamp}.db")
    shutil.copy2(db.get_db_path(), dest)
    flash(f"Backup created: {os.path.basename(dest)}", "success")
    return redirect(url_for("admin_tools"))


@app.route("/restore", methods=["POST"])
@auth.role_required("admin")
def restore():
    file = request.files.get("backup_file")
    if not file or not file.filename:
        flash("Choose a backup file first.", "error")
        return redirect(url_for("admin_tools"))
    # save current as a safety copy
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    safety = os.path.join(BACKUP_DIR, f"pre_restore_{stamp}.db")
    shutil.copy2(db.get_db_path(), safety)
    dest = db.get_db_path()
    file.save(dest)
    flash("Database restored. A safety copy of the previous DB was saved.", "success")
    return redirect(url_for("admin_tools"))


@app.route("/backup/download/<filename>")
@auth.role_required("admin")
def download_backup(filename):
    path = os.path.join(BACKUP_DIR, filename)
    if not os.path.exists(path):
        flash("File not found.", "error")
        return redirect(url_for("admin_tools"))
    return send_file(path, as_attachment=True, download_name=filename)


@app.route("/admin/tools")
@auth.role_required("admin")
def admin_tools():
    backups = sorted(os.listdir(BACKUP_DIR)) if os.path.isdir(BACKUP_DIR) else []
    return render_template("admin_tools.html", backups=backups)


# ---------------- API for face availability ----------------
@app.route("/api/face_status")
def face_status():
    return jsonify({
        "face_recognition": face_utils.face_lib_available(),
        "webcam": face_utils.webcam_available(),
    })


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000, debug=True)
