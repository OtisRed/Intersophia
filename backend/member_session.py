"""Shared member authentication and form protection."""
import re
import secrets

from flask import abort, request, session

from database.accounts import find_account
from database.database import get_db

TOKEN = re.compile(r"[A-Za-z0-9_-]{43}")
ROLE_LABELS = {"member": "Członek SKN", "board": "Zarząd", "guardian": "Opiekun"}

def csrf_token():
    if "csrf" not in session:
        session["csrf"] = secrets.token_urlsafe(32)
    return session["csrf"]

def require_csrf():
    supplied = request.form.get("csrf", "").encode("utf-8")
    if not session.get("csrf") or not secrets.compare_digest(supplied, session["csrf"].encode("ascii")):
        abort(400)

def logged_in():
    user_id = session.get("user_id")
    if not user_id:
        return None
    user = find_account(get_db(), "id", user_id)
    if user is None or user["revoked_at"] is not None:
        session.clear()
        return None
    return user
