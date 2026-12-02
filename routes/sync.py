import uuid
from datetime import datetime
from flask import Blueprint, request, jsonify
from db import clean_doc, users_col, doubts_col, quizzes_col
from routes.auth import stable_user_id_for_email
from routes.auth_helpers import issue_auth_token
from routes.chat import chat_col, compute_conversation_status, normalize_resolution_status

sync_bp = Blueprint("sync", __name__)

def _merge_follow_ups(existing_list, incoming_list):
    merged_map = {}
    order = []
    priority = {"pending": 1, "resolved": 2, "unresolved": 3}
    for item in (existing_list or []) + (incoming_list or []):
        if not isinstance(item, dict):
            continue
        fid = str(item.get("id") or f"{item.get('sender', '')}-{item.get('timestamp', '')}-{item.get('text', '')[:20]}")
        if fid not in merged_map:
            merged_map[fid] = dict(item)
            order.append(fid)
        else:
            prev = merged_map[fid]
            prev_status = normalize_resolution_status(prev.get("resolution_status"))
            new_status = normalize_resolution_status(item.get("resolution_status"))
            if priority.get(new_status, 1) > priority.get(prev_status, 1):
                updated = dict(prev)
                updated["resolution_status"] = new_status
                if item.get("resolved_at"):
                    updated["resolved_at"] = item["resolved_at"]
                merged_map[fid] = updated
    merged = [merged_map[fid] for fid in order]
    merged.sort(key=lambda m: str(m.get("timestamp") or ""))
    return merged

def _merge_saved_chats(existing_sessions, incoming_sessions):
    merged_map = {}
    for s in (existing_sessions or []) + (incoming_sessions or []):
        if not isinstance(s, dict) or not s.get("id"):
            continue
        sid = str(s["id"])
        prev = merged_map.get(sid)
        if not prev:
            item = dict(s)
            item["chat_id"] = sid
            item["status"] = compute_conversation_status(item.get("messages"))
            merged_map[sid] = item
        else:
            combined_msgs = _merge_follow_ups(prev.get("messages"), s.get("messages"))
            prev_ts = str(prev.get("updated_at") or "")
            new_ts = str(s.get("updated_at") or "")
            merged_map[sid] = {
                "id": sid,
                "chat_id": sid,
                "student_id": prev.get("student_id") or s.get("student_id") or "",
                "student_name": prev.get("student_name") or s.get("student_name") or "",
                "title": s.get("title") or prev.get("title") or "Study Conversation",
                "messages": combined_msgs,
                "status": compute_conversation_status(combined_msgs),
                "created_at": prev.get("created_at") or s.get("created_at") or "",
                "updated_at": new_ts if new_ts > prev_ts else prev_ts,
                "last_activity": s.get("last_activity") or prev.get("last_activity") or (new_ts if new_ts > prev_ts else prev_ts)
            }
    result = list(merged_map.values())
    result.sort(key=lambda x: str(x.get("updated_at") or ""), reverse=True)
    return result

def _merge_user_records(canonical_uid, user_id, doubts, quizzes, chat_messages, saved_chats=None, active_chat_id=None):
    for d in (doubts or []):
        if not isinstance(d, dict) or not d.get("id"):
            continue
        owner = d.get("user_id")
        if owner not in (None, "", user_id, canonical_uid):
            continue
        d_copy = dict(d)
        d_copy["user_id"] = canonical_uid
        d_copy.pop("_id", None)
        existing = doubts_col.find_one({"id": d_copy["id"]})
        if not existing:
            doubts_col.insert_one(d_copy)
        else:
            updates = {}
            merged_fups = _merge_follow_ups(existing.get("follow_ups"), d_copy.get("follow_ups"))
            if len(merged_fups) > len(existing.get("follow_ups") or []):
                updates["follow_ups"] = merged_fups
            if d_copy.get("bookmarked") and not existing.get("bookmarked"):
                updates["bookmarked"] = True
            if d_copy.get("feedback") and not existing.get("feedback"):
                updates["feedback"] = d_copy.get("feedback")
            if updates:
                doubts_col.update_one({"id": existing["id"]}, {"$set": updates})

    for q in (quizzes or []):
        if not isinstance(q, dict) or not q.get("id"):
            continue
        owner = q.get("user_id")
        if owner not in (None, "", user_id, canonical_uid):
            continue
        q_copy = dict(q)
        q_copy["user_id"] = canonical_uid
        q_copy.pop("_id", None)
        existing = quizzes_col.find_one({"id": q_copy["id"]})
        if not existing:
            quizzes_col.insert_one(q_copy)
        elif existing.get("status") != "Completed" and q_copy.get("status") == "Completed":
            quizzes_col.update_one(
                {"id": existing["id"]},
                {
                    "$set": {
                        "status": "Completed",
                        "score": q_copy.get("score"),
                        "user_answers": q_copy.get("user_answers") or {},
                        "completed_at": q_copy.get("completed_at") or datetime.utcnow().isoformat() + "Z"
                    }
                }
            )

    if chat_messages or saved_chats:
        chat_doc = chat_col.find_one({"user_id": canonical_uid})
        existing_msgs = chat_doc.get("messages", []) if chat_doc else []
        existing_saved = chat_doc.get("saved_chats", []) if chat_doc else []
        merged_msgs = _merge_follow_ups(existing_msgs, chat_messages)
        merged_saved = _merge_saved_chats(existing_saved, saved_chats)
        resolved_active_id = (chat_doc.get("active_chat_id") if chat_doc else None) or active_chat_id
        if len(merged_msgs) > len(existing_msgs) or len(merged_saved) > len(existing_saved):
            now_ts = datetime.utcnow().isoformat() + "Z"
            if chat_doc:
                chat_col.update_one(
                    {"user_id": canonical_uid},
                    {"$set": {
                        "messages": merged_msgs,
                        "saved_chats": merged_saved,
                        "active_chat_id": resolved_active_id or f"s-{uuid.uuid4().hex[:8]}",
                        "updated_at": now_ts
                    }}
                )
            else:
                first_ts = merged_msgs[0].get("timestamp", now_ts) if merged_msgs else now_ts
                chat_col.insert_one({
                    "id": f"chat-{canonical_uid}",
                    "user_id": canonical_uid,
                    "active_chat_id": resolved_active_id or f"s-{uuid.uuid4().hex[:8]}",
                    "messages": merged_msgs,
                    "saved_chats": merged_saved,
                    "created_at": first_ts,
                    "updated_at": now_ts
                })

@sync_bp.route("/api/user-data/sync", methods=["POST"])
def sync_user_data():
    data = request.get_json() or {}
    raw_user = data.get("user") if isinstance(data.get("user"), dict) else {}
    email = str(data.get("email") or raw_user.get("email") or "").strip().lower()
    user_id = str(data.get("user_id") or raw_user.get("id") or "").strip()

    db_user = None
    if email:
        db_user = users_col.find_one({"email": email})
    if not db_user and user_id:
        db_user = users_col.find_one({"id": user_id})

    if db_user:
        canonical_uid = db_user["id"]
        incoming_photo = raw_user.get("photo_url", "")
        if isinstance(incoming_photo, str) and incoming_photo.startswith("data:image/") and not db_user.get("photo_url"):
            users_col.update_one({"id": canonical_uid}, {"$set": {"photo_url": incoming_photo}})
            db_user["photo_url"] = incoming_photo
    else:
        canonical_uid = user_id or (stable_user_id_for_email(email) if email else "u-student-1")
        if raw_user and email and canonical_uid not in ("u-student-1", "u-teacher-1", "u-admin-1"):
            restored_user = {
                "id": canonical_uid,
                "name": raw_user.get("name") or email.split("@")[0],
                "email": email,
                "role": raw_user.get("role") if raw_user.get("role") in ("student", "teacher", "admin") else "student",
                "photo_url": raw_user.get("photo_url", ""),
                "firebase_uid": raw_user.get("firebase_uid", ""),
                "auth_provider": raw_user.get("auth_provider", "google" if raw_user.get("firebase_uid") else "local"),
                "subject": raw_user.get("subject"),
                "grade": raw_user.get("grade") or "General",
                "created_at": raw_user.get("created_at") or datetime.utcnow().isoformat() + "Z"
            }
            users_col.insert_one(restored_user)
            db_user = restored_user

    _merge_user_records(
        canonical_uid=canonical_uid,
        user_id=user_id,
        doubts=data.get("doubts"),
        quizzes=data.get("quizzes"),
        chat_messages=data.get("chat_messages"),
        saved_chats=data.get("saved_chats"),
        active_chat_id=data.get("active_chat_id")
    )

    server_doubts = clean_doc(list(doubts_col.find({"user_id": canonical_uid}).sort("created_at", -1)))
    server_quizzes = clean_doc(list(quizzes_col.find({"user_id": canonical_uid}).sort("created_at", -1)))
    chat_doc = chat_col.find_one({"user_id": canonical_uid})
    server_chat = chat_doc.get("messages", []) if chat_doc else []
    server_saved_chats = chat_doc.get("saved_chats", []) if chat_doc else []
    server_active_chat_id = (chat_doc.get("active_chat_id") if chat_doc else "") or ""

    clean_user = clean_doc(db_user) if db_user else None
    if isinstance(clean_user, dict):
        clean_user.pop("password", None)

    return jsonify({
        "user": clean_user,
        "doubts": server_doubts,
        "quizzes": server_quizzes,
        "chat_messages": server_chat,
        "saved_chats": server_saved_chats,
        "active_chat_id": server_active_chat_id
    })

@sync_bp.route("/api/auth/restore-login", methods=["POST"])
def restore_and_login():
    data = request.get_json() or {}
    email = str(data.get("email") or "").strip().lower()
    password = str(data.get("password") or "")
    raw_user = data.get("user") if isinstance(data.get("user"), dict) else {}

    if not email or not password:
        return jsonify({"error": "Email and password are required"}), 400

    existing = users_col.find_one({"$or": [{"email": email}, {"name": data.get("email", "").strip()}]})
    if existing:
        if existing.get("password") != password:
            return jsonify({"error": "Invalid email or password"}), 401
        user = existing
    else:
        canonical_uid = str(raw_user.get("id") or stable_user_id_for_email(email)).strip()
        role = raw_user.get("role", "student")
        if role not in ("student", "teacher", "admin"):
            role = "student"
        user = {
            "id": canonical_uid,
            "name": raw_user.get("name") or email.split("@")[0],
            "email": email,
            "password": password,
            "role": role,
            "subject": raw_user.get("subject"),
            "grade": raw_user.get("grade") or ("General" if role == "student" else None),
            "created_at": raw_user.get("created_at") or datetime.utcnow().isoformat() + "Z"
        }
        users_col.insert_one(user)

    canonical_uid = user["id"]
    _merge_user_records(
        canonical_uid=canonical_uid,
        user_id=str(raw_user.get("id") or canonical_uid),
        doubts=data.get("doubts"),
        quizzes=data.get("quizzes"),
        chat_messages=data.get("chat_messages"),
        saved_chats=data.get("saved_chats"),
        active_chat_id=data.get("active_chat_id")
    )

    clean_user = clean_doc(user)
    clean_user.pop("password", None)
    token = issue_auth_token(clean_user)
    return jsonify({"user": clean_user, "token": token})
