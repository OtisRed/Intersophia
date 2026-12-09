"""Look up accounts and their current access state."""


def find_account(connection, key, value):
    match = {"id": "u.id", "google_sub": "u.google_sub", "email": "u.email"}[key]
    return connection.execute(
        "SELECT u.*, COALESCE(a.role, 'member') AS role, a.revoked_at "
        f"FROM users u LEFT JOIN user_access a ON a.user_id=u.id WHERE {match}=?",
        (value,),
    ).fetchone()
