"""Dispatch the public panel URL, including its legacy query-string views."""
from flask import Blueprint, abort, current_app, redirect, render_template, request, session, url_for

from backend import invitations
from backend.accounts import invitation_link, manage_access, revoke_invitation
from backend.invitations import INVITATION_DIGEST, gmail
from backend.member_session import ROLE_LABELS, csrf_token, logged_in, require_csrf
from database import accounts as repository, profiles as profiles_repository
from database.database import get_db as db, transaction
from database.statuses import InvitationStatus

blueprint = Blueprint("panel", __name__)
FEATURE_VIEWS = {"tematy": "topics.panel", "profil": "profiles.panel", "moj-profil": "profiles.panel"}
INVITATION_LABELS = {
    InvitationStatus.ACTIVE: "Aktywne",
    InvitationStatus.USED: "Wykorzystane",
    InvitationStatus.EXPIRED: "Wygasłe",
    InvitationStatus.REVOKED: "Cofnięte",
}


@blueprint.route("/panel", methods=["GET", "POST"])
def index():
    if request.method == "GET" and "publiczny_wycinek" in request.args:
        return current_app.view_functions["annotations.public_image"](request.args["publiczny_wycinek"])
    if request.method in {"GET", "HEAD"} and request.args.get("widok") == "publiczni-wspoladministratorzy":
        return {"administrators": repository.list_privacy_administrators(db())}
    user = logged_in()
    if request.args.get("widok") == "adnotacje":
        return current_app.view_functions["annotations.panel"](user)
    if request.method == "GET" and request.args.get("widok") == "sesja-adnotacji":
        return current_app.view_functions["annotations.session"](user)
    if user is None:
        return redirect(url_for("accounts.login"), code=303)
    connection = db()
    panel_view = request.args.get("widok")
    access_view = panel_view == "dostep"
    if access_view and user["role"] != "guardian":
        abort(403)
    removed_view = user["role"] == "guardian" and request.args.get("czlonkowie") == "usunieci"
    invitation_status = request.args.get("status", InvitationStatus.ACTIVE)
    if invitation_status not in INVITATION_LABELS and invitation_status != "all":
        invitation_status = InvitationStatus.ACTIVE
    acknowledged = repository.welcome_acknowledged(connection, user["id"])
    if panel_view in FEATURE_VIEWS:
        if not acknowledged:
            return redirect(url_for("panel.index"), code=303)
        return current_app.view_functions[FEATURE_VIEWS[panel_view]](connection, user, panel_view)

    def view(error=None, link=None, email="", status=200):
        members = visible_invites = ()
        if acknowledged:
            members = profiles_repository.list_members(connection, removed_view)
            visible_invites = invitations.list_visible(connection, user, invitation_status)
        return render_template("member.html", welcome=not acknowledged, csrf=csrf_token(),
                               error=error, invite_link=link, invite_email=email,
                               privacy_url=(current_app.config["PUBLIC_ORIGIN"].rstrip("/")
                                            + "/assets/polityka-prywatnosci.html"),
                               user=user, role_labels=ROLE_LABELS, member_profile_view="czlonkowie",
                               members=members, removed_view=removed_view,
                               invitations=visible_invites, invitation_labels=INVITATION_LABELS,
                               invitation_status=invitation_status,
                               show_invitation_issuers=invitations.can_manage_all(user)), status

    if request.method in {"GET", "HEAD"}:
        if access_view and acknowledged:
            return redirect(url_for("panel.index", widok="czlonkowie",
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
        with transaction(connection, write=True):
            if logged_in() is None:
                return redirect(url_for("accounts.login"), code=303)
            repository.acknowledge_welcome(connection, user["id"])
        return redirect(url_for("panel.index"), code=303)
    if action not in {"invite", "reissue-invitation"} or not acknowledged:
        abort(400)
    email = ""
    if action == "invite":
        email = gmail(request.form.get("email"))
        if not email:
            return view("Podaj poprawny adres Gmail.", status=400)

    try:
        if action == "reissue-invitation":
            digest = request.form.get("invitation_id", "")
            if not INVITATION_DIGEST.fullmatch(digest):
                abort(400)
            token, email = invitations.reissue_for_member(connection, user["id"], digest)
        else:
            token = invitations.issue_for_member(connection, user["id"], email)
    except invitations.InvitationNotReissuable:
        return view("Tego zaproszenia nie można ponowić.", status=404)
    except invitations.InactiveMember:
        session.clear()
        return redirect(url_for("accounts.login"), code=303)
    except invitations.InvitationLimitReached:
        return view("Limit 10 zaproszeń w ciągu 24 godzin został wykorzystany. Spróbuj później.",
                    email=email, status=429)
    return view(link=invitation_link(token), email=email)
