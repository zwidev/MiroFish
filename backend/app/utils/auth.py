"""
Shared-token authentication for API routes.

Destructive operations fail closed when MIROFISH_API_TOKEN is not configured.
When a token is configured, every /api route requires it.
"""

from __future__ import annotations

import hmac
import os
from typing import Optional, Tuple

from flask import Request, jsonify


def get_configured_token() -> Optional[str]:
    token = os.environ.get("MIROFISH_API_TOKEN", "")
    if token is None:
        return None
    token = token.strip()
    return token or None


def extract_request_token(request: Request) -> Optional[str]:
    header = request.headers.get("Authorization", "")
    if header.lower().startswith("bearer "):
        value = header[7:].strip()
        if value:
            return value
    api_key = request.headers.get("X-API-Token", "").strip()
    return api_key or None


def tokens_match(provided: str, expected: str) -> bool:
    return hmac.compare_digest(provided.encode("utf-8"), expected.encode("utf-8"))


def is_destructive_request(request: Request) -> bool:
    if request.method == "DELETE":
        return True
    if request.method != "POST":
        return False
    path = request.path or ""
    if path.endswith("/reset") and path.startswith("/api/graph/project/"):
        return True
    return path in {
        "/api/simulation/stop",
        "/api/simulation/close-env",
        "/api/simulation/start",
    }


def authorize_request(request: Request) -> Optional[Tuple[object, int]]:
    """
    Return a Flask (response, status) pair when the request must be rejected.
    Return None when the request may proceed.
    """
    if request.method == "OPTIONS":
        return None
    if not (request.path or "").startswith("/api/"):
        return None

    expected = get_configured_token()
    destructive = is_destructive_request(request)

    if not expected:
        if destructive:
            return jsonify({
                "success": False,
                "error": "MIROFISH_API_TOKEN is not configured; destructive API actions are disabled",
            }), 503
        return None

    provided = extract_request_token(request)
    if not provided or not tokens_match(provided, expected):
        return jsonify({
            "success": False,
            "error": "Authentication required",
        }), 401
    return None
