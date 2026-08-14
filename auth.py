"""Authentication helpers using werkzeug password hashing.

Sessions are stored in Flask's session cookie (signed with SECRET_KEY).
Roles gate access in app.py via the login_required / role_required decorators.
"""
import functools
import hashlib
import secrets

from flask import flash, redirect, session, url_for

# werkzeug is a Flask dependency; use its strong password hashing.
try:
    from werkzeug.security import check_password_hash, generate_password_hash
except Exception:  # pragma: no cover - fallback only if werkzeug missing
    def generate_password_hash(pw):
        return "pbkdf2$" + hashlib.sha256(pw.encode()).hexdigest()

    def check_password_hash(h, pw):
        return h == "pbkdf2$" + hashlib.sha256(pw.encode()).hexdigest()


def hash_password(pw):
    return generate_password_hash(pw)


def verify_password(hashed, pw):
    return check_password_hash(hashed, pw)


def login_required(view):
    @functools.wraps(view)
    def wrapped(*args, **kwargs):
        if "user_id" not in session:
            flash("Please sign in first.", "error")
            return redirect(url_for("login"))
        return view(*args, **kwargs)

    return wrapped


def role_required(*roles):
    def deco(view):
        @functools.wraps(view)
        def wrapped(*args, **kwargs):
            if "user_id" not in session:
                flash("Please sign in first.", "error")
                return redirect(url_for("login"))
            if session.get("role") not in roles:
                flash("You do not have access to that page.", "error")
                return redirect(url_for("dashboard"))
            return view(*args, **kwargs)

        return wrapped

    return deco
