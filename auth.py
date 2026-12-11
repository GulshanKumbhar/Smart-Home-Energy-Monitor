"""Authentication helpers: password rules, validation, safe redirects, CSRF."""
import re
import secrets
from urllib.parse import urlparse

from flask import session

USERNAME_RE = re.compile(r"^[A-Za-z0-9_]{3,30}$")


def validate_registration(name, username, password, confirm):
    """Return an error message, or None if the sign-up details are acceptable."""
    if not (2 <= len(name) <= 60):
        return "Enter your name (2-60 characters)."
    if not USERNAME_RE.match(username):
        return "Username must be 3-30 characters: letters, numbers or underscore."
    if len(password) < 8:
        return "Password must be at least 8 characters."
    if not (re.search(r"[A-Za-z]", password) and re.search(r"\d", password)):
        return "Password must contain at least one letter and one number."
    if password.lower() == username.lower():
        return "Password cannot be the same as your username."
    if password != confirm:
        return "The two passwords do not match."
    return None


def safe_next(target):
    """Only allow redirects to a path on this site (blocks open-redirect tricks)."""
    if not target:
        return None
    p = urlparse(target)
    if p.scheme or p.netloc or not target.startswith("/") or target.startswith("//") or "\\" in target:
        return None
    return target


def csrf_token():
    if "_csrf" not in session:
        session["_csrf"] = secrets.token_hex(16)
    return session["_csrf"]
