"""Password hashing with Argon2id.

The hash string records the algorithm, its parameters and a random salt, so `verify_password`
needs nothing else, and hashes made with older parameters keep working.
"""

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError

# argon2-cffi's defaults follow the RFC 9106 recommendation for most servers.
_hasher = PasswordHasher()


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(*, password_hash: str, password: str) -> bool:
    """True if `password` matches. Never raises for a wrong password or a malformed hash."""
    try:
        return _hasher.verify(password_hash, password)
    except (VerificationError, InvalidHashError):
        return False


def needs_rehash(password_hash: str) -> bool:
    """True if the hash was made with other parameters than the current ones.

    Only call it after `verify_password` returned True: it raises on a malformed hash.
    """
    return _hasher.check_needs_rehash(password_hash)
