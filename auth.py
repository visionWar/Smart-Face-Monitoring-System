"""Sign-in for one organisation. Admins manage people; staff take attendance."""
import hmac
import re
import secrets
import threading
import time
from datetime import timedelta

from flask import abort, g, jsonify, redirect, render_template, request, session, url_for
from werkzeug.security import check_password_hash, generate_password_hash

import config
from database import Duplicate
from demo import PUBLIC_ENDPOINTS

MIN_PASSWORD = 10
ROLES = ("admin", "staff")
MAX_FAILURES = 5
LOCK_SECONDS = 300

PUBLIC = {"login", "static", "health"} | PUBLIC_ENDPOINTS
# Everything not listed here is open to any signed-in user.
ADMIN_ONLY = {
    "enrol_page", "enrol", "delete_person", "alerts_clear", "alert_delete",
    "liveness_page", "liveness_summary", "liveness_collect", "liveness_delete",
    "users_page", "user_add", "user_delete",
}
# Checked when the e-mail is unknown, so both cases take the same time.
DUMMY_HASH = generate_password_hash(secrets.token_hex())


def create_user(db, email, password, role):
    """Raises ValueError with a readable message."""
    email = str(email).strip().lower()
    if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email) or len(email) > 120:
        raise ValueError("Enter a valid e-mail address.")
    if not MIN_PASSWORD <= len(str(password)) <= 200:
        raise ValueError(f"The password needs at least {MIN_PASSWORD} characters.")
    if role not in ROLES:
        raise ValueError("Unknown role.")
    try:
        db.add_user(email, generate_password_hash(str(password)), role)
    except Duplicate:
        raise ValueError("That e-mail already has an account.")


def init_auth(app, db, secret_key, secure_cookies):
    app.config.update(
        SECRET_KEY=secret_key,
        # A name of its own: other apps on 127.0.0.1 share cookies and use "session".
        SESSION_COOKIE_NAME="face_monitor_session",
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        SESSION_COOKIE_SECURE=secure_cookies,
        PERMANENT_SESSION_LIFETIME=timedelta(hours=8),
    )
    failures = {}          # (e-mail, address) -> times of recent wrong passwords
    lock = threading.Lock()

    def csrf_token():
        if "csrf" not in session:
            session["csrf"] = secrets.token_urlsafe(32)
        return session["csrf"]

    def form_is_current():
        sent = request.form.get("csrf", "")
        return hmac.compare_digest(sent.encode(), session.get("csrf", "-").encode())

    @app.context_processor
    def user_context():
        return {"user": g.get("user"), "csrf_token": csrf_token}

    @app.before_request
    def require_sign_in():
        if request.routing_exception:      # unknown host or address: let it fail
            return None
        g.user = db.user_by_id(session["user_id"]) if "user_id" in session else None
        if request.endpoint in PUBLIC:
            return None
        api = request.path.startswith("/api/")
        if not g.user:
            if api:
                return jsonify(error="Please sign in again."), 401
            return redirect(url_for("login"))
        if request.endpoint in ADMIN_ONLY and g.user["role"] != "admin":
            if api:
                return jsonify(error="Only an admin can do that."), 403
            abort(403)
        return None

    @app.after_request
    def security_headers(response):
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "same-origin"
        if request.endpoint != "static":
            response.headers["Cache-Control"] = "no-store"
        return response

    @app.route("/login", methods=["GET", "POST"])
    def login():
        error = None
        if "expired" in request.args:
            error = "That page had expired. Please sign in again."
        elif "busy" in request.args:
            error = "The demo is busy. Please try again in a few minutes."
        if request.method == "POST":
            # Redirect to a fresh form: reloading an error would resend the old one.
            if not form_is_current():
                return redirect(url_for("login", expired=1))
            email = request.form.get("email", "").strip().lower()
            key = (email, request.remote_addr)
            now = time.monotonic()
            with lock:
                recent = [t for t in failures.get(key, []) if now - t < LOCK_SECONDS]
                failures[key] = recent
            if len(recent) >= MAX_FAILURES:
                error = "Too many wrong attempts. Wait five minutes."
            else:
                user = db.user_by_email(email)
                ok = check_password_hash(
                    user["password_hash"] if user else DUMMY_HASH,
                    request.form.get("password", ""))
                if user and ok:
                    failures.pop(key, None)
                    session.clear()
                    session.permanent = True
                    session["user_id"] = user["id"]
                    return redirect(url_for("live"))
                with lock:
                    failures[key].append(now)
                error = "Wrong e-mail or password."
        return render_template("login.html", error=error, no_users=not db.users(),
                               demo=config.DEMO_ENABLED)

    @app.post("/logout")
    def logout():
        if not form_is_current():
            return redirect(url_for("live"))
        session.clear()
        return redirect(url_for("login"))

    @app.get("/users")
    def users_page():
        return render_template("users.html", page="users", users=db.users(),
                               min_password=MIN_PASSWORD)

    @app.post("/api/users")
    def user_add():
        body = request.get_json(silent=True) if request.is_json else None
        if not isinstance(body, dict):
            return jsonify(error="Expected a JSON request."), 400
        try:
            create_user(db, body.get("email", ""), body.get("password", ""), body.get("role"))
        except ValueError as error:
            return jsonify(error=str(error)), 400
        return jsonify(ok=True)

    @app.delete("/api/users/<int:user_id>")
    def user_delete(user_id):
        if not request.is_json:
            return jsonify(error="Expected a JSON request."), 400
        # An admin cannot remove themselves, so one admin always remains.
        if user_id == g.user["id"]:
            return jsonify(error="You cannot delete your own account."), 400
        if not db.delete_user(user_id):
            return jsonify(error="Not found."), 404
        return jsonify(ok=True)

    return form_is_current
