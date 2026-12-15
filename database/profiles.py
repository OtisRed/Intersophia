"""Database queries for profiles."""
import sqlite3


def list_members(connection, removed):
    name_order = ("u.name COLLATE NOCASE" if isinstance(connection, sqlite3.Connection)
                  else 'LOWER(u.name COLLATE "C")')
    return connection.execute(
        "SELECT u.id, u.name, COALESCE(a.role, 'member') AS role, "
        "p.study, p.photo IS NOT NULL AS has_photo, "
        "CASE WHEN a.revoked_at IS NOT NULL THEN u.email END AS removed_email "
        "FROM users u LEFT JOIN user_access a ON a.user_id=u.id "
        "LEFT JOIN member_profiles p ON p.user_id=u.id "
        "WHERE (a.revoked_at IS NOT NULL)=? "
        "AND NOT EXISTS (SELECT 1 FROM closed_accounts c WHERE c.user_id=u.id) "
        f"ORDER BY NULLIF(TRIM(u.name),'') IS NULL, {name_order}, u.id",
        (removed,),
    ).fetchall()


def find_profile(connection, member_id):
    return connection.execute(
        "SELECT u.id, u.name, u.email, COALESCE(a.role, 'member') AS role, "
        "COALESCE(p.study,'') AS study, COALESCE(p.interests,'') AS interests, COALESCE(p.bio,'') AS bio, "
        "p.photo IS NOT NULL AS has_photo FROM users u LEFT JOIN user_access a ON a.user_id=u.id "
        "LEFT JOIN member_profiles p ON p.user_id=u.id WHERE u.id=? AND a.revoked_at IS NULL",
        (member_id,),
    ).fetchone()


def find_photo(connection, member_id):
    return connection.execute(
        "SELECT p.photo FROM member_profiles p LEFT JOIN user_access a ON a.user_id=p.user_id "
        "WHERE p.user_id=? AND a.revoked_at IS NULL AND p.photo IS NOT NULL",
        (member_id,),
    ).fetchone()


def save_name(connection, name, member_id):
    connection.execute(
        "UPDATE users SET name=? WHERE id=?",
        (name, member_id),
    )


def save_profile(connection, member_id, study, interests, bio, photo, replace_photo):
    connection.execute(
        "INSERT INTO member_profiles(user_id,study,interests,bio,photo) VALUES (?,?,?,?,?) "
        "ON CONFLICT(user_id) DO UPDATE SET study=excluded.study, interests=excluded.interests, "
        "bio=excluded.bio, photo=CASE WHEN ? THEN excluded.photo ELSE member_profiles.photo END",
        (member_id, study, interests, bio, photo, replace_photo),
    )
