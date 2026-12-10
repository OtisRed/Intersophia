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


class InactiveMember(Exception):
    """The issuing member no longer has access."""


class InvitationLimitReached(Exception):
    """The issuing member has reached the rolling 24-hour limit."""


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
    return repository.list_visible(connection, user["id"], can_manage_all(user), status, int(time.time()))


def _active_member(connection, user_id):
    user = find_account(connection, "id", user_id)
    if user is None or user["revoked_at"] is not None:
        raise InactiveMember
    return user


def _issue(connection, email, hours, now):
    token = secrets.token_urlsafe(32)
    repository.insert(connection, digest(token), email, now + hours * 3600)
    return token


def issue_for_member(connection, user_id, email):
    with transaction(connection, write=True):
        _active_member(connection, user_id)
        now = int(time.time())
        if repository.issued_since(connection, user_id, now - 86400) >= INVITES_PER_DAY:
            raise InvitationLimitReached
        repository.revoke_previous(connection, user_id, email, now)
        token = _issue(connection, email, INVITE_HOURS, now)
        repository.record_issuer(connection, digest(token), user_id, now)
    return token


def issue_from_cli(connection, email, hours):
    with transaction(connection, write=True):
        return _issue(connection, email, hours, int(time.time()))


def revoke(connection, user_id, hashed):
    with transaction(connection, write=True):
        actor = _active_member(connection, user_id)
        return repository.revoke_active(connection, hashed, user_id, can_manage_all(actor), int(time.time()))
