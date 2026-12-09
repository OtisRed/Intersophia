CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY,
    google_sub TEXT NOT NULL UNIQUE,
    email TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS member_profiles (
    user_id INTEGER PRIMARY KEY REFERENCES users(id),
    study TEXT NOT NULL DEFAULT '',
    interests TEXT NOT NULL DEFAULT '',
    bio TEXT NOT NULL DEFAULT '',
    photo BLOB
);
CREATE TABLE IF NOT EXISTS annotations (
    id INTEGER PRIMARY KEY,
    author_id INTEGER NOT NULL REFERENCES users(id),
    draft_key TEXT NOT NULL,
    view TEXT NOT NULL,
    target TEXT NOT NULL,
    path TEXT NOT NULL,
    comment TEXT NOT NULL,
    image BLOB NOT NULL,
    created_at INTEGER NOT NULL,
    UNIQUE(author_id, draft_key)
);
CREATE INDEX IF NOT EXISTS annotations_view ON annotations(view, id);
CREATE TABLE IF NOT EXISTS annotation_replies (
    id INTEGER PRIMARY KEY,
    annotation_id INTEGER NOT NULL REFERENCES annotations(id),
    author_id INTEGER NOT NULL REFERENCES users(id),
    draft_key TEXT NOT NULL,
    comment TEXT NOT NULL,
    created_at INTEGER NOT NULL,
    UNIQUE(annotation_id, author_id, draft_key)
);
CREATE INDEX IF NOT EXISTS annotation_reply_order ON annotation_replies(annotation_id, id);
CREATE TABLE IF NOT EXISTS annotation_closures (
    annotation_id INTEGER PRIMARY KEY REFERENCES annotations(id),
    closed_by INTEGER NOT NULL REFERENCES users(id),
    closed_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS annotation_publications (
    annotation_id INTEGER PRIMARY KEY REFERENCES annotations(id),
    public_key TEXT NOT NULL UNIQUE,
    image BLOB NOT NULL,
    requested_at INTEGER NOT NULL,
    state TEXT NOT NULL CHECK (state IN ('sending', 'checking', 'failed', 'published')),
    issue_number INTEGER
);
CREATE TABLE IF NOT EXISTS user_access (
    user_id INTEGER PRIMARY KEY REFERENCES users(id),
    role TEXT NOT NULL CHECK (role IN ('member', 'board', 'guardian')),
    revoked_at INTEGER
);
CREATE UNIQUE INDEX IF NOT EXISTS one_guardian ON user_access(role) WHERE role='guardian';
CREATE TABLE IF NOT EXISTS invitations (
    digest TEXT PRIMARY KEY,
    email TEXT NOT NULL,
    expires_at INTEGER NOT NULL,
    used_by INTEGER REFERENCES users(id)
);
CREATE TABLE IF NOT EXISTS invitation_issuers (
    digest TEXT PRIMARY KEY REFERENCES invitations(digest),
    user_id INTEGER NOT NULL REFERENCES users(id),
    created_at INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS invitation_issuer_time ON invitation_issuers(user_id, created_at);
CREATE TABLE IF NOT EXISTS invitation_revocations (
    digest TEXT PRIMARY KEY REFERENCES invitations(digest),
    revoked_by INTEGER NOT NULL REFERENCES users(id),
    revoked_at INTEGER NOT NULL
);
CREATE TRIGGER IF NOT EXISTS expire_revoked_invitation
AFTER INSERT ON invitation_revocations
BEGIN
    UPDATE invitations SET expires_at=MIN(expires_at, NEW.revoked_at) WHERE digest=NEW.digest;
END;
CREATE TABLE IF NOT EXISTS welcome_acknowledgements (
    user_id INTEGER PRIMARY KEY REFERENCES users(id)
);
CREATE TABLE IF NOT EXISTS meeting_topics (
    id INTEGER PRIMARY KEY,
    author_id INTEGER NOT NULL REFERENCES users(id),
    draft_key TEXT NOT NULL,
    title TEXT NOT NULL,
    description TEXT NOT NULL,
    created_at INTEGER NOT NULL,
    UNIQUE(author_id, draft_key)
);
CREATE TABLE IF NOT EXISTS meeting_topic_likes (
    topic_id INTEGER NOT NULL REFERENCES meeting_topics(id) ON DELETE CASCADE,
    user_id INTEGER NOT NULL REFERENCES users(id),
    PRIMARY KEY(topic_id, user_id)
);
CREATE TABLE IF NOT EXISTS meeting_topic_states (
    topic_id INTEGER PRIMARY KEY REFERENCES meeting_topics(id) ON DELETE CASCADE,
    state TEXT NOT NULL CHECK (state IN ('hidden', 'deleted'))
);
CREATE TABLE IF NOT EXISTS meeting_topic_publications (
    topic_id INTEGER PRIMARY KEY REFERENCES meeting_topics(id) ON DELETE CASCADE,
    published_by INTEGER NOT NULL REFERENCES users(id),
    published_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS meeting_topic_attachments (
    topic_id INTEGER NOT NULL REFERENCES meeting_topics(id) ON DELETE CASCADE,
    kind TEXT NOT NULL CHECK (kind IN ('reading', 'photo')),
    url TEXT,
    filename TEXT,
    media_type TEXT,
    content BLOB,
    PRIMARY KEY (topic_id, kind),
    CHECK ((kind='reading' AND url IS NOT NULL AND filename IS NULL AND media_type IS NULL AND content IS NULL)
           OR (url IS NULL AND filename IS NOT NULL AND media_type IS NOT NULL AND content IS NOT NULL))
);
CREATE TABLE IF NOT EXISTS declarations (
    user_id INTEGER PRIMARY KEY REFERENCES users(id),
    name TEXT NOT NULL,
    submitted_at INTEGER NOT NULL
);
