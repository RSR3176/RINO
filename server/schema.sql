-- Rino database schema (PostgreSQL).
-- Generated from server/database.py so the two cannot drift.
--
-- The app also creates missing tables on startup (init_db), but it never alters
-- existing ones. Your current dev database has the OLD `users` table (plaintext
-- `password` column), so reset it once before first run:
--
--   psql rino_git -f server/schema.sql
--
-- WARNING: the DROP lines below delete all existing Rino data.

DROP TABLE IF EXISTS issues, code_chunks, repository_scans, repository_files, auth_tokens, github_accounts, repositories, users CASCADE;

CREATE TABLE users (
	id SERIAL NOT NULL, 
	username VARCHAR(64) NOT NULL, 
	password_hash VARCHAR(255) NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	PRIMARY KEY (id)
);

CREATE UNIQUE INDEX ix_users_username ON users (username);

CREATE TABLE auth_tokens (
	id SERIAL NOT NULL, 
	user_id INTEGER NOT NULL, 
	token_hash VARCHAR(64) NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	expires_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	session_started_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	last_used_at TIMESTAMP WITH TIME ZONE, 
	revoked_at TIMESTAMP WITH TIME ZONE, 
	PRIMARY KEY (id), 
	FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE
);

CREATE UNIQUE INDEX ix_auth_tokens_token_hash ON auth_tokens (token_hash);

CREATE INDEX ix_auth_tokens_user_id ON auth_tokens (user_id);

CREATE TABLE github_accounts (
	id SERIAL NOT NULL, 
	user_id INTEGER NOT NULL, 
	github_login VARCHAR(64) NOT NULL, 
	github_user_id BIGINT, 
	token_encrypted TEXT, 
	connected_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	last_synced_at TIMESTAMP WITH TIME ZONE, 
	PRIMARY KEY (id), 
	UNIQUE (user_id), 
	FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE
);

CREATE TABLE repositories (
	id SERIAL NOT NULL, 
	user_id INTEGER NOT NULL, 
	github_id BIGINT, 
	name VARCHAR(255) NOT NULL, 
	full_name VARCHAR(512) NOT NULL, 
	url VARCHAR(1024) NOT NULL, 
	default_branch VARCHAR(255) NOT NULL, 
	description TEXT, 
	language VARCHAR(64), 
	is_private BOOLEAN NOT NULL, 
	is_archived BOOLEAN NOT NULL, 
	branch VARCHAR(255) NOT NULL, 
	status VARCHAR(16) NOT NULL, 
	source VARCHAR(16) NOT NULL, 
	readiness_state VARCHAR(16) NOT NULL, 
	readiness_report JSON, 
	readiness_checked_at TIMESTAMP WITH TIME ZONE, 
	created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_repo_user_fullname UNIQUE (user_id, full_name), 
	FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE
);

CREATE INDEX ix_repositories_user_id ON repositories (user_id);

CREATE TABLE repository_files (
    id SERIAL NOT NULL,

    repository_id INTEGER NOT NULL,

    file_name VARCHAR(255) NOT NULL,

    file_path TEXT NOT NULL,

    file_extension VARCHAR(20),

    language VARCHAR(64),

    file_size BIGINT,

    content TEXT,

    content_hash VARCHAR(64),

    commit_sha VARCHAR(64),

    last_indexed_at TIMESTAMP WITH TIME ZONE,

    created_at TIMESTAMP WITH TIME ZONE NOT NULL,

    updated_at TIMESTAMP WITH TIME ZONE NOT NULL,

    PRIMARY KEY (id),

    CONSTRAINT uq_repository_file_path
        UNIQUE (repository_id, file_path),

    FOREIGN KEY (repository_id)
        REFERENCES repositories (id)
        ON DELETE CASCADE
);

CREATE INDEX ix_repository_files_repository_id
ON repository_files (repository_id);

CREATE TABLE repository_scans (
    id SERIAL NOT NULL,

    repository_id INTEGER NOT NULL,

    status VARCHAR(32) NOT NULL,

    branch VARCHAR(255),

    commit_sha VARCHAR(64),

    started_at TIMESTAMP WITH TIME ZONE,

    completed_at TIMESTAMP WITH TIME ZONE,

    files_discovered INTEGER NOT NULL,

    files_eligible INTEGER NOT NULL,

    files_stored INTEGER NOT NULL,

    files_updated INTEGER NOT NULL,

    files_skipped INTEGER NOT NULL,

    files_failed INTEGER NOT NULL,

    files_deleted INTEGER NOT NULL,

    error_message TEXT,

    created_at TIMESTAMP WITH TIME ZONE NOT NULL,

    PRIMARY KEY (id),

    FOREIGN KEY (repository_id)
        REFERENCES repositories (id)
        ON DELETE CASCADE
);

CREATE INDEX ix_repository_scans_repository_id
ON repository_scans (repository_id);

CREATE EXTENSION IF NOT EXISTS vector;

CREATE TABLE code_chunks (
    id SERIAL NOT NULL,

    file_id INTEGER NOT NULL,

    chunk_index INTEGER NOT NULL,

    chunk_content TEXT NOT NULL,

    start_line INTEGER,

    end_line INTEGER,

    embedding VECTOR(1536),

    created_at TIMESTAMP WITH TIME ZONE NOT NULL,

    PRIMARY KEY (id),

    CONSTRAINT uq_file_chunk_index
        UNIQUE (file_id, chunk_index),

    FOREIGN KEY (file_id)
        REFERENCES repository_files (id)
        ON DELETE CASCADE
);

CREATE INDEX ix_code_chunks_file_id
ON code_chunks (file_id);

CREATE TABLE issues (
    id SERIAL NOT NULL,

    repository_id INTEGER NOT NULL,

    file_id INTEGER,

    issue_title VARCHAR(255) NOT NULL,

    issue_description TEXT NOT NULL,

    issue_type VARCHAR(100) NOT NULL,

    severity VARCHAR(20) NOT NULL,

    status VARCHAR(30) NOT NULL,

    line_number INTEGER,

    suggested_fix TEXT,

    detected_at TIMESTAMP WITH TIME ZONE NOT NULL,

    resolved_at TIMESTAMP WITH TIME ZONE,

    PRIMARY KEY (id),

    FOREIGN KEY (repository_id)
        REFERENCES repositories (id)
        ON DELETE CASCADE,

    FOREIGN KEY (file_id)
        REFERENCES repository_files (id)
        ON DELETE CASCADE,

    CONSTRAINT chk_issue_severity
        CHECK (severity IN (
            'LOW', 'MEDIUM', 'HIGH', 'CRITICAL'
        )),

    CONSTRAINT chk_issue_status
        CHECK (status IN (
            'OPEN', 'IN_PROGRESS', 'RESOLVED', 'IGNORED'
        ))
);

CREATE INDEX ix_issues_repository_id
ON issues (repository_id);

CREATE INDEX ix_issues_file_id
ON issues (file_id);

CREATE INDEX ix_issues_status
ON issues (status);