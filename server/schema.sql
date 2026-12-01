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

DROP TABLE IF EXISTS auth_tokens, github_accounts, repositories, users CASCADE;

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
