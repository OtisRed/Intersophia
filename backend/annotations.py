"""Annotation capture, discussion and GitHub publication."""
import re
import secrets
import struct
import time

from flask import Response, abort, current_app, request, url_for
from itsdangerous import BadData, URLSafeTimedSerializer

from backend.github_annotations import REPO, GitHubPublisher, GitHubRejected, public_text, redact
from backend.member_session import TOKEN, logged_in, require_csrf
from database.database import get_db as db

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
    app.extensions["annotation_preview_signer"] = URLSafeTimedSerializer(app.secret_key, salt="annotation-publication-preview")


def discussion_state(connection, annotation_id, can_manage):
    replies = connection.execute(
        "SELECT r.id,r.comment,r.created_at,COALESCE(NULLIF(u.name,''),'Członek SKN') AS author "
        "FROM annotation_replies r JOIN users u ON u.id=r.author_id "
        "WHERE r.annotation_id=? ORDER BY r.id",
        (annotation_id,),
    ).fetchall()
    closed = connection.execute(
        "SELECT 1 FROM annotation_closures WHERE annotation_id=?", (annotation_id,)
    ).fetchone() is not None
    publication = connection.execute(
        "SELECT state, issue_number FROM annotation_publications WHERE annotation_id=?", (annotation_id,)
    ).fetchone()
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

def public_annotation_image(public_key):
    if not TOKEN.fullmatch(public_key):
        abort(404)
    row = db().execute(
        "SELECT image FROM annotation_publications WHERE public_key=? AND state='published'", (public_key,)
    ).fetchone()
    if row is None:
        abort(404)
    return Response(row["image"], mimetype="image/png")

def export_preview(connection, annotation, user):
    raw_title = request.form.get("title", "")
    raw_summary = request.form.get("summary", "")
    clean_title, clean_summary = redact(raw_title), redact(raw_summary)
    title = " ".join(clean_title.split())
    summary = public_text(clean_summary.strip())
    chosen = set(request.form.getlist("reply", type=int))
    replies = connection.execute(
        "SELECT id,comment FROM annotation_replies WHERE annotation_id=? ORDER BY id", (annotation["id"],)
    ).fetchall()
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
    payload = {"annotation_id": annotation["id"], "actor_id": user["id"], "title": title, "body": body}
    draft = {
        "title": clean_title if clean_title != raw_title else None,
        "summary": clean_summary if clean_summary != raw_summary else None,
        "replies": [{"id": reply["id"], "comment": redact(reply["comment"])} for reply in replies],
    }
    return {"title": title, "body": body, "proof": current_app.extensions["annotation_preview_signer"].dumps(payload), "draft": draft}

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
    connection.execute("BEGIN IMMEDIATE" if action == "send" else "BEGIN")
    with connection:
        user = logged_in()
        if user is None:
            abort(401)
        annotation = connection.execute(
            "SELECT id,author_id,path FROM annotations WHERE id=?", (annotation_id,)
        ).fetchone()
        if annotation is None:
            abort(404)
        if user["id"] != annotation["author_id"] and user["role"] != "guardian":
            abort(403)
        if not connection.execute(
            "SELECT 1 FROM annotation_replies WHERE annotation_id=?", (annotation_id,)
        ).fetchone():
            return {"error": "Dodaj odpowiedź przed publikacją."}, 409
        if action == "preview":
            return export_preview(connection, annotation, user)
        if action not in {"send", "check"}:
            abort(400)
        if proof and (proof["annotation_id"] != annotation_id or proof["actor_id"] != user["id"]):
            abort(403)
        row = connection.execute("SELECT * FROM annotation_publications WHERE annotation_id=?",
                                 (annotation_id,)).fetchone()
        if row and row["state"] == "published":
            return export_status(row)
        if publisher is None:
            return {"error": "GitHub App nie jest jeszcze podpięta."}, 503
        create = action == "send" and (row is None or row["state"] == "failed")
        if create:
            public_key = secrets.token_urlsafe(32)
            requested_at = int(time.time())
            connection.execute(
                "INSERT INTO annotation_publications (annotation_id,public_key,image,requested_at,state) "
                "SELECT id,?,image,?,'sending' FROM annotations WHERE id=? "
                "ON CONFLICT(annotation_id) DO UPDATE SET public_key=excluded.public_key,"
                "image=excluded.image,requested_at=excluded.requested_at,state='sending'",
                (public_key, requested_at, annotation_id),
            )
        elif row and row["state"] in {"sending", "checking"}:
            public_key, requested_at = row["public_key"], row["requested_at"]
        else:
            return export_status(row)

    marker = f"<!-- intersophia-publication:{public_key} -->"
    try:
        if create:
            image_url = current_app.config["PUBLIC_ORIGIN"].rstrip("/") + url_for("panel", publiczny_wycinek=public_key)
            body = f"{proof['body']}\n\n![Zatwierdzony wycinek]({image_url})\n\n{marker}"
            number = publisher.create(proof["title"], body)
        else:
            number = publisher.find(marker, requested_at)
        state = "published" if number else "checking"
    except GitHubRejected:
        number = None
        state = "failed" if create else "checking"
    except Exception:
        # The issue may have been accepted before the response was lost.
        number, state = None, "checking"
    with connection:
        connection.execute(
            "UPDATE annotation_publications SET state=?,issue_number=? WHERE annotation_id=? "
            "AND public_key=? AND state IN ('sending','checking')",
            (state, number, annotation_id, public_key),
        )
        row = connection.execute("SELECT state, issue_number FROM annotation_publications WHERE annotation_id=?",
                                 (annotation_id,)).fetchone()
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
    connection.execute("BEGIN IMMEDIATE" if writing else "BEGIN")
    with connection:
        actor = logged_in() if writing else user
        if actor is None:
            abort(401)
        annotation = connection.execute(
            "SELECT author_id FROM annotations WHERE id=?", (annotation_id,)
        ).fetchone()
        if annotation is None:
            abort(404)
        can_manage = actor["id"] == annotation["author_id"] or actor["role"] == "guardian"
        if writing:
            action = request.form.get("action")
            if action == "close":
                if not can_manage:
                    abort(403)
                connection.execute(
                    "INSERT INTO annotation_closures VALUES (?,?,?) ON CONFLICT(annotation_id) DO NOTHING",
                    (annotation_id, actor["id"], int(time.time())),
                )
            elif action == "reply":
                comment = request.form.get("comment", "").strip()
                draft = request.form.get("draft", "")
                if not 0 < len(comment) <= 3000 or not ANNOTATION_DRAFT.fullmatch(draft):
                    abort(400)
                identifiers = (annotation_id, actor["id"], draft)
                if not connection.execute(
                    "SELECT 1 FROM annotation_replies WHERE annotation_id=? AND author_id=? AND draft_key=?",
                    identifiers,
                ).fetchone():
                    if connection.execute(
                        "SELECT 1 FROM annotation_closures WHERE annotation_id=?", (annotation_id,)
                    ).fetchone():
                        return {"error": "Dyskusja jest zamknięta."}, 409
                    connection.execute(
                        "INSERT INTO annotation_replies (annotation_id,author_id,draft_key,comment,created_at) "
                        "VALUES (?,?,?,?,?)",
                        (*identifiers, comment, int(time.time())),
                    )
            else:
                abort(400)
        return discussion_state(connection, annotation_id, can_manage)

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
        connection.execute("BEGIN IMMEDIATE")
        with connection:
            actor = logged_in()
            if actor is None:
                abort(401)
            if view == "panel:access" and actor["role"] != "guardian":
                abort(403)
            connection.execute(
                "INSERT INTO annotations (author_id,draft_key,view,target,path,comment,image,created_at) "
                "VALUES (?,?,?,?,?,?,?,?) ON CONFLICT(author_id,draft_key) DO NOTHING",
                (actor["id"], draft, view, target, path, comment, image, int(time.time())),
            )
            annotation_id = connection.execute(
                "SELECT id FROM annotations WHERE author_id=? AND draft_key=?", (actor["id"], draft)
            ).fetchone()["id"]
        return {"id": annotation_id}, 201

    if "obraz" in request.args:
        image_id = request.args.get("obraz", type=int)
        if not image_id or not 0 < image_id <= 2**63 - 1:
            abort(404)
        row = connection.execute("SELECT image FROM annotations WHERE id=?", (image_id,)).fetchone()
        if row is None:
            abort(404)
        return Response(row["image"], mimetype="image/png")

    scope = request.args.get("zakres", "")
    if scope not in {"faq", *PANEL_ANNOTATION_TARGETS}:
        abort(400)
    entries = connection.execute(
        "SELECT a.id,a.view,a.target,a.path,a.comment,a.created_at,"
        "COALESCE(NULLIF(u.name,''),'Członek SKN') AS author,"
        "a.author_id=? AS mine FROM annotations a JOIN users u ON u.id=a.author_id "
        "WHERE (a.view IN (?, ?, ?) OR (?='faq' AND a.view LIKE 'faq:%')) "
        "AND (NOT ? OR a.author_id=?) "
        "AND NOT EXISTS (SELECT 1 FROM annotation_closures c WHERE c.annotation_id=a.id) "
        "ORDER BY a.id DESC",
        (user["id"], scope,
         "panel:invites" if scope == "panel:members" else None,
         "panel:access" if scope == "panel:members" and user["role"] == "guardian" else None,
         scope, request.args.get("filtr") == "moje", user["id"]),
    )
    return {"items": [dict(row) for row in entries]}
