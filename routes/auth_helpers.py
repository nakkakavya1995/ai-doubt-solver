import base64
import hashlib
import hmac
import json
import time
from flask import current_app, jsonify, request, session
from db import clean_doc, users_col


def _b64_encode(raw_bytes):
    return base64.urlsafe_b64encode(raw_bytes).decode("ascii").rstrip("=")


def _b64_decode(raw_str):
    padding = "=" * ((4 - (len(raw_str) % 4)) % 4)
    return base64.urlsafe_b64decode(raw_str + padding)


def _signing_secret():
    secret = current_app.config.get("SECRET_KEY") or "academic-doubt-solver-key"
    return str(secret).encode("utf-8")


def issue_auth_token(user):
    uid = str(user.get("id") or "").strip()
    role = str(user.get("role") or "student").strip().lower()
    session["auth_user_id"] = uid
    session["auth_role"] = role
    payload = {"uid": uid, "role": role, "iat": int(time.time())}
    payload_b64 = _b64_encode(json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8"))
    sig = hmac.new(_signing_secret(), payload_b64.encode("ascii"), hashlib.sha256).digest()
    return f"tok.{payload_b64}.{_b64_encode(sig)}"


def verify_auth_token(token):
    if not token or not isinstance(token, str):
        return None
    parts = token.strip().split(".")
    if len(parts) != 3 or parts[0] != "tok":
        return None
    payload_b64, sig_b64 = parts[1], parts[2]
    try:
        expected_sig = hmac.new(_signing_secret(), payload_b64.encode("ascii"), hashlib.sha256).digest()
        provided_sig = _b64_decode(sig_b64)
        if not hmac.compare_digest(expected_sig, provided_sig):
            return None
        payload = json.loads(_b64_decode(payload_b64).decode("utf-8"))
        if not isinstance(payload, dict) or not payload.get("uid"):
            return None
        return payload
    except Exception:
        return None


def get_authenticated_user():
    auth_header = request.headers.get("Authorization", "").strip()
    user_id = None
    if auth_header:
        if not auth_header.lower().startswith("bearer "):
            return None
        token = auth_header[7:].strip()
        payload = verify_auth_token(token)
        if not payload:
            return None
        user_id = str(payload.get("uid") or "").strip()
    else:
        if request.headers.get("X-Client-Auth") == "none":
            return None
        session_uid = session.get("auth_user_id")
        if session_uid:
            user_id = str(session_uid).strip()

    if not user_id:
        return None

    user_doc = users_col.find_one({"id": user_id})
    if not user_doc:
        return None
    clean_user = clean_doc(user_doc)
    if isinstance(clean_user, dict):
        clean_user.pop("password", None)
    return clean_user


def require_authenticated_user():
    user = get_authenticated_user()
    if not user:
        return None, (jsonify({"error": "Authentication required"}), 401)
    return user, None


def require_admin_user():
    user, err = require_authenticated_user()
    if err:
        return None, err
    if str(user.get("role") or "").lower() != "admin":
        return None, (jsonify({"error": "Administrator access required"}), 403)
    return user, None
