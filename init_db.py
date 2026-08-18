"""One-time database initialisation – creates tables and the first admin user."""

import sys
import os

# Ensure project root is on sys.path
sys.path.insert(0, os.path.dirname(__file__))

import config
import db
from werkzeug.security import generate_password_hash


def main():
    print("⏳ Connecting to PostgreSQL…")
    try:
        # Force pool creation
        db.get_pool()
        print("✅ Connected!")
    except Exception as e:
        print(f"❌ Could not connect to PostgreSQL: {e}")
        sys.exit(1)

    print("⏳ Creating tables (if needed)…")
    db.init_schema()
    print("✅ Tables ready.")

    # Create admin user
    username = config.ADMIN_USERNAME
    email = config.ADMIN_EMAIL
    password = config.ADMIN_PASSWORD

    existing = db.execute(
        "SELECT id FROM users WHERE username = %s",
        (username,),
        fetchone=True,
    )
    if existing:
        print(f"ℹ️  Admin user '{username}' already exists – skipping.")
    else:
        pw_hash = generate_password_hash(password)
        db.execute(
            "INSERT INTO users (username, email, password_hash, is_admin) VALUES (%s, %s, %s, TRUE)",
            (username, email, pw_hash),
        )
        print(f"✅ Admin user created  →  username: {username}  |  password: {password}")
        print("⚠️  Change the admin password after first login!")

    # Insert default SMTP config row if missing
    smtp_exists = db.execute("SELECT id FROM smtp_config LIMIT 1", fetchone=True)
    if not smtp_exists:
        db.execute(
            "INSERT INTO smtp_config (server, port, use_tls, username, password, from_email) VALUES (%s,%s,%s,%s,%s,%s)",
            (config.SMTP_SERVER, config.SMTP_PORT, config.SMTP_USE_TLS,
             config.SMTP_USERNAME, config.SMTP_PASSWORD, config.SMTP_FROM),
        )
        print("✅ Default SMTP config saved to database.")

    print("\n🎉 Database initialisation complete!")


if __name__ == "__main__":
    main()
