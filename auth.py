"""Tiny password-on-cookie auth for the /admin area."""
from __future__ import annotations

import hmac
import os

from fastapi import Request
from itsdangerous import BadSignature, URLSafeSerializer

COOKIE_NAME = "salon_admin"
COOKIE_MAX_AGE = 60 * 60 * 24 * 7  # 7 days
SESSION_VALUE = "ok"


def _serializer() -> URLSafeSerializer:
    secret = os.environ.get("SESSION_SECRET")
    if not secret:
        raise RuntimeError("SESSION_SECRET is not set")
    return URLSafeSerializer(secret, salt="salon-admin")


def verify_password(submitted: str) -> bool:
    expected = os.environ.get("ADMIN_PASSWORD", "")
    if not expected:
        return False
    return hmac.compare_digest(submitted.encode(), expected.encode())


def make_cookie_value() -> str:
    return _serializer().dumps(SESSION_VALUE)


def is_authenticated(request: Request) -> bool:
    raw = request.cookies.get(COOKIE_NAME)
    if not raw:
        return False
    try:
        return _serializer().loads(raw) == SESSION_VALUE
    except BadSignature:
        return False
