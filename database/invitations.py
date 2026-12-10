"""SQLite queries for invitation lifecycle and visibility."""

from database.statuses import InvitationStatus

ISSUER_SCOPE = "(? OR issuer.user_id=?)"
ACTIVE_INVITATION = "i.used_by IS NULL AND i.expires_at>?"


def find_active(connection, digest, now):
    return connection.execute(
        f"SELECT i.* FROM invitations i WHERE i.digest=? AND {ACTIVE_INVITATION}",
        (digest, now),
    ).fetchone()


def insert(connection, digest, email, expires_at):
    connection.execute(
        "INSERT INTO invitations (digest, email, expires_at, used_by) VALUES (?, ?, ?, NULL)",
        (digest, email, expires_at),
    )


def mark_used(connection, digest, user_id):
    connection.execute("UPDATE invitations SET used_by=? WHERE digest=?", (user_id, digest))


def issued_since(connection, issuer_id, since):
    return connection.execute(
        "SELECT count(*) AS issued FROM invitation_issuers WHERE user_id=? AND created_at>?",
        (issuer_id, since),
    ).fetchone()["issued"]


def record_issuer(connection, digest, issuer_id, now):
    connection.execute(
        "INSERT INTO invitation_issuers (digest, user_id, created_at) VALUES (?, ?, ?)",
        (digest, issuer_id, now),
    )


def revoke_previous(connection, issuer_id, email, now):
    connection.execute(
        "INSERT INTO invitation_revocations (digest, revoked_by, revoked_at) "
        "SELECT i.digest, issuer.user_id, ? FROM invitations i "
        "JOIN invitation_issuers issuer ON issuer.digest=i.digest "
        f"WHERE issuer.user_id=? AND i.email=? AND {ACTIVE_INVITATION}",
        (now, issuer_id, email, now),
    )


def revoke_active(connection, digest, issuer_id, all_issuers, now):
    return connection.execute(
        "INSERT INTO invitation_revocations (digest, revoked_by, revoked_at) "
        "SELECT i.digest, ?, ? FROM invitations i "
        "LEFT JOIN invitation_issuers issuer ON issuer.digest=i.digest "
        f"WHERE {ISSUER_SCOPE} AND i.digest=? AND {ACTIVE_INVITATION}",
        (issuer_id, now, all_issuers, issuer_id, digest, now),
    ).rowcount != 0


def list_visible(connection, issuer_id, all_issuers, status, now):
    return connection.execute(
        "WITH scoped AS (SELECT i.digest, i.email, u.email AS issuer_email, "
        "COALESCE(issuer.created_at, i.expires_at) AS sort_time, "
        "CASE WHEN i.used_by IS NOT NULL THEN ? "
        "WHEN r.digest IS NOT NULL THEN ? "
        "WHEN i.expires_at<=? THEN ? ELSE ? END AS status "
        "FROM invitations i LEFT JOIN invitation_issuers issuer ON issuer.digest=i.digest "
        "LEFT JOIN users u ON u.id=issuer.user_id "
        "LEFT JOIN invitation_revocations r ON r.digest=i.digest "
        f"WHERE {ISSUER_SCOPE}) "
        "SELECT digest, email, issuer_email, status FROM scoped "
        "WHERE (?='all' OR status=?) ORDER BY sort_time DESC, digest",
        (InvitationStatus.USED, InvitationStatus.REVOKED, now, InvitationStatus.EXPIRED,
         InvitationStatus.ACTIVE, all_issuers, issuer_id, status, status),
    ).fetchall()
