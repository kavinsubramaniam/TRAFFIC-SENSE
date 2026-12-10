"""
MODULE: security.py

Purpose:
    Password hashing for staff accounts (bcrypt via passlib).

    Only hashes are stored. bcrypt is deliberately slow and salts every hash, so
    a leaked table cannot be reversed with precomputed lookups.

Responsibilities:
    - Return the bcrypt hash of a password (used by the seed script)
      (hash_password).
    - Check a typed password against a stored hash (verify_password).
"""

from passlib.context import CryptContext

# deprecated="auto": hashes made with an older scheme would be flagged for
# re-hashing if the scheme list ever changes.
pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")


def hash_password(password: str):
    """
    Purpose:
        Return the bcrypt hash of a password (used by the seed script).

    Inputs:
        password:
            The plain-text password.

    Process:
        1. Hash the password with bcrypt and a new random salt.

    Output:
        A hash string that includes its own random salt.
    """
    return pwd_context.hash(password)


def verify_password(plain_password, hashed_password):
    """
    Purpose:
        Check a typed password against a stored hash.

    Inputs:
        plain_password:
            The password typed at login.

        hashed_password:
            The stored bcrypt hash.

    Process:
        1. Re-hash the typed password with the salt stored in the hash and
           compare the results.

    Output:
        True when they match.
    """
    return pwd_context.verify(plain_password, hashed_password)


# A real bcrypt hash of a random value. When a login email doesn't exist we
# still verify against it, so a wrong email takes as long as a wrong password:
# otherwise the response time reveals which staff emails exist.
DUMMY_PASSWORD_HASH = pwd_context.hash("not-a-real-password-used-for-timing-only")
