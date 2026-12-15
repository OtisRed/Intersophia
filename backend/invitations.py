"""Invitation policy shared by the member panel and the CLI."""
import hashlib
import re
import secrets
import time

from database import invitations as repository
from database.accounts import find_account
from database.database import transaction

GMAIL = re.compile(r"[a-z0-9][a-z0-9.]{0,62}[a-z0-9]@gmail\.com|[a-z0-9]@gmail\.com")
INVITES_PER_DAY = 10
INVITE_HOURS = 48
HISTORY_SECONDS = 7 * 86400
INVITATION_DIGEST = re.compile(r"[0-9a-f]{64}")


class InactiveMember(Exception):
    """The issuing member no longer has access."""


class InvitationLimitReached(Exception):
    """The issuing member has reached the rolling 24-hour limit."""


class InvitationNotReissuable(Exception):
    """The source is no longer eligible for a replacement invitation."""


def gmail(value):
    email = value.strip().lower() if isinstance(value, str) else ""
    return email if GMAIL.fullmatch(email) else None


def digest(token):
    return hashlib.sha256(token.encode("ascii")).hexdigest()


def can_manage_all(user):
    return user["role"] in {"board", "guardian"}


def find_active(connection, hashed):
    return repository.find_active(connection, hashed, int(time.time())) if hashed else None


def list_visible(connection, user, status):
    now = int(time.time())
    return repository.list_visible(connection, user["id"], can_manage_all(user), status, now, now - HISTORY_SECONDS)


def _active_member(connection, user_id):
    user = find_account(connection, "id", user_id)
    if user is None or user["revoked_at"] is not None:
        raise InactiveMember
    return user


def _issue(connection, email, hours, now):
    token = secrets.token_urlsafe(32)
    repository.insert(connection, digest(token), email, now + hours * 3600)
    return token


def _issue_for_member(connection, user_id, email, now):
    if repository.issued_since(connection, user_id, now - 86400) >= INVITES_PER_DAY:
        raise InvitationLimitReached
    token = _issue(connection, email, INVITE_HOURS, now)
    repository.record_issuer(connection, digest(token), user_id, now)
    return token


def issue_for_member(connection, user_id, email):
    with transaction(connection, write=True):
        _active_member(connection, user_id)
        now = int(time.time())
        repository.revoke_previous(connection, user_id, email, now)
        return _issue_for_member(connection, user_id, email, now)


def reissue_for_member(connection, user_id, hashed):
    with transaction(connection, write=True):
        actor = _active_member(connection, user_id)
        now = int(time.time())
        previous = repository.find_reissuable(
            connection, hashed, user_id, can_manage_all(actor), now, now - HISTORY_SECONDS,
        )
        if previous is None:
            raise InvitationNotReissuable
        email = previous["email"]
        token = _issue_for_member(connection, user_id, email, now)
        repository.mark_reissued(connection, hashed, now)
    return token, email


def purge_history(connection):
    with transaction(connection, write=True):
        return repository.purge_history(connection, int(time.time()) - HISTORY_SECONDS)


def issue_from_cli(connection, email, hours):
    with transaction(connection, write=True):
        return _issue(connection, email, hours, int(time.time()))


def revoke(connection, user_id, hashed):
    with transaction(connection, write=True):
        actor = _active_member(connection, user_id)
        return repository.revoke_active(connection, hashed, user_id, can_manage_all(actor), int(time.time()))
