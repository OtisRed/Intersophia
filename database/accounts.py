"""Look up accounts and their current access state."""


def find_account(connection, key, value):
    match = {"id": "u.id", "google_sub": "u.google_sub", "email": "u.email"}[key]
    return connection.execute(
        "SELECT u.*, COALESCE(a.role, 'member') AS role, a.revoked_at "
        f"FROM users u LEFT JOIN user_access a ON a.user_id=u.id WHERE {match}=?",
        (value,),
    ).fetchone()


def email_exists(connection, email):
    return connection.execute(
        "SELECT 1 FROM users WHERE email=?",
        (email,),
    ).fetchone() is not None


def create_user(connection, subject, email, name):
    return connection.execute(
        "INSERT INTO users(google_sub,email,name) VALUES (?,?,?) RETURNING id",
        (subject, email, name),
    ).fetchone()["id"]


def save_access(connection, user_id, role, revoked_at):
    connection.execute(
        "INSERT INTO user_access (user_id, role, revoked_at) VALUES (?, ?, ?) "
        "ON CONFLICT(user_id) DO UPDATE SET role=excluded.role, revoked_at=excluded.revoked_at",
        (user_id, role, revoked_at),
    )


def welcome_acknowledged(connection, user_id):
    return connection.execute(
        "SELECT 1 FROM welcome_acknowledgements WHERE user_id=?",
        (user_id,),
    ).fetchone() is not None


def acknowledge_welcome(connection, user_id):
    connection.execute(
        "INSERT INTO welcome_acknowledgements (user_id) VALUES (?) ON CONFLICT DO NOTHING",
        (user_id,),
    )


def list_privacy_administrators(connection):
    rows = connection.execute(
        "SELECT TRIM(u.name) AS name FROM users u "
        "JOIN user_access a ON a.user_id=u.id "
        "WHERE a.revoked_at IS NULL AND a.role IN ('board', 'guardian') "
        "AND TRIM(u.name) <> '' "
        "ORDER BY LOWER(TRIM(u.name)), u.id",
    ).fetchall()
    return [row["name"] for row in rows]


def guardian_exists(connection):
    return connection.execute(
        "SELECT 1 FROM user_access WHERE role='guardian'",
    ).fetchone() is not None


def assign_guardian(connection, user_id):
    connection.execute(
        "INSERT INTO user_access (user_id, role) VALUES (?, 'guardian') "
        "ON CONFLICT(user_id) DO UPDATE SET role='guardian'",
        (user_id,),
    )
