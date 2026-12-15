CREATE TABLE closed_accounts (
    user_id BIGINT PRIMARY KEY REFERENCES users(id),
    closed_at BIGINT NOT NULL
);
CREATE TABLE reviewed_account_annotations (
    annotation_id BIGINT PRIMARY KEY REFERENCES annotations(id)
);
