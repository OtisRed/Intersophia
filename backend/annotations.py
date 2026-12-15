"""Annotation capture, discussion and GitHub publication."""
from base64 import b64encode
from hashlib import sha256
import re
import secrets
import struct
import time

from flask import Blueprint, Response, abort, current_app, request, url_for
from itsdangerous import BadData, URLSafeTimedSerializer

from backend.github_annotations import REPO, GitHubPublisher, GitHubRejected, public_text, redact
from backend.member_session import TOKEN, csrf_token, logged_in, require_csrf
from database import annotations as repository
from database.account_closure import is_reviewed_annotation
from database.database import get_db as db, transaction
from database.statuses import AnnotationPublicationState, PENDING_ANNOTATION_PUBLICATION_STATES

blueprint = Blueprint("annotations", __name__)

ANNOTATION_IMAGE_LIMIT = 512 * 1024
ANNOTATION_KEY = re.compile(r"[a-z0-9-]{1,100}")
ANNOTATION_DRAFT = re.compile(r"[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}")
ANNOTATION_RECT_COORDINATES = r"([0-9]{1,5}),([0-9]{1,5}),([0-9]{1,5}),([0-9]{1,5})"
ANNOTATION_SPACE = re.compile(r"space\|(?:main|header|page)\|" + ANNOTATION_RECT_COORDINATES)
ANNOTATION_REGION_RECT = re.compile(r"@(?:desktop|mobile)/(?:main|header|page)/" + ANNOTATION_RECT_COORDINATES)
FAQ_PAGE_TARGETS = {"page-facebook", "page-messenger", "page-instagram", "page-onenote",
                    "page-discord", "page-login", "page-footer"}
PANEL_HEADER_TARGETS = {"panel-home", "panel-logout"}
PANEL_MEMBER_TARGETS = {"member-panel", "member-nav", "member-nav-invites", "member-nav-topics",
                        "member-nav-access", "member-nav-members", "member-nav-profile"}
PANEL_ANNOTATION_TARGETS = {
    "panel:welcome": {"welcome-title", "community-rules", "welcome-acknowledge"},
    "panel:invites": {"member-panel", "member-nav", "invite-title", "invite-email-label",
                      "invite-create", "invitation-list", "invitation-filter", "member-nav-invites",
                      "member-nav-access", "invite-status-label", "invite-filter-submit"},
    "panel:access": {"member-panel", "member-nav", "access-title", "member-filter",
                     "member-nav-invites", "member-nav-access", "member-filter-active", "member-filter-removed"},
    "panel:topics": {"member-panel", "member-nav", "member-nav-invites", "member-nav-access",
                     "topics-title", "topic-title-label", "topic-description-label", "topic-create", "topic-list"},
    "panel:members": {"members-title", "invite-title", "invite-email-label", "invite-create",
                      "invitation-list", "invitation-filter", "invite-status-label", "invite-filter-submit",
                      "member-filter", "member-filter-active", "member-filter-removed"},
    "panel:profile": {"member-profile-back"},
    "panel:profile-edit": {"my-profile-title", "profile-save"},
}
PANEL_ANNOTATION_PATHS = {
    "panel:access": "/panel?widok=dostep", "panel:topics": "/panel?widok=tematy",
    "panel:members": "/panel?widok=czlonkowie", "panel:profile": "/panel?widok=profil",
    "panel:profile-edit": "/panel?widok=moj-profil",
}
def annotation_path(view, target):
    if view in PANEL_ANNOTATION_TARGETS:
        if target in PANEL_HEADER_TARGETS or target in PANEL_ANNOTATION_TARGETS[view] or (
            view != "panel:welcome" and target in PANEL_MEMBER_TARGETS
        ):
            return PANEL_ANNOTATION_PATHS.get(view, "/panel")
        return None
    if view.startswith("faq:") and ANNOTATION_KEY.fullmatch(question := view[4:]):
        if question == "home" and target in FAQ_PAGE_TARGETS:
            return "/"
        if target in {"brand", "resources", "section-heading", f"faq:{question}:question", f"faq:{question}:answer"}:
            return "/" if question == "home" else f"/#{question}"
    return None


def valid_annotation_rectangle(match):
    if not match:
        return False
    left, top, right, bottom = map(int, match.groups())
    return 0 <= left < right <= 10000 and 0 <= top < bottom <= 10000


def annotation_region_path(view, target):
    path = annotation_path(view, "brand" if view.startswith("faq:") else "panel-home")
    if target.startswith("space|"):
        return path if valid_annotation_rectangle(ANNOTATION_SPACE.fullmatch(target)) else None
    if not target.startswith("region|"):
        return annotation_path(view, target)
    parts = target[7:].split("|")
    if parts[0].startswith("@") and not valid_annotation_rectangle(ANNOTATION_REGION_RECT.fullmatch(parts.pop(0))):
        return None
    if not 1 <= len(parts) <= 24 or len(set(parts)) != len(parts):
        return None
    for part in parts:
        anchor_view, _, anchor_target = part.partition("/")
        same_scope = (anchor_view.startswith("faq:") if view.startswith("faq:") else anchor_view == view)
        if not same_scope or not annotation_path(anchor_view, anchor_target):
            return None
    return path


def valid_annotation_image(image):
    if not 45 <= len(image) <= ANNOTATION_IMAGE_LIMIT:
        return False
    if not image.startswith(b"\x89PNG\r\n\x1a\n\x00\x00\x00\x0dIHDR"):
        return False
    if not image.endswith(b"\x00\x00\x00\x00IEND\xaeB\x60\x82"):
        return False
    width, height = struct.unpack_from("!II", image, 16)
    return 0 < width <= 2048 and 0 < height <= 2048 and width * height <= 2_000_000


def configure(app):
    app_id = app.config["ANNOTATION_GITHUB_APP_ID"]
    installation_id = app.config["ANNOTATION_GITHUB_INSTALLATION_ID"]
    key_file = app.config["ANNOTATION_GITHUB_KEY_FILE"]
    if app_id and app_id.isdecimal() and installation_id and installation_id.isdecimal() and key_file:
        app.extensions["annotation_github"] = GitHubPublisher(app_id, installation_id, key_file)
    app.extensions["annotation_preview_signer"] = URLSafeTimedSerializer(app.secret_key, salt="annotation-publication-preview-v2")


def discussion_state(connection, annotation_id, can_manage):
    replies = repository.list_replies(connection, annotation_id)
    closed = repository.is_closed(connection, annotation_id)
    publication = repository.publication_status(connection, annotation_id)
    return {
        "replies": [dict(reply) for reply in replies],
        "has_replies": bool(replies),
        "closed": closed,
        "can_close": can_manage and not closed,
        "can_publish": can_manage and bool(replies),
        "publication_configured": "annotation_github" in current_app.extensions,
        "publication": export_status(publication),
    }

def export_status(row):
    state = row["state"] if row else "new"
    number = row["issue_number"] if row else None
    return {"state": state, "url": f"https://github.com/{REPO}/issues/{number}" if number else None}

@blueprint.endpoint("annotations.public_image")
def public_annotation_image(public_key):
    if not TOKEN.fullmatch(public_key):
        abort(404)
    row = repository.find_public_image(db(), public_key)
    if row is None:
        abort(404)
    return Response(row["image"], mimetype="image/png")

def export_preview(connection, annotation, user):
    image_mode = request.form.get("image_mode", "omit")
    if image_mode not in {"include", "omit"}:
        abort(400)
    image = repository.find_image(connection, annotation["id"])["image"] if image_mode == "include" else b""
    if image_mode == "include" and not image:
        abort(409)
    raw_title = request.form.get("title", "")
    raw_summary = request.form.get("summary", "")
    clean_title, clean_summary = redact(raw_title), redact(raw_summary)
    title = " ".join(clean_title.split())
    summary = public_text(clean_summary.strip())
    chosen = set(request.form.getlist("reply", type=int))
    replies = repository.list_export_replies(connection, annotation["id"])
    if not 0 < len(title) <= 120 or not 0 < len(summary) <= 5000:
        abort(400)
    if not chosen.issubset({reply["id"] for reply in replies}):
        abort(400)
    origin = current_app.config["PUBLIC_ORIGIN"].rstrip("/")
    body = f"{summary}\n\nStrona: {origin}{annotation['path']}"
    context = [public_text(reply["comment"]) for reply in replies if reply["id"] in chosen]
    if context:
        body += "\n\n### Wybrane odpowiedzi\n\n" + "\n\n---\n\n".join(context)
    if len(body) > 12000:
        abort(400)
    payload = {"annotation_id": annotation["id"], "actor_id": user["id"], "title": title, "body": body,
               "image_mode": image_mode, "image_sha256": sha256(image).hexdigest() if image else None}
    draft = {
        "title": clean_title if clean_title != raw_title else None,
        "summary": clean_summary if clean_summary != raw_summary else None,
        "replies": [{"id": reply["id"], "comment": redact(reply["comment"])} for reply in replies],
    }
    return {"title": title, "body": body, "proof": current_app.extensions["annotation_preview_signer"].dumps(payload),
            "image_mode": image_mode, "image": b64encode(image).decode("ascii") if image else None, "draft": draft}

def annotation_export(connection, annotation_id):
    request.max_content_length = 64 * 1024
    require_csrf()
    action = request.args["publikacja"]
    publisher = current_app.extensions.get("annotation_github")
    proof = None
    if action == "send":
        try:
            proof = current_app.extensions["annotation_preview_signer"].loads(request.form.get("proof", ""), max_age=900)
        except BadData:
            return {"error": "Podgląd wygasł. Przygotuj go ponownie."}, 400
    with transaction(connection, write=action == "send"):
        user = logged_in()
        if user is None:
            abort(401)
        annotation = repository.find_annotation(connection, annotation_id)
        if annotation is None:
            abort(404)
        if user["id"] != annotation["author_id"] and user["role"] != "guardian":
            abort(403)
        if is_reviewed_annotation(connection, annotation_id):
            return {"error": "Tego wątku nie można wyeksportować po anonimizacji."}, 409
        if not repository.has_replies(connection, annotation_id):
            return {"error": "Dodaj odpowiedź przed publikacją."}, 409
        if action == "preview":
            return export_preview(connection, annotation, user)
        if action not in {"send", "check"}:
            abort(400)
        if proof and (proof["annotation_id"] != annotation_id or proof["actor_id"] != user["id"]):
            abort(403)
        if proof and (proof.get("image_mode") not in {"include", "omit"}
                      or proof["image_mode"] != request.form.get("image_mode", "omit")):
            return {"error": "Wariant wycinka zmienił się. Przygotuj podgląd ponownie."}, 409
        row = repository.find_publication(connection, annotation_id)
        if row and row["state"] == AnnotationPublicationState.PUBLISHED:
            return export_status(row)
        if publisher is None:
            return {"error": "GitHub App nie jest jeszcze podpięta."}, 503
        create = action == "send" and (row is None or row["state"] == AnnotationPublicationState.FAILED)
        if create:
            image = repository.find_image(connection, annotation_id)["image"] if proof["image_mode"] == "include" else b""
            if (sha256(image).hexdigest() if image else None) != proof["image_sha256"]:
                return {"error": "Wycinek zmienił się. Przygotuj podgląd ponownie."}, 409
            public_key = secrets.token_urlsafe(32)
            if not image:
                # The reconciliation marker must not be a valid public image token.
                public_key = "no-image:" + public_key
            requested_at = int(time.time())
            repository.reserve_publication(connection, public_key, requested_at, annotation_id, image)
        elif row and row["state"] in PENDING_ANNOTATION_PUBLICATION_STATES:
            public_key, requested_at = row["public_key"], row["requested_at"]
        else:
            return export_status(row)

    marker = f"<!-- intersophia-publication:{public_key} -->"
    try:
        if create:
            body = proof["body"]
            if image:
                image_url = current_app.config["PUBLIC_ORIGIN"].rstrip("/") + url_for("panel.index", publiczny_wycinek=public_key)
                body += f"\n\n![Zatwierdzony wycinek]({image_url})"
            number = publisher.create(proof["title"], f"{body}\n\n{marker}")
        else:
            number = publisher.find(marker, requested_at)
        state = AnnotationPublicationState.PUBLISHED if number else AnnotationPublicationState.CHECKING
    except GitHubRejected:
        number = None
        state = AnnotationPublicationState.FAILED if create else AnnotationPublicationState.CHECKING
    except Exception:
        # The issue may have been accepted before the response was lost.
        number, state = None, AnnotationPublicationState.CHECKING
    with transaction(connection, write=True):
        repository.finish_publication(connection, state, number, annotation_id, public_key)
        row = repository.publication_status(connection, annotation_id)
    return export_status(row)

def annotation_discussion(connection, user):
    annotation_id = request.args.get("watek", type=int)
    if not annotation_id or not 0 < annotation_id <= 2**63 - 1:
        abort(404)
    writing = request.method == "POST"
    if writing and "publikacja" in request.args:
        return annotation_export(connection, annotation_id)
    if writing:
        require_csrf()
    with transaction(connection, write=writing):
        actor = logged_in() if writing else user
        if actor is None:
            abort(401)
        annotation = repository.find_author(connection, annotation_id)
        if annotation is None:
            abort(404)
        can_manage = actor["id"] == annotation["author_id"] or actor["role"] == "guardian"
        if writing:
            action = request.form.get("action")
            if action == "close":
                if not can_manage:
                    abort(403)
                repository.close_discussion(connection, annotation_id, actor["id"], int(time.time()))
            elif action == "reply":
                comment = request.form.get("comment", "").strip()
                draft = request.form.get("draft", "")
                if not 0 < len(comment) <= 3000 or not ANNOTATION_DRAFT.fullmatch(draft):
                    abort(400)
                identifiers = (annotation_id, actor["id"], draft)
                if not repository.has_reply(connection, identifiers):
                    if repository.is_closed(connection, annotation_id):
                        return {"error": "Dyskusja jest zamknięta."}, 409
                    repository.insert_reply(connection, identifiers, comment, int(time.time()))
            else:
                abort(400)
        return discussion_state(connection, annotation_id, can_manage)

@blueprint.endpoint("annotations.panel")
def annotations(user):
    if user is None:
        abort(401)
    connection = db()
    if "watek" in request.args:
        return annotation_discussion(connection, user)
    if request.method == "POST":
        request.max_content_length = ANNOTATION_IMAGE_LIMIT + 24 * 1024
        require_csrf()
        view = request.form.get("view", "")
        target = request.form.get("target", "")
        path = annotation_region_path(view, target) if len(target) <= 4096 else None
        comment = request.form.get("comment", "").strip()
        draft = request.form.get("draft", "")
        uploaded = request.files.get("image")
        image = uploaded.read(ANNOTATION_IMAGE_LIMIT + 1) if uploaded else b""
        if not path or not 0 < len(comment) <= 3000 or not ANNOTATION_DRAFT.fullmatch(draft):
            abort(400)
        if not valid_annotation_image(image):
            abort(400)
        if view == "panel:access" and user["role"] != "guardian":
            abort(403)
        with transaction(connection, write=True):
            actor = logged_in()
            if actor is None:
                abort(401)
            if view == "panel:access" and actor["role"] != "guardian":
                abort(403)
            repository.insert_annotation(
                connection, actor["id"], draft, view, target, path, comment, image, int(time.time()),
            )
            annotation_id = repository.find_by_draft(connection, actor["id"], draft)["id"]
        return {"id": annotation_id}, 201

    if "obraz" in request.args:
        image_id = request.args.get("obraz", type=int)
        if not image_id or not 0 < image_id <= 2**63 - 1:
            abort(404)
        row = repository.find_image(connection, image_id)
        if row is None:
            abort(404)
        return Response(row["image"], mimetype="image/png")

    scope = request.args.get("zakres", "")
    if scope not in {"faq", *PANEL_ANNOTATION_TARGETS}:
        abort(400)
    legacy_invites = "panel:invites" if scope == "panel:members" else None
    legacy_access = "panel:access" if scope == "panel:members" and user["role"] == "guardian" else None
    entries = repository.list_open(connection, user["id"], scope, legacy_invites, legacy_access,
                                   request.args.get("filtr") == "moje")
    return {"items": [dict(row) for row in entries]}


@blueprint.endpoint("annotations.session")
def annotation_session(user):
    if user is None:
        return {"annotations": False}, 401
    return {"annotations": True, "csrf": csrf_token()}
