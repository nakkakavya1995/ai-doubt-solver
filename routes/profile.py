from datetime import datetime
from flask import Blueprint, request, jsonify, render_template
from db import clean_doc, users_col

profile_bp = Blueprint("profile", __name__)

@profile_bp.route("/profile", methods=["GET"])
def page_profile():
    return render_template("profile.html")

@profile_bp.route("/api/profile/photo", methods=["POST"])
def update_profile_photo():
    data = request.get_json() or {}
    user_id = str(data.get("user_id") or "").strip()
    email = str(data.get("email") or "").strip().lower()
    photo_url = str(data.get("photo_url") or "")

    if len(photo_url) > 400000:
        return jsonify({"error": "Profile image is too large"}), 400

    query = None
    if user_id and email:
        query = {"$or": [{"id": user_id}, {"email": email}]}
    elif user_id:
        query = {"id": user_id}
    elif email:
        query = {"email": email}
    else:
        return jsonify({"error": "User identifier required"}), 400

    existing = users_col.find_one(query)
    if existing:
        users_col.update_one(
            {"id": existing["id"]},
            {"$set": {"photo_url": photo_url, "updated_at": datetime.utcnow().isoformat() + "Z"}}
        )
        updated = users_col.find_one({"id": existing["id"]})
        clean = clean_doc(updated)
        if isinstance(clean, dict):
            clean.pop("password", None)
        return jsonify({"user": clean, "photo_url": photo_url})

    return jsonify({"photo_url": photo_url})

@profile_bp.route("/api/profile/update", methods=["POST"])
def update_profile_details():
    data = request.get_json() or {}
    user_id = str(data.get("user_id") or "").strip()
    email = str(data.get("email") or "").strip().lower()
    name = str(data.get("name") or "").strip()
    extra = str(data.get("extra") or "").strip()

    if not name:
        return jsonify({"error": "Name cannot be empty"}), 400

    query = None
    if user_id and email:
        query = {"$or": [{"id": user_id}, {"email": email}]}
    elif user_id:
        query = {"id": user_id}
    elif email:
        query = {"email": email}
    else:
        return jsonify({"error": "User identifier required"}), 400

    existing = users_col.find_one(query)
    if existing:
        updates = {"name": name, "updated_at": datetime.utcnow().isoformat() + "Z"}
        role = existing.get("role", "student")
        if role == "teacher" and extra:
            updates["subject"] = extra
        elif role == "student" and extra:
            updates["grade"] = extra
        users_col.update_one({"id": existing["id"]}, {"$set": updates})
        updated = users_col.find_one({"id": existing["id"]})
        clean = clean_doc(updated)
        if isinstance(clean, dict):
            clean.pop("password", None)
        return jsonify({"user": clean})

    return jsonify({"name": name, "extra": extra})
