"""SQLite queries for topics."""
from database.statuses import TopicStatus


def list_topics(connection, viewer_id, state, moderator):
    return connection.execute(
        "SELECT t.id, t.author_id, t.title, t.description, author_access.revoked_at IS NULL AS author_active, "
        "COALESCE(NULLIF(u.name,''),'Członek SKN') AS author, "
        "COUNT(l.user_id) AS likes, MAX(CASE WHEN l.user_id=? THEN 1 ELSE 0 END) AS liked, "
        "reading.url AS reading_url, reading.filename AS reading_filename, photo.filename AS photo_filename "
        "FROM meeting_topics t JOIN users u ON u.id=t.author_id "
        "LEFT JOIN user_access author_access ON author_access.user_id=t.author_id "
        "LEFT JOIN meeting_topic_likes l ON l.topic_id=t.id "
        "LEFT JOIN meeting_topic_states s ON s.topic_id=t.id "
        "LEFT JOIN meeting_topic_publications p ON p.topic_id=t.id "
        "LEFT JOIN meeting_topic_attachments reading ON reading.topic_id=t.id AND reading.kind='reading' "
        "LEFT JOIN meeting_topic_attachments photo ON photo.topic_id=t.id AND photo.kind='photo' "
        "WHERE COALESCE(s.state, CASE WHEN p.topic_id IS NULL THEN ? ELSE ? END)=? "
        "AND (?!=? OR ? OR t.author_id=?) "
        "GROUP BY t.id, u.name, author_access.revoked_at, reading.url, reading.filename, "
        "photo.filename, p.published_at ORDER BY p.published_at DESC NULLS LAST, likes DESC, t.id DESC",
        (viewer_id, TopicStatus.ACTIVE, TopicStatus.PUBLISHED, state,
         state, TopicStatus.HIDDEN, moderator, viewer_id),
    ).fetchall()


def find_attachment(connection, topic_id, kind, moderator, viewer_id):
    return connection.execute(
        "SELECT a.filename, a.media_type, a.content FROM meeting_topic_attachments a "
        "JOIN meeting_topics t ON t.id=a.topic_id LEFT JOIN meeting_topic_states s ON s.topic_id=t.id "
        "WHERE a.topic_id=? AND a.kind=? AND a.filename IS NOT NULL "
        "AND (s.state IS NULL OR (s.state=? AND (? OR t.author_id=?)))",
        (topic_id, kind, TopicStatus.HIDDEN, moderator, viewer_id),
    ).fetchone()


def find_topic(connection, topic_id):
    return connection.execute(
        "SELECT t.author_id, s.state, p.topic_id IS NOT NULL AS published FROM meeting_topics t "
        "LEFT JOIN meeting_topic_states s ON s.topic_id=t.id "
        "LEFT JOIN meeting_topic_publications p ON p.topic_id=t.id WHERE t.id=?",
        (topic_id,),
    ).fetchone()


def create_topic(connection, author_id, draft, title, description, created_at):
    row = connection.execute(
        "INSERT INTO meeting_topics (author_id,draft_key,title,description,created_at) VALUES (?,?,?,?,?) "
        "ON CONFLICT(author_id,draft_key) DO NOTHING RETURNING id",
        (author_id, draft, title, description, created_at),
    ).fetchone()
    return row["id"] if row is not None else None


def publish_topic(connection, topic_id, actor_id, published_at):
    connection.execute(
        "INSERT INTO meeting_topic_publications (topic_id,published_by,published_at) VALUES (?,?,?) "
        "ON CONFLICT(topic_id) DO NOTHING",
        (topic_id, actor_id, published_at),
    )


def edit_topic(connection, title, description, topic_id):
    connection.execute(
        "UPDATE meeting_topics SET title=?,description=? WHERE id=?",
        (title, description, topic_id),
    )


def _save_visibility(connection, topic_id, state):
    connection.execute(
        "INSERT INTO meeting_topic_states (topic_id, state) VALUES (?,?) "
        "ON CONFLICT(topic_id) DO UPDATE SET state=excluded.state",
        (topic_id, state),
    )


def hide_topic(connection, topic_id):
    _save_visibility(connection, topic_id, TopicStatus.HIDDEN)


def delete_topic(connection, topic_id):
    _save_visibility(connection, topic_id, TopicStatus.DELETED)
    connection.execute(
        "DELETE FROM meeting_topic_attachments WHERE topic_id=?",
        (topic_id,),
    )


def restore_topic(connection, topic_id):
    connection.execute(
        "DELETE FROM meeting_topic_states WHERE topic_id=? AND state=?",
        (topic_id, TopicStatus.HIDDEN),
    )


def like_topic(connection, topic_id, actor_id):
    connection.execute(
        "INSERT INTO meeting_topic_likes VALUES (?,?) ON CONFLICT DO NOTHING",
        (topic_id, actor_id),
    )


def unlike_topic(connection, topic_id, actor_id):
    connection.execute(
        "DELETE FROM meeting_topic_likes WHERE topic_id=? AND user_id=?",
        (topic_id, actor_id),
    )



def save_topic_attachments(connection, topic_id, changes):
    for kind, attachment in changes.items():
        if attachment is None:
            connection.execute("DELETE FROM meeting_topic_attachments WHERE topic_id=? AND kind=?",
                               (topic_id, kind))
        else:
            connection.execute(
                "INSERT INTO meeting_topic_attachments (topic_id,kind,url,filename,media_type,content) "
                "VALUES (?,?,?,?,?,?) ON CONFLICT(topic_id,kind) DO UPDATE SET "
                "url=excluded.url, filename=excluded.filename, media_type=excluded.media_type, content=excluded.content",
                (topic_id, kind, *attachment),
            )
