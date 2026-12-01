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

@chat_bp.route("/chat", methods=["GET"])
def chat_redirect():
    return redirect("/#dashboardAiChatSection")

@chat_bp.route("/api/dashboard-chat", methods=["GET"])
def get_dashboard_chat():
    user_id = request.args.get("user_id", "u-student-1")
    doc = chat_col.find_one({"user_id": user_id})
    messages = doc.get("messages", []) if doc else []
    return jsonify({
        "user_id": user_id,
        "messages": clean_doc(messages),
        "server_time": datetime.utcnow().isoformat() + "Z"
    })

@chat_bp.route("/api/dashboard-chat", methods=["POST"])
def send_dashboard_chat():
    data = request.get_json() or {}
    user_id = str(data.get("user_id") or "u-student-1").strip()
    user_name = str(data.get("user_name") or "Student").strip()
    message = str(data.get("message") or "").strip()

    if not message:
        return jsonify({"error": "Message cannot be empty"}), 400

    doc = chat_col.find_one({"user_id": user_id})
    history = doc.get("messages", []) if doc else []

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

    if doc:
        chat_col.update_one(
            {"user_id": user_id},
            {
                "$push": {"messages": {"$each": [student_msg, ai_msg]}},
                "$set": {"updated_at": ai_ts, "user_name": user_name}
            }
        )
    else:
        chat_col.insert_one({
            "id": f"chat-{user_id}",
            "user_id": user_id,
            "user_name": user_name,
            "messages": [student_msg, ai_msg],
            "created_at": student_ts,
            "updated_at": ai_ts
        })

    updated = chat_col.find_one({"user_id": user_id})
    return jsonify({
        "student_msg": student_msg,
        "ai_msg": ai_msg,
        "messages": updated.get("messages", []) if updated else (history + [student_msg, ai_msg]),
        "server_time": ai_ts
    })

@chat_bp.route("/api/dashboard-chat", methods=["DELETE"])
def clear_dashboard_chat():
    user_id = request.args.get("user_id")
    if not user_id and request.is_json:
        user_id = (request.get_json() or {}).get("user_id")
    user_id = str(user_id or "u-student-1").strip()
    now_ts = datetime.utcnow().isoformat() + "Z"
    chat_col.update_one(
        {"user_id": user_id},
        {"$set": {"messages": [], "updated_at": now_ts}},
        upsert=True
    )
    return jsonify({"message": "Conversation cleared", "messages": [], "server_time": now_ts})
