"""Flask entry point for the local Compose stack."""

import os
from pathlib import Path

from flask import abort, redirect, render_template_string, request, send_from_directory, session, url_for

from backend.member_session import ROLE_LABELS, csrf_token, logged_in, require_csrf
from backend.membership import create_app
from database.accounts import acknowledge_welcome, create_user, find_account, save_access
from database.database import get_db, transaction

FRONTEND = Path(__file__).resolve().parents[2] / "frontend"
LOGIN_TEMPLATE = Path(__file__).with_name("login.html")


def create_dev_app():
    app = create_app({
        "DATABASE": None,
        "POSTGRES_DSN": os.environ["INTERSOPHIA_DEV_POSTGRES_DSN"],
        "PUBLIC_ORIGIN": os.environ["INTERSOPHIA_DEV_ORIGIN"],
        "GOOGLE_CLIENT_ID": None,
        "GOOGLE_CLIENT_SECRET": None,
        "ANNOTATION_GITHUB_APP_ID": None,
        "ANNOTATION_GITHUB_INSTALLATION_ID": None,
        "ANNOTATION_GITHUB_KEY_FILE": None,
        "SESSION_COOKIE_NAME": "intersophia_local",
        "SESSION_COOKIE_SECURE": False,
        "TRUSTED_HOSTS": ["localhost", "127.0.0.1"],
    })

    @app.get("/")
    def home():
        return send_from_directory(FRONTEND, "index.html")

    @app.get("/o-nas/")
    def about():
        return send_from_directory(FRONTEND / "o-nas", "index.html")

    @app.get("/assets/<path:name>")
    def assets(name):
        return send_from_directory(FRONTEND / "assets", name)

    def local_login():
        if logged_in():
            return redirect(url_for("panel.index"))
        return render_template_string(
            LOGIN_TEMPLATE.read_text(encoding="utf-8"), csrf=csrf_token(), roles=ROLE_LABELS,
        )

    app.view_functions["accounts.login"] = local_login

    @app.post("/__dev__/login")
    def select_role():
        require_csrf()
        role = request.form.get("role")
        if role not in ROLE_LABELS:
            abort(400)
        user = find_account(get_db(), "google_sub", f"compose-{role}")
        if user is None or user["revoked_at"] is not None:
            abort(403)
        session.clear()
        session["user_id"] = user["id"]
        session.permanent = True
        return redirect(url_for("panel.index"), code=303)

    @app.cli.command("seed-dev")
    def seed_dev():
        connection = get_db()
        with transaction(connection, write=True):
            for role, label in ROLE_LABELS.items():
                subject = f"compose-{role}"
                if find_account(connection, "google_sub", subject):
                    continue
                user_id = create_user(connection, subject, f"{role}@example.test", f"{label} (test)")
                save_access(connection, user_id, role, None)
                acknowledge_welcome(connection, user_id)

    return app
