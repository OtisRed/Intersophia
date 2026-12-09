"""Member topic submissions, voting, moderation and attachments."""
import secrets
import time
from io import BytesIO

from flask import abort, redirect, render_template, request, send_file, url_for

from backend.member_session import ROLE_LABELS, TOKEN, csrf_token, logged_in, require_csrf
from backend.topic_attachments import (
    TOPIC_FILE_LIMIT_MB, TOPIC_LINK_LIMIT, TOPIC_UPLOAD_LIMIT, parse_topic_attachments, save_topic_attachments,
)

TOPIC_MODERATORS = {"board", "guardian"}
TOPIC_TITLE_LIMIT = 120
TOPIC_DESCRIPTION_LIMIT = 1200


def topics_panel(connection, user):
    topics_url = url_for("panel", widok="tematy")
    published_url = url_for("panel", widok="tematy", stan="opublikowane")
    view_state = {"ukryte": "hidden", "opublikowane": "published"}.get(request.args.get("stan"), "active")
    return_url = {
        "active": topics_url,
        "hidden": url_for("panel", widok="tematy", stan="ukryte"),
        "published": published_url,
    }[view_state]
    moderator = user["role"] in TOPIC_MODERATORS

    def view(error=None, title="", description="", draft=None, editing=None, reading_url=""):
        topics = connection.execute(
            "SELECT t.id, t.author_id, t.title, t.description, author_access.revoked_at IS NULL AS author_active, "
            "COALESCE(NULLIF(u.name,''),'Członek SKN') AS author, "
            "COUNT(l.user_id) AS likes, COALESCE(MAX(l.user_id=?), 0) AS liked, "
            "reading.url AS reading_url, reading.filename AS reading_filename, photo.filename AS photo_filename "
            "FROM meeting_topics t JOIN users u ON u.id=t.author_id "
            "LEFT JOIN user_access author_access ON author_access.user_id=t.author_id "
            "LEFT JOIN meeting_topic_likes l ON l.topic_id=t.id "
            "LEFT JOIN meeting_topic_states s ON s.topic_id=t.id "
            "LEFT JOIN meeting_topic_publications p ON p.topic_id=t.id "
            "LEFT JOIN meeting_topic_attachments reading ON reading.topic_id=t.id AND reading.kind='reading' "
            "LEFT JOIN meeting_topic_attachments photo ON photo.topic_id=t.id AND photo.kind='photo' "
            "WHERE COALESCE(s.state, CASE WHEN p.topic_id IS NULL THEN 'active' ELSE 'published' END)=? "
            "AND (?!='hidden' OR ? OR t.author_id=?) "
            "GROUP BY t.id ORDER BY p.published_at DESC, likes DESC, t.id DESC",
            (user["id"], view_state, view_state, moderator, user["id"]),
        ).fetchall()
        return render_template("member.html", topics_view=True, user=user, role_labels=ROLE_LABELS,
                               csrf=csrf_token(), topics=topics, topic_error=error, topic_title=title,
                               topic_description=description, topic_draft=draft or secrets.token_urlsafe(32),
                               topic_editing=editing, topic_view_state=view_state, topic_moderator=moderator,
                               topics_url=topics_url, topics_return_url=return_url, topics_published_url=published_url,
                               topic_reading_url=reading_url, topic_link_limit=TOPIC_LINK_LIMIT,
                               topic_file_limit=TOPIC_FILE_LIMIT_MB,
                               topic_title_limit=TOPIC_TITLE_LIMIT,
                               topic_description_limit=TOPIC_DESCRIPTION_LIMIT), 400 if error else 200

    if request.method == "GET":
        if "zalacznik" in request.args:
            topic_id = request.args.get("temat", type=int)
            kind = request.args["zalacznik"]
            if kind not in {"reading", "photo"} or not topic_id or not 0 < topic_id <= 2**63 - 1:
                abort(404)
            attachment = connection.execute(
                "SELECT a.filename, a.media_type, a.content FROM meeting_topic_attachments a "
                "JOIN meeting_topics t ON t.id=a.topic_id LEFT JOIN meeting_topic_states s ON s.topic_id=t.id "
                "WHERE a.topic_id=? AND a.kind=? AND a.filename IS NOT NULL "
                "AND (s.state IS NULL OR (s.state='hidden' AND (? OR t.author_id=?)))",
                (topic_id, kind, moderator, user["id"]),
            ).fetchone()
            if attachment is None:
                abort(404)
            return send_file(BytesIO(attachment["content"]), mimetype=attachment["media_type"],
                             download_name=attachment["filename"], as_attachment=kind == "reading",
                             conditional=False)
        return view()

    request.max_content_length = TOPIC_UPLOAD_LIMIT
    require_csrf()
    action = request.form.get("action")
    if action not in {"create-topic", "edit-topic", "delete-topic", "hide-topic", "show-topic", "publish-topic",
                      "like-topic", "unlike-topic"}:
        abort(400)
    topic_id = request.form.get("topic_id", type=int)
    if action != "create-topic" and not (topic_id and 0 < topic_id <= 2**63 - 1):
        abort(400)
    title = request.form.get("title", "").strip()
    description = request.form.get("description", "").strip()

    def get_topic():
        topic = connection.execute(
            "SELECT t.author_id, s.state, p.topic_id IS NOT NULL AS published FROM meeting_topics t "
            "LEFT JOIN meeting_topic_states s ON s.topic_id=t.id "
            "LEFT JOIN meeting_topic_publications p ON p.topic_id=t.id WHERE t.id=?", (topic_id,),
        ).fetchone()
        if topic is None or topic["state"] == "deleted":
            abort(404)
        return topic

    draft = None
    if action == "create-topic":
        draft = request.form.get("draft", "")
        if not TOKEN.fullmatch(draft):
            abort(400)
    if action == "edit-topic":
        topic = get_topic()
        if topic["author_id"] != user["id"]:
            abort(403)
        if topic["published"]:
            abort(409, "Temat jest już opublikowany.")
    if action in {"create-topic", "edit-topic"}:
        try:
            if not 0 < len(title) <= TOPIC_TITLE_LIMIT or not 0 < len(description) <= TOPIC_DESCRIPTION_LIMIT:
                raise ValueError("Podaj tytuł i krótki opis w podanych limitach.")
            attachments = parse_topic_attachments(request.form, request.files)
        except ValueError as error:
            return view(str(error), title[:TOPIC_TITLE_LIMIT], description[:TOPIC_DESCRIPTION_LIMIT],
                        draft, editing=topic_id if action == "edit-topic" else None,
                        reading_url=request.form.get("reading_url", "").strip()[:TOPIC_LINK_LIMIT])

    connection.execute("BEGIN IMMEDIATE")
    with connection:
        actor = logged_in()
        if actor is None:
            return redirect(url_for("login"), code=303)
        if action == "create-topic":
            created = connection.execute(
                "INSERT INTO meeting_topics (author_id,draft_key,title,description,created_at) VALUES (?,?,?,?,?) "
                "ON CONFLICT(author_id,draft_key) DO NOTHING",
                (actor["id"], draft, title, description, int(time.time())),
            )
            if created.rowcount:
                save_topic_attachments(connection, created.lastrowid, attachments)
            return redirect(topics_url, code=303)
        topic = get_topic()
        owner = topic["author_id"] == actor["id"]
        can_moderate = actor["role"] in TOPIC_MODERATORS
        if action in {"edit-topic", "delete-topic"} and not owner:
            abort(403)
        if action in {"hide-topic", "show-topic", "publish-topic"} and not can_moderate:
            abort(403)
        if action == "publish-topic":
            if topic["state"] == "hidden":
                abort(409, "Przywróć temat przed oznaczeniem go jako opublikowany.")
            connection.execute(
                "INSERT INTO meeting_topic_publications (topic_id,published_by,published_at) VALUES (?,?,?) "
                "ON CONFLICT(topic_id) DO NOTHING", (topic_id, actor["id"], int(time.time())),
            )
            return redirect(published_url, code=303)
        if topic["published"]:
            abort(409, "Temat jest już opublikowany.")
        if action == "edit-topic":
            connection.execute("UPDATE meeting_topics SET title=?,description=? WHERE id=?",
                               (title, description, topic_id))
            save_topic_attachments(connection, topic_id, attachments)
        elif action in {"hide-topic", "delete-topic"}:
            state = "hidden" if action == "hide-topic" else "deleted"
            connection.execute(
                "INSERT INTO meeting_topic_states VALUES (?,?) "
                "ON CONFLICT(topic_id) DO UPDATE SET state=excluded.state", (topic_id, state),
            )
            if action == "delete-topic":
                connection.execute("DELETE FROM meeting_topic_attachments WHERE topic_id=?", (topic_id,))
        elif action == "show-topic":
            connection.execute("DELETE FROM meeting_topic_states WHERE topic_id=? AND state='hidden'",
                               (topic_id,))
        elif topic["state"] == "hidden":
            abort(404)
        elif action == "like-topic":
            connection.execute("INSERT INTO meeting_topic_likes VALUES (?,?) ON CONFLICT DO NOTHING",
                               (topic_id, actor["id"]))
        else:
            connection.execute("DELETE FROM meeting_topic_likes WHERE topic_id=? AND user_id=?",
                               (topic_id, actor["id"]))
    return redirect(return_url, code=303)
