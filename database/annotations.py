"""SQLite queries for annotations."""
from database.statuses import AnnotationPublicationState, PENDING_ANNOTATION_PUBLICATION_STATES


def list_replies(connection, annotation_id):
    return connection.execute(
        "SELECT r.id,r.comment,r.created_at,COALESCE(NULLIF(u.name,''),'Członek SKN') AS author "
        "FROM annotation_replies r JOIN users u ON u.id=r.author_id "
        "WHERE r.annotation_id=? ORDER BY r.id",
        (annotation_id,),
    ).fetchall()


def is_closed(connection, annotation_id):
    return connection.execute(
        "SELECT 1 FROM annotation_closures WHERE annotation_id=?",
        (annotation_id,),
    ).fetchone() is not None


def publication_status(connection, annotation_id):
    return connection.execute(
        "SELECT state, issue_number FROM annotation_publications WHERE annotation_id=?",
        (annotation_id,),
    ).fetchone()


def find_public_image(connection, public_key):
    return connection.execute(
        "SELECT image FROM annotation_publications WHERE public_key=? AND state=? AND length(image)>0",
        (public_key, AnnotationPublicationState.PUBLISHED),
    ).fetchone()


def list_export_replies(connection, annotation_id):
    return connection.execute(
        "SELECT id,comment FROM annotation_replies WHERE annotation_id=? ORDER BY id",
        (annotation_id,),
    ).fetchall()


def find_annotation(connection, annotation_id):
    return connection.execute(
        "SELECT id,author_id,path FROM annotations WHERE id=?",
        (annotation_id,),
    ).fetchone()


def has_replies(connection, annotation_id):
    return connection.execute(
        "SELECT 1 FROM annotation_replies WHERE annotation_id=?",
        (annotation_id,),
    ).fetchone() is not None


def find_publication(connection, annotation_id):
    return connection.execute(
        "SELECT * FROM annotation_publications WHERE annotation_id=?",
        (annotation_id,),
    ).fetchone()


def reserve_publication(connection, public_key, requested_at, annotation_id, image):
    connection.execute(
        "INSERT INTO annotation_publications (annotation_id,public_key,image,requested_at,state) "
        "VALUES (?,?,?,?,?) "
        "ON CONFLICT(annotation_id) DO UPDATE SET public_key=excluded.public_key,"
        "image=excluded.image,requested_at=excluded.requested_at,state=excluded.state "
        "WHERE annotation_publications.state=?",
        (annotation_id, public_key, image, requested_at, AnnotationPublicationState.SENDING,
         AnnotationPublicationState.FAILED),
    )


def finish_publication(connection, state, issue_number, annotation_id, public_key):
    connection.execute(
        "UPDATE annotation_publications SET state=?,issue_number=? WHERE annotation_id=? "
        "AND public_key=? AND state IN (?,?)",
        (state, issue_number, annotation_id, public_key, *PENDING_ANNOTATION_PUBLICATION_STATES),
    )


def find_author(connection, annotation_id):
    return connection.execute(
        "SELECT author_id FROM annotations WHERE id=?",
        (annotation_id,),
    ).fetchone()


def close_discussion(connection, annotation_id, actor_id, closed_at):
    connection.execute(
        "INSERT INTO annotation_closures (annotation_id, closed_by, closed_at) VALUES (?,?,?) "
        "ON CONFLICT(annotation_id) DO NOTHING",
        (annotation_id, actor_id, closed_at),
    )


def has_reply(connection, identifiers):
    return connection.execute(
        "SELECT 1 FROM annotation_replies WHERE annotation_id=? AND author_id=? AND draft_key=?",
        (*identifiers,),
    ).fetchone() is not None


def insert_reply(connection, identifiers, comment, created_at):
    connection.execute(
        "INSERT INTO annotation_replies (annotation_id,author_id,draft_key,comment,created_at) "
        "VALUES (?,?,?,?,?)",
        (*identifiers, comment, created_at),
    )


def insert_annotation(connection, actor_id, draft, view, target, path, comment, image, created_at):
    connection.execute(
        "INSERT INTO annotations (author_id,draft_key,view,target,path,comment,image,created_at) "
        "VALUES (?,?,?,?,?,?,?,?) ON CONFLICT(author_id,draft_key) DO NOTHING",
        (actor_id, draft, view, target, path, comment, image, created_at),
    )


def find_by_draft(connection, actor_id, draft):
    return connection.execute(
        "SELECT id FROM annotations WHERE author_id=? AND draft_key=?",
        (actor_id, draft),
    ).fetchone()


def find_image(connection, image_id):
    return connection.execute(
        "SELECT image FROM annotations WHERE id=?",
        (image_id,),
    ).fetchone()


def list_open(connection, viewer_id, scope, legacy_invites, legacy_access, only_mine):
    return connection.execute(
        "SELECT a.id,a.view,a.target,a.path,a.comment,a.created_at,"
        "COALESCE(NULLIF(u.name,''),'Członek SKN') AS author,"
        "a.author_id=? AS mine FROM annotations a JOIN users u ON u.id=a.author_id "
        "WHERE (a.view IN (?, ?, ?) OR (?='faq' AND a.view LIKE 'faq:%')) "
        "AND (NOT ? OR a.author_id=?) "
        "AND NOT EXISTS (SELECT 1 FROM annotation_closures c WHERE c.annotation_id=a.id) "
        "ORDER BY a.id DESC",
        (viewer_id, scope, legacy_invites, legacy_access, scope, only_mine, viewer_id),
    ).fetchall()
