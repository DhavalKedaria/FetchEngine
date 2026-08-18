"""Send email notifications via SMTP (loaded from DB smtp_config table with .env fallback)."""

from __future__ import annotations

import smtplib
import ssl
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText

import config
import db


def _load_smtp() -> dict:
    """Return SMTP settings – DB row takes precedence, else .env defaults."""
    try:
        row = db.execute("SELECT * FROM smtp_config LIMIT 1", fetchone=True)
        if row:
            return {
                "server": row["server"],
                "port": row["port"],
                "use_tls": row["use_tls"],
                "username": row["username"],
                "password": row["password"],
                "from_email": row["from_email"],
            }
    except Exception:
        pass
    # fallback to .env
    return {
        "server": config.SMTP_SERVER,
        "port": config.SMTP_PORT,
        "use_tls": config.SMTP_USE_TLS,
        "username": config.SMTP_USERNAME,
        "password": config.SMTP_PASSWORD,
        "from_email": config.SMTP_FROM,
    }


def send_admin_notification(username: str, email: str) -> bool:
    """Notify the admin that someone requested a new account.  Returns True on success."""
    smtp = _load_smtp()
    if not smtp["server"] or not smtp["username"]:
        print("[email] SMTP not configured – skipping notification email.")
        return False

    try:
        msg = MIMEMultipart("alternative")
        msg["Subject"] = f"🔐 New Account Request – {username}"
        msg["From"] = smtp["from_email"] or smtp["username"]
        msg["To"] = config.ADMIN_EMAIL

        html = f"""
        <div style="font-family:Inter,system-ui,sans-serif;max-width:480px;margin:40px auto;background:#fff;border-radius:12px;padding:32px;box-shadow:0 4px 24px rgba(0,0,0,.08)">
          <h2 style="margin:0 0 8px;color:#172033">New Account Request</h2>
          <p style="color:#647086;margin:0 0 24px">Someone wants access to your Media Server.</p>
          <table style="width:100%;border-collapse:collapse">
            <tr><td style="padding:8px 0;color:#647086">Username</td><td style="padding:8px 0;font-weight:600">{username}</td></tr>
            <tr><td style="padding:8px 0;color:#647086">Email</td><td style="padding:8px 0;font-weight:600">{email}</td></tr>
          </table>
          <a href="#" style="display:inline-block;margin-top:20px;padding:12px 28px;background:#2563eb;color:#fff;border-radius:8px;text-decoration:none;font-weight:600">Open Admin Panel</a>
        </div>
        """
        msg.attach(MIMEText(html, "html"))

        ctx = ssl.create_default_context()
        with smtplib.SMTP(smtp["server"], smtp["port"], timeout=15) as server:
            if smtp["use_tls"]:
                server.starttls(context=ctx)
            server.login(smtp["username"], smtp["password"])
            server.sendmail(smtp["from_email"], config.ADMIN_EMAIL, msg.as_string())

        print(f"[email] Admin notification sent for user '{username}'.")
        return True

    except Exception as exc:
        print(f"[email] Failed to send notification: {exc}")
        return False


def send_approval_notification(username: str, email: str) -> bool:
    """Notify the user that their account has been approved."""
    smtp = _load_smtp()
    if not smtp["server"] or not smtp["username"]:
        return False

    try:
        msg = MIMEMultipart("alternative")
        msg["Subject"] = "✅ Your Account Has Been Approved!"
        msg["From"] = smtp["from_email"] or smtp["username"]
        msg["To"] = email

        html = f"""
        <div style="font-family:Inter,system-ui,sans-serif;max-width:480px;margin:40px auto;background:#fff;border-radius:12px;padding:32px;box-shadow:0 4px 24px rgba(0,0,0,.08)">
          <h2 style="margin:0 0 8px;color:#172033">Welcome, {username}!</h2>
          <p style="color:#647086;margin:0 0 24px">Your account request has been <strong style="color:#0f9f7a">approved</strong>. You can now log in to the Media Server.</p>
          <a href="#" style="display:inline-block;padding:12px 28px;background:#2563eb;color:#fff;border-radius:8px;text-decoration:none;font-weight:600">Log In Now</a>
        </div>
        """
        msg.attach(MIMEText(html, "html"))

        ctx = ssl.create_default_context()
        with smtplib.SMTP(smtp["server"], smtp["port"], timeout=15) as server:
            if smtp["use_tls"]:
                server.starttls(context=ctx)
            server.login(smtp["username"], smtp["password"])
            server.sendmail(smtp["from_email"], email, msg.as_string())

        print(f"[email] Approval email sent to '{email}'.")
        return True

    except Exception as exc:
        print(f"[email] Failed to send approval email: {exc}")
        return False
