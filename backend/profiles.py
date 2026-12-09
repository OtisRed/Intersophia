"""Private member profiles and member directory."""
from io import BytesIO

from flask import Blueprint, abort, redirect, render_template, request, send_file, url_for

from backend.member_session import ROLE_LABELS, csrf_token, logged_in, require_csrf
from backend.topic_attachments import TOPIC_FILE_LIMIT, TOPIC_FILE_LIMIT_MB, normalized_photo
from database import profiles as repository
from database.database import transaction

blueprint = Blueprint("profiles", __name__)

MEMBER_NAME_LIMIT = 120
PROFILE_LIMITS = {"name": MEMBER_NAME_LIMIT, "study": 120, "interests": 300, "bio": 1000}


@blueprint.endpoint("profiles.panel")
def member_profiles_panel(connection, user, panel_view):
    reading = request.method in {"GET", "HEAD"}

    def render(status=200, **details):
        return render_template("member.html", member_profile_view=panel_view, user=user, role_labels=ROLE_LABELS,
                               csrf=csrf_token(), **details), status

    editing = panel_view == "moj-profil"
    if editing and "czlonek" in request.args:
        abort(400)
    member_id = request.args.get("czlonek", type=int) if "czlonek" in request.args else user["id"]
    if not member_id or not 0 < member_id <= 2**63 - 1:
        abort(404)
    profile = repository.find_profile(connection, member_id)
    if profile is None:
        abort(404)
    if reading and not editing and request.args.get("zdjecie") == "1":
        photo = repository.find_photo(connection, member_id)
        if photo is None:
            abort(404)
        return send_file(BytesIO(photo["photo"]), mimetype="image/jpeg", conditional=False)

    email = profile["email"] if member_id == user["id"] or user["role"] == "guardian" else None

    def profile_page(status=200, error=None, values=None):
        return render(status, profile=profile, profile_email=email, profile_error=error,
                      profile_values=values if values is not None else profile, profile_limits=PROFILE_LIMITS,
                      profile_file_limit=TOPIC_FILE_LIMIT_MB)

    if reading:
        return profile_page()
    if not editing:
        abort(405)

    request.max_content_length = TOPIC_FILE_LIMIT + 64 * 1024
    require_csrf()
    if request.form.get("action") != "save-profile":
        abort(400)
    fields = {name: request.form.get(name, "").strip() for name in PROFILE_LIMITS}
    fields["name"] = request.form.get("name", profile["name"]).strip()
    if any(len(fields[name]) > limit for name, limit in PROFILE_LIMITS.items()):
        values = {name: fields[name][:limit] for name, limit in PROFILE_LIMITS.items()}
        return profile_page(400, "Skróć pola profilu do podanych limitów.", values)
    upload = request.files.get("photo")
    try:
        photo = normalized_photo(upload, 640) if upload else None
    except ValueError as error:
        return profile_page(400, str(error), fields)

    with transaction(connection, write=True):
        actor = logged_in()
        if actor is None:
            return redirect(url_for("accounts.login"), code=303)
        if "name" in request.form:
            repository.save_name(connection, fields["name"], actor["id"])
        replace_photo = bool(upload or request.form.get("remove_photo"))
        repository.save_profile(
            connection, actor["id"], fields["study"], fields["interests"], fields["bio"], photo, replace_photo,
        )
    return redirect(url_for("panel.index", widok="profil", czlonek=actor["id"]), code=303)
