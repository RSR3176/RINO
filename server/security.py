"""Password hashing, access-token generation, and secret encryption."""
import base64
import hashlib
import hmac
import os
import secrets
from typing import Optional

from cryptography.fernet import Fernet, InvalidToken

import config

# ---- passwords (scrypt, stdlib only) ------------------------------------
_N, _R, _P = 2**14, 8, 1
[]

def hash_password(password: str) -> str:
    salt = os.urandom(16)
    dk = hashlib.scrypt(password.encode(), salt=salt, n=_N, r=_R, p=_P, dklen=32)
    return "scrypt${}${}${}${}${}".format(
        _N, _R, _P, base64.b64encode(salt).decode(), base64.b64encode(dk).decode()
    )


def verify_password(password: str, stored: str) -> bool:
    try:
        _, n, r, p, salt_b64, dk_b64 = stored.split("$")
        salt = base64.b64decode(salt_b64)
        expected = base64.b64decode(dk_b64)
        dk = hashlib.scrypt(
            password.encode(), salt=salt, n=int(n), r=int(r), p=int(p), dklen=len(expected)
        )
        return hmac.compare_digest(dk, expected)
    except (ValueError, TypeError):
        return False


# Used to burn the same CPU time when the username does not exist, so login
# timing does not reveal which usernames are registered.
DUMMY_HASH = hash_password("rino-dummy-password")

# ---- access tokens -------------------------------------------------------


def new_access_token() -> str:
    return "rino_" + secrets.token_urlsafe(32)


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


# ---- encryption of third-party secrets (GitHub PATs) ---------------------
_fernet: Optional[Fernet] = None


def _get_fernet() -> Fernet:
    global _fernet
    if _fernet is None:
        _fernet = Fernet(config.load_secret_key())
    return _fernet


def encrypt_secret(value: str) -> str:
    return _get_fernet().encrypt(value.encode()).decode()


def decrypt_secret(value: str) -> Optional[str]:
    try:
        return _get_fernet().decrypt(value.encode()).decode()
    except InvalidToken:
        return None
