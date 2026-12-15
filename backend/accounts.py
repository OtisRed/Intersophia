"""Accounts and invitation routes, Google OAuth and member administration."""
import time
from urllib.parse import parse_qs, urlsplit

import click
from authlib.integrations.base_client import OAuthError
from authlib.integrations.flask_client import OAuth
from flask import Blueprint, abort, current_app, redirect, render_template, request, session, url_for

from backend import invitations
from backend.account_closure import close_account
from backend.invitations import INVITATION_DIGEST, digest, gmail
from backend.member_session import TOKEN, csrf_token, logged_in, require_csrf
from backend.profiles import MEMBER_NAME_LIMIT
from database import accounts as repository
from database.account_closure import INERT_PREFIX
from database.accounts import find_account as account
from database.database import get_db as db, transaction
from database.invitations import mark_used
from database.statuses import InvitationStatus

blueprint = Blueprint("accounts", __name__, cli_group=None)
DISCOVERY = "https://accounts.google.com/.well-known/openid-configuration"
blueprint.cli.add_command(close_account)


def configure(app):
    oauth = OAuth(app)
    app.extensions["intersophia_google"] = oauth.register(
        "google",
        client_id=app.config["GOOGLE_CLIENT_ID"],
        client_secret=app.config["GOOGLE_CLIENT_SECRET"],
        server_metadata_url=DISCOVERY,
        client_kwargs={"scope": "openid email profile", "code_challenge_method": "S256"},
    )



def login_page(error=None, status=200):
    return render_template("login.html", error=error, csrf=csrf_token()), status

def access_denied():
    session.clear()
    return login_page("Dostęp do panelu został odebrany.", 403)

@blueprint.get("/logowanie")
def login():
    return redirect(url_for("panel.index")) if logged_in() else login_page()

@blueprint.get("/zaproszenie/<token>")
def open_invitation(token):
    if logged_in():
        return redirect(url_for("panel.index"), code=303)
    session.pop("invitation", None)
    if not TOKEN.fullmatch(token) or not invitations.find_active(db(), digest(token)):
        return login_page("Ten link jest już nieważny. Poproś o nowe zaproszenie.", 410)
    session["invitation"] = digest(token)
    return redirect(url_for("accounts.login"), code=303)

@blueprint.post("/auth/google")
def google_start():
    require_csrf()
    if not current_app.config["GOOGLE_CLIENT_ID"] or not current_app.config["GOOGLE_CLIENT_SECRET"]:
        return login_page("Logowanie Google nie jest jeszcze skonfigurowane.", 503)
    chosen = invitations.find_active(db(), session.get("invitation"))
    if session.get("invitation") and not chosen:
        session.pop("invitation", None)
        return login_page("Ten link jest już nieważny. Poproś o nowe zaproszenie.", 410)
    options = {"prompt": "select_account"}
    if chosen:
        options["login_hint"] = chosen["email"]
    callback = current_app.config["PUBLIC_ORIGIN"].rstrip("/") + url_for("accounts.google_callback")
    google = current_app.extensions["intersophia_google"]
    return google.authorize_redirect(callback, **options)

@blueprint.get("/auth/google/callback")
def google_callback():
    try:
        google = current_app.extensions["intersophia_google"]
        claims = google.authorize_access_token().get("userinfo") or {}
    except (OAuthError, ValueError):
        return login_page("Nie udało się zalogować. Spróbuj ponownie.", 400)
    subject = claims.get("sub")
    email = gmail(claims.get("email"))
    if (not isinstance(subject, str) or not subject or subject.startswith(INERT_PREFIX)
            or not email or claims.get("email_verified") is not True):
        return login_page("Wybierz zweryfikowane konto Gmail.", 403)
    connection = db()
    with transaction(connection, write=True):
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
            if repository.email_exists(connection, email):
                return login_page("Ten adres jest już powiązany z innym kontem.", 403)
            name = str(claims.get("name") or "").strip()[:MEMBER_NAME_LIMIT]
            user_id = repository.create_user(connection, subject, email, name)
        else:
            if user["revoked_at"] is not None:
                return access_denied()
            user_id = user["id"]
        if invite:
            mark_used(connection, hashed, user_id, int(time.time()))
    session.clear()
    session["user_id"] = user_id
    session.permanent = True
    return redirect(url_for("panel.index"), code=303)

def revoke_invitation(connection, user, status):
    invitation_id = request.form.get("invitation_id", "")
    if not INVITATION_DIGEST.fullmatch(invitation_id):
        abort(400)
    try:
        changed = invitations.revoke(connection, user["id"], invitation_id)
    except invitations.InactiveMember:
        session.clear()
        return redirect(url_for("accounts.login"), code=303)
    if not changed:
        abort(404, "Nie ma aktywnego zaproszenia, które możesz cofnąć.")
    return redirect(url_for("panel.index", widok="czlonkowie", status=status if status != InvitationStatus.ACTIVE else None,
                            _anchor="invitations-title"), code=303)

def invitation_link(token):
    return current_app.config["PUBLIC_ORIGIN"].rstrip("/") + "/zaproszenie/" + token

def manage_access(connection, action):
    target_id = request.form.get("user_id", type=int)
    if not target_id or not 0 < target_id <= 2**63 - 1:
        abort(400)
    with transaction(connection, write=True):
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
        repository.save_access(connection, target_id, role, revoked_at)
    return redirect(url_for("panel.index", widok="czlonkowie", _anchor="members-title"), code=303)

@blueprint.post("/wyloguj")
def logout():
    require_csrf()
    session.clear()
    return redirect(url_for("accounts.login"), code=303)

@blueprint.cli.command("bootstrap-guardian")
@click.argument("email")
def bootstrap_guardian(email):
    email = gmail(email)
    if email is None:
        raise click.ClickException("Enter a Gmail address.")
    connection = db()
    with transaction(connection, write=True):
        target = account(connection, "email", email)
        if target is None or target["revoked_at"] is not None:
            raise click.ClickException("An active account for this Gmail is required.")
        if target["role"] != "guardian":
            if repository.guardian_exists(connection):
                raise click.ClickException("A guardian already exists.")
            repository.assign_guardian(connection, target["id"])
    click.echo("Guardian account verified.")

@blueprint.cli.command("purge-invitation-history")
@click.option("--require-staging-postgres", is_flag=True)
def purge_invitation_history(require_staging_postgres):
    if require_staging_postgres:
        dsn = urlsplit(current_app.config.get("POSTGRES_DSN") or "")
        if (current_app.config["PUBLIC_ORIGIN"] != "https://dev.intersophia.pl"
                or dsn.path != "/intersophia_dev"
                or parse_qs(dsn.query).get("sslmode") != ["verify-full"]):
            raise click.ClickException("Expected the staging PostgreSQL database with verified TLS.")
    click.echo(f"Removed invitations: {invitations.purge_history(db())}")


@blueprint.cli.command("invite")
@click.argument("email")
@click.option("--hours", type=click.IntRange(1, 168), default=48)
def create_invitation(email, hours):
    email = gmail(email)
    if not email:
        raise click.ClickException("Enter a Gmail address.")
    token = invitations.issue_from_cli(db(), email, hours)
    click.echo(invitation_link(token))
