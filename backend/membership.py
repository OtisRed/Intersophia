"""Invite-only member accounts for Intersophia."""
import os
import re
import time
from pathlib import Path

import click
from authlib.integrations.flask_client import OAuth
from authlib.integrations.base_client import OAuthError
from flask import Flask, abort, redirect, render_template, request, session, url_for
from werkzeug.middleware.proxy_fix import ProxyFix

from backend import invitations
from backend.invitations import digest, gmail
from database.accounts import find_account as account
from database.database import close_db, get_db as db, initialize_db
from database.invitations import mark_used

from backend.annotations import annotations, configure as configure_annotations, public_annotation_image
from backend.member_session import ROLE_LABELS, TOKEN, csrf_token, logged_in, require_csrf
from backend.profiles import MEMBER_NAME_LIMIT, list_members, member_profiles_panel
from backend.topics import topics_panel

DISCOVERY = "https://accounts.google.com/.well-known/openid-configuration"
INVITATION_LABELS = {"active": "Aktywne", "used": "Wykorzystane", "expired": "Wygasłe", "revoked": "Cofnięte"}


def create_app(settings=None):
    templates = Path(__file__).resolve().parents[1] / "frontend" / "templates"
    app = Flask(__name__, template_folder=str(templates), static_folder=None)
    app.config.from_mapping(
        SECRET_KEY=os.environ.get("INTERSOPHIA_SESSION_KEY"),
        DATABASE=os.environ.get("INTERSOPHIA_DB"),
        GOOGLE_CLIENT_ID=os.environ.get("GOOGLE_CLIENT_ID"),
        GOOGLE_CLIENT_SECRET=os.environ.get("GOOGLE_CLIENT_SECRET"),
        PUBLIC_ORIGIN=os.environ.get("INTERSOPHIA_ORIGIN", "https://dev.intersophia.pl"),
        ANNOTATION_GITHUB_APP_ID=os.environ.get("INTERSOPHIA_GITHUB_APP_ID"),
        ANNOTATION_GITHUB_INSTALLATION_ID=os.environ.get("INTERSOPHIA_GITHUB_INSTALLATION_ID"),
        ANNOTATION_GITHUB_KEY_FILE=os.environ.get("INTERSOPHIA_GITHUB_KEY_FILE"),
        SESSION_COOKIE_NAME="intersophia_accounts",
        SESSION_COOKIE_SECURE=True,
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        PERMANENT_SESSION_LIFETIME=28800,
        MAX_CONTENT_LENGTH=16 * 1024,
    )
    if settings:
        app.config.update(settings)
    if not app.secret_key or len(app.secret_key) < 32 or not app.config["DATABASE"]:
        raise RuntimeError("Configure a private session key (32+ characters) and database path")
    configure_annotations(app)
    app.wsgi_app = ProxyFix(app.wsgi_app, x_proto=1)
    oauth = OAuth(app)
    google = oauth.register(
        "google",
        client_id=app.config["GOOGLE_CLIENT_ID"],
        client_secret=app.config["GOOGLE_CLIENT_SECRET"],
        server_metadata_url=DISCOVERY,
        client_kwargs={"scope": "openid email profile", "code_challenge_method": "S256"},
    )

    app.teardown_appcontext(close_db)

    @app.after_request
    def private_response(response):
        response.headers["Cache-Control"] = "no-store"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        return response

    def login_page(error=None, status=200):
        return render_template("login.html", error=error, csrf=csrf_token()), status

    def access_denied():
        session.clear()
        return login_page("Dostęp do panelu został odebrany.", 403)

    @app.get("/logowanie")
    def login():
        return redirect(url_for("panel")) if logged_in() else login_page()

    @app.get("/zaproszenie/<token>")
    def open_invitation(token):
        if logged_in():
            return redirect(url_for("panel"), code=303)
        session.pop("invitation", None)
        if not TOKEN.fullmatch(token) or not invitations.find_active(db(), digest(token)):
            return login_page("Ten link jest już nieważny. Poproś o nowe zaproszenie.", 410)
        session["invitation"] = digest(token)
        return redirect(url_for("login"), code=303)

    @app.post("/auth/google")
    def google_start():
        require_csrf()
        if not app.config["GOOGLE_CLIENT_ID"] or not app.config["GOOGLE_CLIENT_SECRET"]:
            return login_page("Logowanie Google nie jest jeszcze skonfigurowane.", 503)
        chosen = invitations.find_active(db(), session.get("invitation"))
        if session.get("invitation") and not chosen:
            session.pop("invitation", None)
            return login_page("Ten link jest już nieważny. Poproś o nowe zaproszenie.", 410)
        options = {"prompt": "select_account"}
        if chosen:
            options["login_hint"] = chosen["email"]
        callback = app.config["PUBLIC_ORIGIN"].rstrip("/") + url_for("google_callback")
        return google.authorize_redirect(callback, **options)

    @app.get("/auth/google/callback")
    def google_callback():
        try:
            claims = google.authorize_access_token().get("userinfo") or {}
        except (OAuthError, ValueError):
            return login_page("Nie udało się zalogować. Spróbuj ponownie.", 400)
        subject = claims.get("sub")
        email = gmail(claims.get("email"))
        if not isinstance(subject, str) or not subject or not email or claims.get("email_verified") is not True:
            return login_page("Wybierz zweryfikowane konto Gmail.", 403)
        connection = db()
        connection.execute("BEGIN IMMEDIATE")
        with connection:
            hashed = session.get("invitation")
            invite = invitations.find_active(connection, hashed)
            if hashed and not invite:
                session.pop("invitation", None)
                return login_page("Ten link jest już nieważny. Poproś o nowe zaproszenie.", 410)
            if invite and email != invite["email"]:
                return login_page("To zaproszenie jest przypisane do innego konta Gmail. Wybierz właściwe konto.", 403)
            user = account(connection, "google_sub", subject)
            if user is None:
                if not invite:
                    return login_page("Aby dołączyć, otwórz otrzymany link z zaproszeniem.", 403)
                if connection.execute("SELECT 1 FROM users WHERE email=?", (email,)).fetchone():
                    return login_page("Ten adres jest już powiązany z innym kontem.", 403)
                name = str(claims.get("name") or "").strip()[:MEMBER_NAME_LIMIT]
                user_id = connection.execute(
                    "INSERT INTO users(google_sub,email,name) VALUES (?,?,?)", (subject, email, name)
                ).lastrowid
            else:
                if user["revoked_at"] is not None:
                    return access_denied()
                user_id = user["id"]
            if invite:
                mark_used(connection, hashed, user_id)
        session.clear()
        session["user_id"] = user_id
        session.permanent = True
        return redirect(url_for("panel"), code=303)

    def revoke_invitation(connection, user, status):
        invitation_id = request.form.get("invitation_id", "")
        if not re.fullmatch(r"[0-9a-f]{64}", invitation_id):
            abort(400)
        try:
            changed = invitations.revoke(connection, user["id"], invitation_id)
        except invitations.InactiveMember:
            session.clear()
            return redirect(url_for("login"), code=303)
        if not changed:
            abort(404, "Nie ma aktywnego zaproszenia, które możesz cofnąć.")
        return redirect(url_for("panel", widok="czlonkowie", status=status if status != "active" else None,
                                _anchor="invitations-title"), code=303)

    def invitation_link(token):
        return app.config["PUBLIC_ORIGIN"].rstrip("/") + "/zaproszenie/" + token

    def manage_access(connection, action):
        target_id = request.form.get("user_id", type=int)
        if not target_id or not 0 < target_id <= 2**63 - 1:
            abort(400)
        connection.execute("BEGIN IMMEDIATE")
        with connection:
            actor = logged_in()
            if actor is None or actor["role"] != "guardian":
                abort(403)
            target = account(connection, "id", target_id)
            if target is None:
                abort(404)
            if target["role"] == "guardian" or target["revoked_at"] is not None:
                abort(403)
            role = {"grant-board": "board", "remove-board": "member"}.get(action, target["role"])
            revoked_at = int(time.time()) if action == "revoke-access" else None
            connection.execute(
                "INSERT INTO user_access (user_id, role, revoked_at) VALUES (?, ?, ?) "
                "ON CONFLICT(user_id) DO UPDATE SET role=excluded.role, revoked_at=excluded.revoked_at",
                (target_id, role, revoked_at),
            )
        return redirect(url_for("panel", widok="czlonkowie", _anchor="members-title"), code=303)

    @app.route("/panel", methods=["GET", "POST"])
    def panel():
        if request.method == "GET" and "publiczny_wycinek" in request.args:
            return public_annotation_image(request.args["publiczny_wycinek"])
        user = logged_in()
        if request.args.get("widok") == "adnotacje":
            return annotations(user)
        if request.method == "GET" and request.args.get("widok") == "sesja-adnotacji":
            return {"annotations": True, "csrf": csrf_token()} if user is not None else ({"annotations": False}, 401)
        if user is None:
            return redirect(url_for("login"), code=303)
        connection = db()
        panel_view = request.args.get("widok")
        access_view = panel_view == "dostep"
        if access_view and user["role"] != "guardian":
            abort(403)
        removed_view = user["role"] == "guardian" and request.args.get("czlonkowie") == "usunieci"
        invitation_status = request.args.get("status", "active")
        if invitation_status not in INVITATION_LABELS and invitation_status != "all":
            invitation_status = "active"
        acknowledged = connection.execute(
            "SELECT 1 FROM welcome_acknowledgements WHERE user_id=?", (user["id"],)
        ).fetchone()
        if panel_view == "tematy" or panel_view in {"profil", "moj-profil"}:
            if not acknowledged:
                return redirect(url_for("panel"), code=303)
            if panel_view == "tematy":
                return topics_panel(connection, user)
            return member_profiles_panel(connection, user, panel_view)

        def view(error=None, link=None, email="", status=200):
            members = visible_invites = ()
            if acknowledged:
                members = list_members(connection, removed_view)
                visible_invites = invitations.list_visible(connection, user, invitation_status)
            return render_template("member.html", welcome=not acknowledged, csrf=csrf_token(),
                                   error=error, invite_link=link, invite_email=email,
                                   user=user, role_labels=ROLE_LABELS, member_profile_view="czlonkowie",
                                   members=members, removed_view=removed_view,
                                   invitations=visible_invites, invitation_labels=INVITATION_LABELS,
                                   invitation_status=invitation_status,
                                   show_invitation_issuers=invitations.can_manage_all(user)), status

        if request.method in {"GET", "HEAD"}:
            if access_view and acknowledged:
                return redirect(url_for("panel", widok="czlonkowie",
                                        czlonkowie="usunieci" if removed_view else None), code=303)
            return view()

        require_csrf()
        action = request.form.get("action")
        if action == "revoke-invitation":
            if not acknowledged:
                abort(403)
            return revoke_invitation(connection, user, invitation_status)
        if action in {"grant-board", "remove-board", "revoke-access"}:
            if not acknowledged:
                abort(403)
            return manage_access(connection, action)
        if action == "welcome":
            connection.execute("BEGIN IMMEDIATE")
            with connection:
                if logged_in() is None:
                    return redirect(url_for("login"), code=303)
                connection.execute("INSERT OR IGNORE INTO welcome_acknowledgements VALUES (?)", (user["id"],))
            return redirect(url_for("panel"), code=303)
        if action != "invite" or not acknowledged:
            abort(400)
        email = gmail(request.form.get("email"))
        if not email:
            return view("Podaj poprawny adres Gmail.", status=400)

        try:
            token = invitations.issue_for_member(connection, user["id"], email)
        except invitations.InactiveMember:
            session.clear()
            return redirect(url_for("login"), code=303)
        except invitations.InvitationLimitReached:
            return view("Limit 10 zaproszeń w ciągu 24 godzin został wykorzystany. Spróbuj później.",
                        email=email, status=429)
        return view(link=invitation_link(token), email=email)

    @app.post("/wyloguj")
    def logout():
        require_csrf()
        session.clear()
        return redirect(url_for("login"), code=303)

    @app.get("/auth/health")
    def health():
        db().execute("SELECT count(*) FROM welcome_acknowledgements").fetchone()
        db().execute("SELECT role FROM user_access LIMIT 1").fetchone()
        db().execute("SELECT digest FROM invitation_revocations LIMIT 1").fetchone()
        db().execute("SELECT id FROM annotations LIMIT 1").fetchone()
        db().execute("SELECT id FROM annotation_replies LIMIT 1").fetchone()
        db().execute("SELECT annotation_id FROM annotation_closures LIMIT 1").fetchone()
        db().execute("SELECT annotation_id FROM annotation_publications LIMIT 1").fetchone()
        db().execute("SELECT id FROM meeting_topics LIMIT 1").fetchone()
        db().execute("SELECT topic_id FROM meeting_topic_likes LIMIT 1").fetchone()
        db().execute("SELECT topic_id FROM meeting_topic_states LIMIT 1").fetchone()
        db().execute("SELECT topic_id FROM meeting_topic_publications LIMIT 1").fetchone()
        db().execute("SELECT topic_id FROM meeting_topic_attachments LIMIT 1").fetchone()
        db().execute("SELECT user_id FROM member_profiles LIMIT 1").fetchone()
        return {"status": "ok", "google_configured": bool(
            app.config["GOOGLE_CLIENT_ID"] and app.config["GOOGLE_CLIENT_SECRET"])}

    @app.cli.command("init-db")
    def init_db():
        initialize_db()

    @app.cli.command("bootstrap-guardian")
    @click.argument("email")
    def bootstrap_guardian(email):
        email = gmail(email)
        if email is None:
            raise click.ClickException("Enter a Gmail address.")
        connection = db()
        connection.execute("BEGIN IMMEDIATE")
        with connection:
            target = account(connection, "email", email)
            if target is None or target["revoked_at"] is not None:
                raise click.ClickException("An active account for this Gmail is required.")
            if target["role"] != "guardian":
                if connection.execute("SELECT 1 FROM user_access WHERE role='guardian'").fetchone():
                    raise click.ClickException("A guardian already exists.")
                connection.execute(
                    "INSERT INTO user_access (user_id, role) VALUES (?, 'guardian') "
                    "ON CONFLICT(user_id) DO UPDATE SET role='guardian'",
                    (target["id"],),
                )
        click.echo("Guardian account verified.")

    @app.cli.command("invite")
    @click.argument("email")
    @click.option("--hours", type=click.IntRange(1, 168), default=48)
    def create_invitation(email, hours):
        email = gmail(email)
        if not email:
            raise click.ClickException("Enter a Gmail address.")
        token = invitations.issue_from_cli(db(), email, hours)
        click.echo(invitation_link(token))

    return app
