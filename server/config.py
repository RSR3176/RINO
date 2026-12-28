import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent

DATABASE_URL = os.getenv(
    "DATABASE_URL", "postgresql+psycopg://localhost:5432/rino_git"
)

# --- Auth -------------------------------------------------------------
# Access token lifetime. Every authenticated call must arrive before this.
TOKEN_TTL_MINUTES = int(os.getenv("RINO_TOKEN_TTL_MINUTES", "60"))
# A session can be extended with /auth/refresh, but never past this limit
# (measured from the original login). After that the user must log in again.
SESSION_MAX_HOURS = int(os.getenv("RINO_SESSION_MAX_HOURS", "8"))

# --- CORS -------------------------------------------------------------
CORS_ORIGINS = [
    o.strip()
    for o in os.getenv("RINO_CORS_ORIGINS", "http://localhost:3000").split(",")
    if o.strip()
]

# --- GitHub -----------------------------------------------------------
GITHUB_API_URL = os.getenv("GITHUB_API_URL", "https://api.github.com")

# --- Repository scanner -----------------------------------------------
# Skip files larger than this (bytes). GitHub's contents API also caps at 1 MB;
# blob fetches can be larger, but RINO still bounds what it stores.
SCAN_MAX_FILE_BYTES = int(os.getenv("RINO_SCAN_MAX_FILE_BYTES", str(1_000_000)))
SCAN_BLOB_CONCURRENCY = int(os.getenv("RINO_SCAN_BLOB_CONCURRENCY", "5"))
SCAN_DB_BATCH_SIZE = int(os.getenv("RINO_SCAN_DB_BATCH_SIZE", "50"))

# --- Logging ----------------------------------------------------------
# Read by logging_config at configure time so tests can override the environment.
LOG_LEVEL = os.getenv("LOG_LEVEL", "INFO")
LOG_DIRECTORY = os.getenv("LOG_DIRECTORY", str(BASE_DIR / "logs"))
LOG_MAX_BYTES = os.getenv("LOG_MAX_BYTES", str(10 * 1024 * 1024))
LOG_BACKUP_COUNT = os.getenv("LOG_BACKUP_COUNT", "5")


def load_secret_key() -> bytes:
    """Fernet key used to encrypt stored GitHub tokens.

    Taken from RINO_SECRET_KEY, otherwise generated once into server/.secret_key
    (git-ignored). Losing the key means stored GitHub tokens must be re-entered.
    """
    from cryptography.fernet import Fernet

    env = os.getenv("RINO_SECRET_KEY")
    if env:
        return env.encode()
    path = BASE_DIR / ".secret_key"
    if path.exists():
        return path.read_bytes().strip()
    key = Fernet.generate_key()
    path.write_bytes(key)
    try:
        path.chmod(0o600)
    except OSError:
        pass
    return key
