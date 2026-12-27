# Smart Attendance — Local-First School Attendance System

A complete Python + Flask attendance application that runs entirely on your
machine. No cloud, no external APIs — SQLite for storage, OpenCV + face
recognition for capture/identification, Pandas + Matplotlib for reporting.

## Features

1. **Student Registration**
   - Capture photo via webcam (OpenCV) or upload an image.
   - Store name, roll number, class, section in SQLite.
   - Photo saved to `static/uploads/`; path stored in DB.
   - Optional face encoding stored for automated recognition.

2. **Attendance Marking**
   - **Manual**: teacher selects Present / Absent / Leave per student.
   - **Automated**: upload or capture a class photo; recognized faces are
     marked present, the rest absent.
   - Each record stores timestamp, class, section, subject, method, marker.

3. **Reports & Analytics**
   - Daily class-wise attendance summary.
   - School-wide attendance percentage.
   - Individual student history + percentage.
   - Pie chart (per class/day) and 30-day trend bar chart (Matplotlib).
   - Export any report as CSV or Excel.

4. **Roles**
   - **Admin**: full control (users, students, backup/restore, all reports).
   - **Teacher**: scoped to their assigned class/section.
   - **Student / Parent**: read-only view of reports and student history.

5. **Local-First**
   - SQLite database (`attendance.db`).
   - Flask web dashboard at `http://127.0.0.1:5000`.
   - No cloud dependencies.

6. **Extra**
   - Leave management (submit / approve / reject).
   - Backup & restore the database locally.
   - Simple charts with Matplotlib.

## Setup

```bash
pip install -r requirements.txt
python app.py
```

Then open `http://127.0.0.1:5000` and sign in with:

- **Username**: `admin`
- **Password**: `admin123`

Create teachers/students/parents from the **Users** page.

> **Note on `face_recognition`:** this library needs `dlib`, which requires
> a C++ compiler. If installation fails, the app still runs — manual
> attendance, reports, and all other features work; only automated face
> recognition is disabled. On Ubuntu: `sudo apt install cmake build-essential`
> before `pip install face_recognition`.

## Sample Test Cases

Run the backend test suite:

```bash
python test_cases.py
```

Expected output (all PASS):

```
PASS  Register student
PASS  Duplicate roll rejected
PASS  Mark + read attendance
PASS  Invalid status rejected
PASS  Daily summary
PASS  School-wide percentage
PASS  Student history %
PASS  Leave flow
PASS  Password hashing
PASS  CSV export
```

### Manual validation walkthrough

1. Sign in as `admin` / `admin123`.
2. **Users** → add a teacher for class `10`, section `A`.
3. **Students** → Register Student → enter "Alice", roll `101`, class `10`,
   section `A`, upload a photo. Confirm the student appears in the list.
4. **Subjects** → add "Math" for class `10`.
5. **Mark Attendance** → class `10`, section `A`, today → set Alice to
   **Present** → Save. Confirm "Attendance saved."
6. **Auto Recognize** → upload a photo containing Alice → recognized count
   should be 1 and Alice marked present.
7. **Reports** → class `10`, section `A`, today → summary shows 1 present,
   100%. Export CSV → file downloads.
8. Open Alice's history → 100% attendance. Export Excel → file downloads.
9. **Leave** → submit a leave request → approve it → status shows "approved".
10. **Admin Tools** → Create Backup → a `.db` file appears in the backups list.

## Project Structure

```
app.py              Flask routes, roles, file handling
db.py               SQLite schema + data access
auth.py             Password hashing + role decorators
face_utils.py       OpenCV capture + face_recognition helpers
reports.py          Pandas summaries, charts, CSV/Excel export
test_cases.py       Backend test suite
templates/          Jinja2 HTML pages
static/             CSS, uploaded photos, charts, reports
backups/             generated DB backups
```
At present there is issue in the files
