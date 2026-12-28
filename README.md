# RINO

FastAPI backend, React client, PostgreSQL. Connects a user's GitHub account, lists their repos, and checks whether each one is ready for Rino to work on.

Docs: `docs/API.md` (schema and endpoints) and `docs/AUTH_STUDY.md` (auth design and options).

## Run it

**1. Database (once).** The auth rewrite replaced the `users` table, so reset the dev database. This deletes existing Rino data.

```bash
psql rino_git -f server/schema.sql
```

**2. Backend**

```bash
cd server
python -m venv venv && source venv/bin/activate
pip install -r requirements.txt
uvicorn main:app --reload          # http://localhost:8000/docs
```

Settings are env vars; see `server/.env.example` (token lifetime, session cap, CORS origin, DB URL, logging).

Backend logs are JSON on stderr and in `server/logs/rino.log`. Configure them with `LOG_LEVEL`, `LOG_DIRECTORY`, `LOG_MAX_BYTES`, and `LOG_BACKUP_COUNT`. Each HTTP response includes `X-Request-ID`.

**3. Client**

```bash
cd client
npm install
npm start                          # http://localhost:3000
```

Set `REACT_APP_API_URL` if the API is not on `localhost:8000`.

## Use it

1. Sign up, then log in.
2. Paste a GitHub personal access token (private repos) or just a username (public only) and connect.
3. Click **Check** on a repo, or **Check unchecked** for all of them.
4. Add, edit, or remove repos from the list. Removing a repo only removes it from Rino.
5. Scan a connected repo with `POST /repos/{id}/scan`, then poll `GET /repos/{id}/scan/status`.

## Tests

```bash
cd server && pytest -q            # GitHub is mocked, uses in-memory SQLite
cd client && CI=true npm test
```
