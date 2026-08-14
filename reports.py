"""Reporting and analytics: summaries, percentages, charts, and CSV/Excel export.

Uses pandas for aggregation/export and matplotlib for charts. Charts are
written as PNG files into static/charts/ so the Flask templates can render them
with a normal <img> tag.
"""
import os
from datetime import datetime

import pandas as pd

import db

CHART_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "static", "charts")
REPORT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "static", "reports")
os.makedirs(CHART_DIR, exist_ok=True)
os.makedirs(REPORT_DIR, exist_ok=True)

try:
    import matplotlib
    matplotlib.use("Agg")  # headless backend
    import matplotlib.pyplot as plt
    _HAS_MPL = True
except Exception:
    plt = None
    _HAS_MPL = False


def daily_summary(class_=None, section=None, date=None):
    rows = db.get_attendance_summary(class_, section, date)
    df = pd.DataFrame(rows)
    if df.empty:
        return pd.DataFrame(columns=["class", "section", "present", "absent", "leave", "total", "pct"])
    pivot = df.pivot_table(index=["class", "section"], columns="status", values="cnt", fill_value=0).reset_index()
    for col in ("present", "absent", "leave"):
        if col not in pivot:
            pivot[col] = 0
    pivot["total"] = pivot["present"] + pivot["absent"] + pivot["leave"]
    pivot["pct"] = (pivot["present"] / pivot["total"] * 100).round(2)
    return pivot[["class", "section", "present", "absent", "leave", "total", "pct"]]


def school_wide_percentage(date=None):
    return db.get_school_wide_percentage(date)


def student_history(student_id):
    rows = db.get_attendance_for_student(student_id)
    df = pd.DataFrame(rows)
    if df.empty:
        return df, 0.0
    total = len(df)
    present = len(df[df["status"] == "present"])
    pct = round(present / total * 100, 2) if total else 0.0
    return df[["date", "time", "subject", "status", "method"]], pct


def class_attendance_pie(class_, section, date, out_name=None):
    if not _HAS_MPL:
        return None
    rows = db.get_attendance_for_class_section_date(class_, section, date)
    if not rows:
        return None
    df = pd.DataFrame(rows)
    counts = df["status"].value_counts()
    out_name = out_name or f"pie_{class_}_{section}_{date}.png"
    out_name = out_name.replace(" ", "_").replace("/", "_")
    path = os.path.join(CHART_DIR, out_name)
    fig, ax = plt.subplots(figsize=(5, 5))
    colors = {"present": "#2ecc71", "absent": "#e74c3c", "leave": "#f39c12"}
    ax.pie(
        counts.values,
        labels=counts.index,
        autopct="%1.1f%%",
        colors=[colors.get(s, "#999") for s in counts.index],
        startangle=90,
    )
    ax.set_title(f"Attendance {class_}-{section} {date}")
    fig.tight_layout()
    fig.savefig(path)
    plt.close(fig)
    return f"static/charts/{out_name}"


def school_trend_chart(out_name="school_trend.png"):
    """Bar chart of present/absent/leave across the last 30 days."""
    if not _HAS_MPL:
        return None
    conn = db.get_conn()
    try:
        rows = conn.execute(
            "SELECT date, status, COUNT(*) as cnt FROM attendance "
            "WHERE date >= date('now','-30 days') GROUP BY date, status ORDER BY date"
        ).fetchall()
    finally:
        conn.close()
    if not rows:
        return None
    df = pd.DataFrame([dict(r) for r in rows])
    pivot = df.pivot_table(index="date", columns="status", values="cnt", fill_value=0)
    for col in ("present", "absent", "leave"):
        if col not in pivot:
            pivot[col] = 0
    path = os.path.join(CHART_DIR, out_name)
    fig, ax = plt.subplots(figsize=(9, 4))
    pivot[["present", "absent", "leave"]].plot(
        kind="bar", stacked=True, ax=ax,
        color=["#2ecc71", "#e74c3c", "#f39c12"],
    )
    ax.set_title("School-wide attendance (last 30 days)")
    ax.set_ylabel("Students")
    ax.set_xlabel("Date")
    ax.legend(loc="upper right")
    fig.tight_layout()
    fig.savefig(path)
    plt.close(fig)
    return f"static/charts/{out_name}"


def export_csv(df, filename):
    path = os.path.join(REPORT_DIR, filename)
    df.to_csv(path, index=False)
    return path


def export_excel(df, filename):
    path = os.path.join(REPORT_DIR, filename)
    try:
        df.to_excel(path, index=False, engine="openpyxl")
    except Exception:
        # openpyxl not installed -> fall back to csv with .xlsx name stripped
        path = path.replace(".xlsx", ".csv")
        df.to_csv(path, index=False)
    return path
