"""Authentication routes – login, register, logout, admin panel."""

from __future__ import annotations

from functools import wraps

from flask import (
    Blueprint, abort, flash, redirect, render_template,
    request, url_for,
)
from flask_login import (
    LoginManager, UserMixin, current_user, login_user,
    login_required, logout_user,
)
from werkzeug.security import check_password_hash, generate_password_hash

import config
import db
import email_service

auth_bp = Blueprint("auth", __name__)

# ── Flask-Login setup ─────────────────────────────────────

login_manager = LoginManager()
login_manager.login_view = "auth.login"
login_manager.login_message = "Please log in to access the Media Server."
login_manager.login_message_category = "warning"


class User(UserMixin):
    """Lightweight user object backed by the users table."""

    def __init__(self, id, username, email, is_admin, is_active):
        self.id = id
        self.username = username
        self.email = email
        self.is_admin = is_admin
        self._is_active = is_active

    @property
    def is_active(self):
        return self._is_active


@login_manager.user_loader
def _load_user(user_id: str):
    row = db.execute(
        "SELECT id, username, email, is_admin, is_active FROM users WHERE id = %s",
        (int(user_id),),
        fetchone=True,
    )
    if row:
        return User(row["id"], row["username"], row["email"], row["is_admin"], row["is_active"])
    return None


def admin_required(f):
    """Decorator that restricts a view to admin users."""
    @wraps(f)
    @login_required
    def wrapper(*args, **kwargs):
        if not current_user.is_admin:
            abort(403)
        return f(*args, **kwargs)
    return wrapper


# ── Auth routes ───────────────────────────────────────────

@auth_bp.route("/login", methods=["GET", "POST"])
def login():
    if current_user.is_authenticated:
        return redirect(url_for("home"))

    if request.method == "POST":
        username = (request.form.get("username") or "").strip()
        password = request.form.get("password") or ""

        row = db.execute(
            "SELECT id, username, email, password_hash, is_admin, is_active FROM users WHERE username = %s",
            (username,),
            fetchone=True,
        )

        if row and check_password_hash(row["password_hash"], password):
            if not row["is_active"]:
                flash("Your account has been deactivated.", "error")
                return render_template("login.html"), 403
            user = User(row["id"], row["username"], row["email"], row["is_admin"], row["is_active"])
            login_user(user)
            nxt = request.args.get("next") or url_for("home")
            return redirect(nxt)

        flash("Invalid username or password.", "error")

    return render_template("login.html")


@auth_bp.route("/register", methods=["GET", "POST"])
def register():
    if current_user.is_authenticated:
        return redirect(url_for("home"))

    if request.method == "POST":
        username = (request.form.get("username") or "").strip()
        email = (request.form.get("email") or "").strip().lower()
        password = request.form.get("password") or ""
        confirm = request.form.get("confirm_password") or ""

        errors = []
        if len(username) < 3:
            errors.append("Username must be at least 3 characters.")
        if len(username) > 150:
            errors.append("Username is too long.")
        if "@" not in email or "." not in email:
            errors.append("Please enter a valid email address.")
        if len(password) < 6:
            errors.append("Password must be at least 6 characters.")
        if password != confirm:
            errors.append("Passwords do not match.")

        if not errors:
            existing = db.execute(
                "SELECT id FROM users WHERE username = %s UNION ALL SELECT id FROM pending_registrations WHERE username = %s AND status = 'pending'",
                (username, username),
                fetchone=True,
            )
            if existing:
                errors.append("That username is already taken or pending approval.")

        if not errors:
            email_exists = db.execute(
                "SELECT id FROM users WHERE email = %s",
                (email,),
                fetchone=True,
            )
            if email_exists:
                errors.append("That email is already registered.")

        if errors:
            for e in errors:
                flash(e, "error")
            return render_template("register.html", username=username, email=email), 400

        pw_hash = generate_password_hash(password)
        db.execute(
            "INSERT INTO pending_registrations (username, email, password_hash) VALUES (%s, %s, %s)",
            (username, email, pw_hash),
        )

        try:
            email_service.send_admin_notification(username, email)
        except Exception:
            pass

        flash("Registration request submitted! You'll receive an email once an admin approves your account.", "success")
        return redirect(url_for("auth.login"))

    return render_template("register.html")


@auth_bp.route("/logout")
@login_required
def logout():
    logout_user()
    flash("You have been logged out.", "info")
    return redirect(url_for("auth.login"))


# ── Admin Panel ───────────────────────────────────────────

@auth_bp.route("/admin")
@admin_required
def admin_panel():
    pending = db.execute(
        "SELECT id, username, email, requested_at FROM pending_registrations WHERE status = 'pending' ORDER BY requested_at DESC",
        fetch=True,
    )
    users = db.execute(
        "SELECT id, username, email, is_admin, is_active, created_at FROM users ORDER BY created_at DESC",
        fetch=True,
    )
    rejected = db.execute(
        "SELECT id, username, email, requested_at, reviewed_at FROM pending_registrations WHERE status = 'rejected' ORDER BY reviewed_at DESC LIMIT 20",
        fetch=True,
    )
    smtp_row = db.execute("SELECT * FROM smtp_config LIMIT 1", fetchone=True)
    if not smtp_row:
        smtp_row = {
            "server": config.SMTP_SERVER, "port": config.SMTP_PORT,
            "use_tls": config.SMTP_USE_TLS, "username": config.SMTP_USERNAME,
            "password": config.SMTP_PASSWORD, "from_email": config.SMTP_FROM,
        }
    return render_template("admin.html", pending=pending, users=users, rejected=rejected, smtp=smtp_row)


@auth_bp.route("/admin/approve/<int:req_id>", methods=["POST"])
@admin_required
def approve_user(req_id):
    row = db.execute(
        "SELECT id, username, email, password_hash FROM pending_registrations WHERE id = %s AND status = 'pending'",
        (req_id,), fetchone=True,
    )
    if not row:
        flash("Request not found or already processed.", "error")
        return redirect(url_for("auth.admin_panel"))
    db.execute("INSERT INTO users (username, email, password_hash) VALUES (%s, %s, %s)",
        (row["username"], row["email"], row["password_hash"]))
    db.execute("UPDATE pending_registrations SET status = 'approved', reviewed_at = NOW() WHERE id = %s", (req_id,))
    flash(f"User '{row['username']}' approved!", "success")
    try:
        email_service.send_approval_notification(row["username"], row["email"])
    except Exception:
        pass
    return redirect(url_for("auth.admin_panel"))


@auth_bp.route("/admin/reject/<int:req_id>", methods=["POST"])
@admin_required
def reject_user(req_id):
    row = db.execute(
        "SELECT id, username FROM pending_registrations WHERE id = %s AND status = 'pending'",
        (req_id,), fetchone=True,
    )
    if not row:
        flash("Request not found or already processed.", "error")
        return redirect(url_for("auth.admin_panel"))
    db.execute("UPDATE pending_registrations SET status = 'rejected', reviewed_at = NOW() WHERE id = %s", (req_id,))
    flash(f"Request from '{row['username']}' rejected.", "info")
    return redirect(url_for("auth.admin_panel"))


@auth_bp.route("/admin/delete_user/<int:user_id>", methods=["POST"])
@admin_required
def delete_user(user_id):
    if user_id == current_user.id:
        flash("You cannot delete your own admin account.", "error")
        return redirect(url_for("auth.admin_panel"))
    row = db.execute("SELECT username FROM users WHERE id = %s", (user_id,), fetchone=True)
    if row:
        db.execute("DELETE FROM users WHERE id = %s", (user_id,))
        flash(f"User '{row['username']}' deleted.", "info")
    return redirect(url_for("auth.admin_panel"))


@auth_bp.route("/admin/toggle_admin/<int:user_id>", methods=["POST"])
@admin_required
def toggle_admin(user_id):
    if user_id == current_user.id:
        flash("You cannot change your own admin status.", "error")
        return redirect(url_for("auth.admin_panel"))
    row = db.execute("SELECT username, is_admin FROM users WHERE id = %s", (user_id,), fetchone=True)
    if row:
        new_val = not row["is_admin"]
        db.execute("UPDATE users SET is_admin = %s WHERE id = %s", (new_val, user_id))
        label = "admin" if new_val else "regular user"
        flash(f"'{row['username']}' is now a {label}.", "success")
    return redirect(url_for("auth.admin_panel"))


@auth_bp.route("/admin/toggle_active/<int:user_id>", methods=["POST"])
@admin_required
def toggle_active(user_id):
    if user_id == current_user.id:
        flash("You cannot deactivate your own account.", "error")
        return redirect(url_for("auth.admin_panel"))
    row = db.execute("SELECT username, is_active FROM users WHERE id = %s", (user_id,), fetchone=True)
    if row:
        new_val = not row["is_active"]
        db.execute("UPDATE users SET is_active = %s WHERE id = %s", (new_val, user_id))
        label = "active" if new_val else "deactivated"
        flash(f"'{row['username']}' is now {label}.", "success")
    return redirect(url_for("auth.admin_panel"))


@auth_bp.route("/admin/smtp", methods=["POST"])
@admin_required
def update_smtp():
    server = (request.form.get("smtp_server") or "").strip()
    port = int(request.form.get("smtp_port") or "587")
    use_tls = request.form.get("smtp_use_tls") == "on"
    username = (request.form.get("smtp_username") or "").strip()
    password = request.form.get("smtp_password") or ""
    from_email = (request.form.get("smtp_from") or "").strip()

    existing = db.execute("SELECT id FROM smtp_config LIMIT 1", fetchone=True)
    if existing:
        db.execute(
            "UPDATE smtp_config SET server=%s, port=%s, use_tls=%s, username=%s, password=%s, from_email=%s WHERE id=%s",
            (server, port, use_tls, username, password, from_email, existing["id"]),
        )
    else:
        db.execute(
            "INSERT INTO smtp_config (server, port, use_tls, username, password, from_email) VALUES (%s,%s,%s,%s,%s,%s)",
            (server, port, use_tls, username, password, from_email),
        )
    flash("SMTP settings saved.", "success")
    return redirect(url_for("auth.admin_panel"))


@auth_bp.route("/admin/test_email", methods=["POST"])
@admin_required
def test_email():
    ok = email_service.send_admin_notification("test-user", "test@example.com")
    if ok:
        flash("Test email sent! Check your inbox.", "success")
    else:
        flash("Failed to send test email. Check your SMTP settings.", "error")
    return redirect(url_for("auth.admin_panel"))
