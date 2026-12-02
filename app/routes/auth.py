"""Auth routes: register, login, refresh, logout."""
import logging
import re

from flask import Blueprint, request

from app.middleware import auth as auth_mod
from app.middleware.rate_limit import limit
from app.models.user import User
from app.utils import responses

bp = Blueprint("auth", __name__)

MIN_PASSWORD_LEN = 8

# Pragmatic email shape check: one @, non-empty parts, no spaces. Full
# RFC compliance is the mail layer's job (ponytail: swap for email-validator
# if typo-domain bounces start mattering).
_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


@bp.route("/register", methods=["POST"])
@limit("auth")
def register():
    data = request.get_json(silent=True) or {}
    username = (data.get("username") or "").strip()
    email = (data.get("email") or "").strip().lower()
    password = data.get("password") or ""
    if not username or not email or not password:
        return responses.bad_request("username, email, and password are required")
    if not _EMAIL_RE.match(email):
        return responses.bad_request("Invalid email address")
    if len(password) < MIN_PASSWORD_LEN:
        return responses.bad_request("Password must be at least 8 characters")
    if User.get_by_email(email):
        return responses.conflict("Email already registered")
    if User.get_by_username(username):
        return responses.conflict("Username already taken")

    # Security: is_admin/is_verified/email_verified are NEVER accepted from
    # the client. Admins are promoted via scripts/seed_admin.py.
    try:
        user = User.create({
            "username": username,
            "email": email,
            "password": password,
            "phone": data.get("phone"),
            "full_name": data.get("full_name"),
            "address": data.get("address"),
            "city": data.get("city"),
            "postal_code": data.get("postal_code"),
            "province": data.get("province"),
            "is_admin": False,
            "is_verified": False,
            "email_verified": False,
        })
    except Exception as exc:
        # Duplicate-email/username race: the unique index rejected the insert
        # between our existence check and the write. Anything else (schema
        # drift, DB down) must be visible in logs — a blanket 409 masked a
        # broken live schema for days.
        logging.getLogger(__name__).warning("register insert failed: %s", exc)
        return responses.conflict("Email already registered or username taken")
    if user is None:
        return responses.server_error("Failed to create user")
    return responses.created(
        {"id": user["id"], "username": user["username"], "email": user["email"]},
        "Registration successful",
    )


@bp.route("/login", methods=["POST"])
@limit("auth")
def login():
    data = request.get_json(silent=True) or {}
    password = data.get("password") or ""
    if not password:
        return responses.bad_request("Password is required")

    user = None
    if data.get("email"):
        user = User.get_by_email(data["email"].strip().lower())
    elif data.get("username"):
        user = User.get_by_username(data["username"].strip())
    if not user or not User.check_password(user, password):
        return responses.unauthorized("Invalid credentials")

    token = auth_mod.make_token(user)
    refresh = auth_mod.generate_refresh_token()
    stored = User.store_refresh_token(user["id"], refresh)
    if not stored:
        return responses.server_error("Failed to create session")
    return responses.ok(
        {
            "access_token": token,
            "refresh_token": refresh,
            "user": {
                "id": user["id"],
                "username": user["username"],
                "email": user["email"],
                "is_admin": bool(user.get("is_admin")),
            },
        },
        "Login successful",
    )


@bp.route("/refresh", methods=["POST"])
@limit("auth")
def refresh():
    data = request.get_json(silent=True) or {}
    presented = data.get("refresh_token")
    if not presented:
        return responses.bad_request("refresh_token is required")
    result = User.rotate_refresh_token(presented)
    if not result:
        return responses.unauthorized("Invalid or expired refresh token")
    user, new_refresh = result
    return responses.ok(
        {
            "access_token": auth_mod.make_token(user),
            "refresh_token": new_refresh,
            "user": {
                "id": user["id"],
                "username": user["username"],
                "email": user["email"],
                "is_admin": bool(user.get("is_admin")),
            },
        },
        "Token refreshed",
    )


@bp.route("/logout", methods=["POST"])
@limit("auth")
def logout():
    data = request.get_json(silent=True) or {}
    presented = data.get("refresh_token")
    if presented:
        User.revoke_refresh_token(presented)
    return responses.ok(None, "Logged out")
