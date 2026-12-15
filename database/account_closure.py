"""Remove a verified closed account and preserve explicitly anonymised text."""
import base64
import re
import secrets

from database.accounts import save_access
from database.statuses import PENDING_ANNOTATION_PUBLICATION_STATES

ANONYMOUS_SUBJECT = "privacy-inert:anonymous"
INERT_PREFIX = "privacy-inert:"
ANONYMOUS_NAME = "Anonimowy uczestnik"
EMPTY_IMAGE = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jRZsAAAAASUVORK5CYII="
)
EMAIL = re.compile(r"[\w.+-]+@[\w.-]+\.[\w-]+")
INVITATIONS = (
    "SELECT i.digest FROM invitations i LEFT JOIN invitation_issuers issuer ON issuer.digest=i.digest "
    "WHERE i.email=? OR i.used_by=? OR issuer.user_id=?"
)


class ClosureError(ValueError):
    """The account closure requires operator attention."""


def status(connection, user_id):
    return connection.execute(
        "SELECT closed_at FROM closed_accounts WHERE user_id=?", (user_id,),
    ).fetchone()


def is_reviewed_annotation(connection, annotation_id):
    return connection.execute(
        "SELECT 1 FROM reviewed_account_annotations WHERE annotation_id=?", (annotation_id,),
    ).fetchone() is not None


def _related(connection, user_id, review):
    topics = {row["id"] for row in connection.execute(
        "SELECT id FROM meeting_topics WHERE author_id=?", (user_id,),
    )}
    threads = {row["id"] for row in connection.execute(
        "SELECT id FROM annotations WHERE author_id=? "
        "UNION SELECT annotation_id AS id FROM annotation_replies WHERE author_id=?",
        (user_id, user_id),
    )}
    return topics | review["topics"].keys(), threads | review["annotations"].keys()


def _validate_text(text, limit, identifiers):
    if not isinstance(text, str) or not 1 <= len(text.strip()) <= limit:
        raise ClosureError("Reviewed text is missing or exceeds its normal limit.")
    lowered = text.casefold()
    if EMAIL.search(text) or any(value and value in lowered for value in identifiers):
        raise ClosureError("Reviewed text still contains an email or an account identifier.")
    return text.strip()


def _validate_review(connection, threads, review, account):
    identifiers = [account[name].strip().casefold() for name in ("name", "email")]
    # Google subjects are long numeric identifiers. Short synthetic subjects are excluded from this text check.
    if len(account["google_sub"]) >= 8:
        identifiers.append(account["google_sub"].casefold())
    for topic_id, item in review["topics"].items():
        if connection.execute("SELECT id FROM meeting_topics WHERE id=?", (topic_id,)).fetchone() is None:
            raise ClosureError("A reviewed topic does not exist.")
        if item is not None:
            item["title"] = _validate_text(item["title"], 120, identifiers)
            item["description"] = _validate_text(item["description"], 1200, identifiers)
    for thread_id, item in review["annotations"].items():
        if connection.execute("SELECT id FROM annotations WHERE id=?", (thread_id,)).fetchone() is None:
            raise ClosureError("A reviewed annotation does not exist.")
        if item is not None:
            item["comment"] = _validate_text(item["comment"], 1200, identifiers)
            for reply_id, text in item["replies"].items():
                row = connection.execute(
                    "SELECT 1 FROM annotation_replies WHERE id=? AND annotation_id=?", (reply_id, thread_id),
                ).fetchone()
                if row is None:
                    raise ClosureError("A reviewed reply does not belong to its annotation.")
                item["replies"][reply_id] = _validate_text(text, 1200, identifiers)

    reported = set()
    for thread_id in threads:
        published = connection.execute(
            "SELECT state, issue_number FROM annotation_publications WHERE annotation_id=?", (thread_id,),
        ).fetchone()
        if published is None:
            continue
        if published["state"] in PENDING_ANNOTATION_PUBLICATION_STATES:
            raise ClosureError("Resolve the pending GitHub export before closing the account.")
        if published["issue_number"] is not None:
            reported.add(published["issue_number"])
    if reported != review["reviewed_public_issues"]:
        raise ClosureError("Review the matching GitHub issues first and confirm only these numbers: "
                           + ", ".join(map(str, sorted(reported))))
    return reported


def _anonymous_actor(connection, now):
    connection.execute(
        "INSERT INTO users(google_sub,email,name) VALUES (?,?,?) ON CONFLICT(google_sub) DO NOTHING",
        (ANONYMOUS_SUBJECT, "anonymous@invalid.example", ANONYMOUS_NAME),
    )
    actor_id = connection.execute("SELECT id FROM users WHERE google_sub=?", (ANONYMOUS_SUBJECT,)).fetchone()["id"]
    save_access(connection, actor_id, "member", now)
    connection.execute(
        "INSERT INTO closed_accounts(user_id,closed_at) VALUES (?,?) ON CONFLICT(user_id) DO NOTHING",
        (actor_id, now),
    )
    return actor_id


def _rewrite_topics(connection, topics, accepted, closed_id, anonymous_id):
    for topic_id in sorted(topics):
        item = accepted.get(topic_id)
        if item is None:
            connection.execute("DELETE FROM meeting_topics WHERE id=?", (topic_id,))
            continue
        connection.execute("DELETE FROM meeting_topic_attachments WHERE topic_id=?", (topic_id,))
        connection.execute(
            "UPDATE meeting_topics SET title=?,description=? WHERE id=?",
            (item["title"], item["description"], topic_id),
        )
        connection.execute("UPDATE meeting_topics SET author_id=?,draft_key=? WHERE id=? AND author_id=?",
                           (anonymous_id, secrets.token_urlsafe(32), topic_id, closed_id))


def _rewrite_annotations(connection, threads, accepted, closed_id, anonymous_id):
    for thread_id in sorted(threads):
        item = accepted.get(thread_id)
        connection.execute("DELETE FROM annotation_publications WHERE annotation_id=?", (thread_id,))
        if item is None:
            connection.execute("DELETE FROM annotation_replies WHERE annotation_id=?", (thread_id,))
            connection.execute("DELETE FROM annotation_closures WHERE annotation_id=?", (thread_id,))
            connection.execute("DELETE FROM reviewed_account_annotations WHERE annotation_id=?", (thread_id,))
            connection.execute("DELETE FROM annotations WHERE id=?", (thread_id,))
            continue
        connection.execute("UPDATE annotations SET comment=?,image=?,path='/' WHERE id=?",
                           (item["comment"], EMPTY_IMAGE, thread_id))
        connection.execute("UPDATE annotations SET author_id=?,draft_key=?,target='privacy-reviewed' "
                           "WHERE id=? AND author_id=?", (anonymous_id, secrets.token_urlsafe(32), thread_id, closed_id))
        connection.execute("INSERT INTO reviewed_account_annotations(annotation_id) VALUES (?) "
                           "ON CONFLICT(annotation_id) DO NOTHING", (thread_id,))
        replies = connection.execute(
            "SELECT id,author_id FROM annotation_replies WHERE annotation_id=?", (thread_id,),
        ).fetchall()
        for row in replies:
            text = item["replies"].get(row["id"])
            if text is None:
                connection.execute("DELETE FROM annotation_replies WHERE id=?", (row["id"],))
            elif row["author_id"] == closed_id:
                connection.execute("UPDATE annotation_replies SET author_id=?,draft_key=?,comment=? WHERE id=?",
                                   (anonymous_id, secrets.token_urlsafe(32), text, row["id"]))
            else:
                connection.execute("UPDATE annotation_replies SET comment=? WHERE id=?", (text, row["id"]))


def _forget_identity(connection, account, anonymous_id, now):
    user_id = account["id"]
    args = (account["email"], user_id, user_id)
    # Materialise these keys before deleting issuer rows used by the selector.
    digests = connection.execute(INVITATIONS, args).fetchall()
    for row in digests:
        digest = row["digest"]
        connection.execute("DELETE FROM invitation_issuers WHERE digest=?", (digest,))
        connection.execute("DELETE FROM invitation_revocations WHERE digest=?", (digest,))
        connection.execute("DELETE FROM invitations WHERE digest=?", (digest,))
    connection.execute("UPDATE invitation_revocations SET revoked_by=? WHERE revoked_by=?", (anonymous_id, user_id))
    connection.execute("UPDATE annotation_closures SET closed_by=? WHERE closed_by=?", (anonymous_id, user_id))
    connection.execute("UPDATE meeting_topic_publications SET published_by=? WHERE published_by=?", (anonymous_id, user_id))
    connection.execute("DELETE FROM meeting_topic_likes WHERE user_id=?", (user_id,))
    connection.execute("DELETE FROM member_profiles WHERE user_id=?", (user_id,))
    connection.execute("DELETE FROM welcome_acknowledgements WHERE user_id=?", (user_id,))
    connection.execute("DELETE FROM declarations WHERE user_id=?", (user_id,))
    save_access(connection, user_id, "member", now)
    connection.execute("INSERT INTO closed_accounts(user_id,closed_at) VALUES (?,?)", (user_id, now))

    # Keep the revoked ID reserved so an old signed session cannot point at a future account.
    token = secrets.token_hex(24)
    connection.execute("UPDATE users SET google_sub=?,email=?,name=? WHERE id=?",
                       (INERT_PREFIX + token, token + "@invalid.example", "", user_id))


def close(connection, account, review, now):
    user_id = account["id"]
    if status(connection, user_id):
        return {"already_closed": True}
    if account["role"] == "guardian":
        raise ClosureError("Transfer the guardian role before closing this account.")
    topics, threads = _related(connection, user_id, review)
    reported = _validate_review(connection, threads, review, account)
    anonymous_id = _anonymous_actor(connection, now)
    _rewrite_topics(connection, topics, review["topics"], user_id, anonymous_id)
    _rewrite_annotations(connection, threads, review["annotations"], user_id, anonymous_id)
    _forget_identity(connection, account, anonymous_id, now)
    return {"already_closed": False, "topics_reviewed_or_removed": len(topics),
            "threads_reviewed_or_removed": len(threads), "github_issues_reviewed": sorted(reported)}
