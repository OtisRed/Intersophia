"""Queries for invitation lifecycle and visibility."""

from database.statuses import InvitationStatus

ISSUER_SCOPE = "(? OR issuer.user_id=?)"
ACTIVE_INVITATION = "i.used_by IS NULL AND i.expires_at>?"
HISTORY_END = "COALESCE(i.used_at, i.expires_at)"
CAN_REISSUE = (
    "i.used_by IS NULL AND i.expires_at<=? AND i.reissued_at IS NULL "
    "AND NOT EXISTS (SELECT 1 FROM users account WHERE account.email=i.email) "
    "AND NOT EXISTS (SELECT 1 FROM invitations active WHERE active.email=i.email "
    "AND active.used_by IS NULL AND active.expires_at>?)"
)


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


def mark_used(connection, digest, user_id, now):
    connection.execute("UPDATE invitations SET used_by=?, used_at=? WHERE digest=?", (user_id, now, digest))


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


def list_visible(connection, issuer_id, all_issuers, status, now, cutoff):
    return connection.execute(
        "WITH scoped AS (SELECT i.digest, i.email, u.email AS issuer_email, "
        "COALESCE(issuer.created_at, i.expires_at) AS sort_time, "
        f"({CAN_REISSUE}) AS can_reissue, "
        "CASE WHEN i.used_by IS NOT NULL THEN ? "
        "WHEN r.digest IS NOT NULL THEN ? "
        "WHEN i.expires_at<=? THEN ? ELSE ? END AS status "
        "FROM invitations i LEFT JOIN invitation_issuers issuer ON issuer.digest=i.digest "
        "LEFT JOIN users u ON u.id=issuer.user_id "
        "LEFT JOIN invitation_revocations r ON r.digest=i.digest "
        f"WHERE {ISSUER_SCOPE} AND {HISTORY_END}>?) "
        "SELECT digest, email, issuer_email, status, can_reissue FROM scoped "
        "WHERE (?='all' OR status=?) ORDER BY sort_time DESC, digest",
        (now, now, InvitationStatus.USED, InvitationStatus.REVOKED, now, InvitationStatus.EXPIRED,
         InvitationStatus.ACTIVE, all_issuers, issuer_id, cutoff, status, status),
    ).fetchall()

def find_reissuable(connection, digest, issuer_id, all_issuers, now, cutoff):
    return connection.execute(
        "SELECT i.email FROM invitations i "
        "LEFT JOIN invitation_issuers issuer ON issuer.digest=i.digest "
        f"WHERE i.digest=? AND {ISSUER_SCOPE} AND {HISTORY_END}>? AND {CAN_REISSUE}",
        (digest, all_issuers, issuer_id, cutoff, now, now),
    ).fetchone()


def mark_reissued(connection, digest, now):
    connection.execute("UPDATE invitations SET reissued_at=? WHERE digest=?", (now, digest))


def purge_history(connection, cutoff):
    # Both dependent tables reference invitations without cascading deletes.
    expired = f"SELECT i.digest FROM invitations i WHERE {HISTORY_END}<=?"
    connection.execute(f"DELETE FROM invitation_issuers WHERE digest IN ({expired})", (cutoff,))
    connection.execute(f"DELETE FROM invitation_revocations WHERE digest IN ({expired})", (cutoff,))
    return connection.execute(f"DELETE FROM invitations WHERE digest IN ({expired})", (cutoff,)).rowcount
