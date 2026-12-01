import uuid
import requests
from datetime import datetime
from flask import Blueprint, request, jsonify, redirect
from db import raw_db, SafeCollection, clean_doc
from grok_service import get_grok_config, get_endpoint_and_model

chat_bp = Blueprint("chat", __name__)
chat_col = SafeCollection(raw_db["dashboard_chats"])
chat_col.pull_from_mongo()

def _build_fallback_reply(history, message, user_name):
    msg_lower = message.lower().strip()
    prior_user_msgs = [m.get("text", "") for m in history if m.get("sender") == "student"]
    if any(g in msg_lower for g in ["hi", "hello", "hey"]):
        return f"Hello {user_name}! Ask me any academic question in Mathematics, Science, or Coding and we can work through it step by step."
    context_note = ""
    if prior_user_msgs:
        last_topic = prior_user_msgs[-1][:60]
        context_note = f"Continuing from your earlier question (\"{last_topic}\"), "
    if any(k in msg_lower for k in ["code", "python", "java", "c++", "loop", "bug", "error", "function"]):
        return f"{context_note}share your code snippet or error message and let's trace the logic line by line. Check loop boundaries, variable types, and base conditions first."
    if any(k in msg_lower for k in ["equation", "solve", "integral", "derivative", "algebra", "math", "calculus"]):
        return f"{context_note}write out the given values and target unknown first, then apply the governing theorem step by step. Tell me which step you'd like me to break down further!"
    return f"{context_note}here is how to approach \"{message}\":\n1. Identify the known values and core concept.\n2. Break the problem into smaller sub-steps.\n3. Verify units and boundary cases.\n\nReply with any follow-up detail or equation and we will continue from here."

def generate_dashboard_chat_reply(history, new_message, user_name="Student"):
    api_key, model, _ = get_grok_config()
    if api_key:
        try:
            endpoint, active_model = get_endpoint_and_model(api_key, model)
            headers = {
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json"
            }
            system_msg = (
                "You are an interactive AI Academic Tutor inside the student's dashboard. "
                "Maintain a continuous, context-aware conversation across turns, remember earlier messages, "
                "explain concepts clearly step-by-step, and use $...$ or $$...$$ for math formulas. "
                "Keep replies helpful, accurate, and easy to follow."
            )
            messages_payload = [{"role": "system", "content": system_msg}]
            for item in history[-16:]:
                role = "user" if item.get("sender") == "student" else "assistant"
                content = str(item.get("text", "")).strip()
                if content:
                    messages_payload.append({"role": role, "content": content})
            messages_payload.append({"role": "user", "content": new_message})
            payload = {
                "model": active_model,
                "messages": messages_payload,
                "temperature": 0.35
            }
            resp = requests.post(endpoint, headers=headers, json=payload, timeout=35)
            if resp.status_code == 200:
                reply = resp.json().get("choices", [{}])[0].get("message", {}).get("content", "").strip()
                if reply:
                    return reply
        except Exception:
            pass
    return _build_fallback_reply(history, new_message, user_name)

def _derive_chat_title(messages, fallback="Study Conversation"):
    for m in (messages or []):
        if m.get("sender") == "student" and m.get("text"):
            txt = str(m["text"]).strip().replace("\n", " ")
            return (txt[:46] + "...") if len(txt) > 46 else txt
    return fallback

def _upsert_saved_session(saved_chats, chat_id, messages, now_ts, title=None):
    sessions = [dict(s) for s in (saved_chats or []) if isinstance(s, dict) and s.get("id")]
    if not messages:
        return sessions
    existing_idx = next((i for i, s in enumerate(sessions) if str(s.get("id")) == str(chat_id)), None)
    resolved_title = title or (sessions[existing_idx].get("title") if existing_idx is not None else None) or _derive_chat_title(messages)
    session_obj = {
        "id": chat_id,
        "title": resolved_title,
        "messages": list(messages),
        "created_at": sessions[existing_idx].get("created_at", messages[0].get("timestamp", now_ts)) if existing_idx is not None else messages[0].get("timestamp", now_ts),
        "updated_at": now_ts
    }
    if existing_idx is not None:
        sessions.pop(existing_idx)
    sessions.insert(0, session_obj)
    return sessions

@chat_bp.route("/chat", methods=["GET"])
def chat_redirect():
    return redirect("/#dashboardAiChatSection")

@chat_bp.route("/api/dashboard-chat", methods=["GET"])
def get_dashboard_chat():
    user_id = request.args.get("user_id", "u-student-1")
    doc = chat_col.find_one({"user_id": user_id})
    messages = doc.get("messages", []) if doc else []
    saved_chats = doc.get("saved_chats", []) if doc else []
    active_chat_id = (doc.get("active_chat_id") if doc else None) or ""
    if messages and not saved_chats:
        now_ts = datetime.utcnow().isoformat() + "Z"
        active_chat_id = active_chat_id or f"s-{uuid.uuid4().hex[:8]}"
        saved_chats = _upsert_saved_session(saved_chats, active_chat_id, messages, now_ts)
        chat_col.update_one(
            {"user_id": user_id},
            {"$set": {"active_chat_id": active_chat_id, "saved_chats": saved_chats}}
        )
    return jsonify({
        "user_id": user_id,
        "active_chat_id": active_chat_id,
        "messages": clean_doc(messages),
        "saved_chats": clean_doc(saved_chats),
        "server_time": datetime.utcnow().isoformat() + "Z"
    })

@chat_bp.route("/api/dashboard-chat", methods=["POST"])
def send_dashboard_chat():
    data = request.get_json() or {}
    user_id = str(data.get("user_id") or "u-student-1").strip()
    user_name = str(data.get("user_name") or "Student").strip()
    message = str(data.get("message") or "").strip()
    req_chat_id = str(data.get("chat_id") or "").strip()

    if not message:
        return jsonify({"error": "Message cannot be empty"}), 400

    doc = chat_col.find_one({"user_id": user_id})
    history = doc.get("messages", []) if doc else []
    saved_chats = doc.get("saved_chats", []) if doc else []
    active_chat_id = req_chat_id or (doc.get("active_chat_id") if doc else None) or f"s-{uuid.uuid4().hex[:8]}"

    if req_chat_id and saved_chats:
        matched_session = next((s for s in saved_chats if str(s.get("id")) == req_chat_id), None)
        if matched_session and not history:
            history = list(matched_session.get("messages", []))

    student_ts = datetime.utcnow().isoformat() + "Z"
    student_msg = {
        "id": f"c-{uuid.uuid4().hex[:8]}",
        "sender": "student",
        "text": message,
        "timestamp": student_ts
    }

    ai_text = generate_dashboard_chat_reply(history, message, user_name)
    ai_ts = datetime.utcnow().isoformat() + "Z"
    ai_msg = {
        "id": f"c-{uuid.uuid4().hex[:8]}",
        "sender": "ai",
        "text": ai_text,
        "timestamp": ai_ts
    }

    new_messages = list(history) + [student_msg, ai_msg]
    updated_saved = _upsert_saved_session(saved_chats, active_chat_id, new_messages, ai_ts)

    if doc:
        chat_col.update_one(
            {"user_id": user_id},
            {
                "$set": {
                    "active_chat_id": active_chat_id,
                    "messages": new_messages,
                    "saved_chats": updated_saved,
                    "updated_at": ai_ts,
                    "user_name": user_name
                }
            }
        )
    else:
        chat_col.insert_one({
            "id": f"chat-{user_id}",
            "user_id": user_id,
            "user_name": user_name,
            "active_chat_id": active_chat_id,
            "messages": new_messages,
            "saved_chats": updated_saved,
            "created_at": student_ts,
            "updated_at": ai_ts
        })

    return jsonify({
        "active_chat_id": active_chat_id,
        "student_msg": student_msg,
        "ai_msg": ai_msg,
        "messages": new_messages,
        "saved_chats": updated_saved,
        "server_time": ai_ts
    })

@chat_bp.route("/api/dashboard-chat/new", methods=["POST"])
@chat_bp.route("/api/dashboard-chat", methods=["DELETE"])
def start_new_dashboard_chat():
    user_id = request.args.get("user_id")
    if not user_id and request.is_json:
        user_id = (request.get_json() or {}).get("user_id")
    user_id = str(user_id or "u-student-1").strip()
    now_ts = datetime.utcnow().isoformat() + "Z"

    doc = chat_col.find_one({"user_id": user_id})
    saved_chats = doc.get("saved_chats", []) if doc else []
    old_messages = doc.get("messages", []) if doc else []
    old_chat_id = (doc.get("active_chat_id") if doc else None) or f"s-{uuid.uuid4().hex[:8]}"

    if old_messages:
        saved_chats = _upsert_saved_session(saved_chats, old_chat_id, old_messages, now_ts)

    new_chat_id = f"s-{uuid.uuid4().hex[:8]}"
    chat_col.update_one(
        {"user_id": user_id},
        {
            "$set": {
                "active_chat_id": new_chat_id,
                "messages": [],
                "saved_chats": saved_chats,
                "updated_at": now_ts
            }
        },
        upsert=True
    )
    return jsonify({
        "message": "New conversation started",
        "active_chat_id": new_chat_id,
        "messages": [],
        "saved_chats": clean_doc(saved_chats),
        "server_time": now_ts
    })

@chat_bp.route("/api/dashboard-chat/switch", methods=["POST"])
def switch_dashboard_chat():
    data = request.get_json() or {}
    user_id = str(data.get("user_id") or "u-student-1").strip()
    target_chat_id = str(data.get("chat_id") or "").strip()
    now_ts = datetime.utcnow().isoformat() + "Z"

    doc = chat_col.find_one({"user_id": user_id})
    if not doc:
        return jsonify({"error": "No saved chats found"}), 404

    saved_chats = doc.get("saved_chats", [])
    old_messages = doc.get("messages", [])
    old_chat_id = doc.get("active_chat_id")
    if old_messages and old_chat_id and str(old_chat_id) != target_chat_id:
        saved_chats = _upsert_saved_session(saved_chats, old_chat_id, old_messages, now_ts)

    target = next((s for s in saved_chats if str(s.get("id")) == target_chat_id), None)
    if not target:
        return jsonify({"error": "Saved chat not found"}), 404

    target_msgs = list(target.get("messages", []))
    chat_col.update_one(
        {"user_id": user_id},
        {
            "$set": {
                "active_chat_id": target_chat_id,
                "messages": target_msgs,
                "saved_chats": saved_chats,
                "updated_at": now_ts
            }
        }
    )
    return jsonify({
        "active_chat_id": target_chat_id,
        "messages": clean_doc(target_msgs),
        "saved_chats": clean_doc(saved_chats),
        "server_time": now_ts
    })
