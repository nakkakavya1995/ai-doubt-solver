import uuid
import requests
from datetime import datetime
from flask import Blueprint, request, jsonify, redirect
from db import raw_db, SafeCollection, clean_doc
from grok_service import get_grok_config, get_endpoint_and_model
from routes.auth_helpers import require_authenticated_user
from youtube_service import (
    _has_academic_signal,
    _is_generic_greeting,
    find_youtube_video,
    is_academic_video_query,
    is_blocked_topic,
    is_refusal_reply,
)

chat_bp = Blueprint("chat", __name__)
chat_col = SafeCollection(raw_db["dashboard_chats"])
chat_col.pull_from_mongo()

VALID_RESOLUTION_STATUSES = ("pending", "resolved", "unresolved")


def normalize_resolution_status(value):
    val = str(value or "").strip().lower()
    if val in VALID_RESOLUTION_STATUSES:
        return val
    return "pending"


def _status_priority(status):
    norm = normalize_resolution_status(status)
    if norm == "unresolved":
        return 3
    if norm == "resolved":
        return 2
    return 1


def compute_conversation_status(messages):
    student_msgs = [m for m in (messages or []) if isinstance(m, dict) and m.get("sender") == "student"]
    if not student_msgs:
        return "pending"
    statuses = [normalize_resolution_status(m.get("resolution_status")) for m in student_msgs]
    if "unresolved" in statuses:
        return "unresolved"
    if all(s == "resolved" for s in statuses):
        return "resolved"
    return "pending"


def _normalize_session_messages(messages, student_id="", student_name="", chat_id=""):
    normalized = []
    current_q_id = ""
    current_q_status = "pending"
    q_index_map = {}

    for raw in (messages or []):
        if not isinstance(raw, dict):
            continue
        m = dict(raw)
        sender = m.get("sender")
        if sender == "student":
            qid = str(m.get("question_id") or m.get("id") or f"c-{uuid.uuid4().hex[:8]}")
            m["id"] = str(m.get("id") or qid)
            m["question_id"] = qid
            m["resolution_status"] = normalize_resolution_status(m.get("resolution_status"))
            current_q_id = qid
            current_q_status = m["resolution_status"]
            q_index_map[qid] = len(normalized)
        elif sender == "ai":
            qid = str(m.get("question_id") or current_q_id or "")
            if qid:
                m["question_id"] = qid
            raw_ai_status = normalize_resolution_status(m.get("resolution_status")) if m.get("resolution_status") else current_q_status
            if _status_priority(raw_ai_status) > _status_priority(current_q_status) and qid in q_index_map:
                normalized[q_index_map[qid]]["resolution_status"] = raw_ai_status
                current_q_status = raw_ai_status
            m["resolution_status"] = raw_ai_status if m.get("resolution_status") else current_q_status
        if student_id and not m.get("student_id"):
            m["student_id"] = student_id
        if student_name and not m.get("student_name"):
            m["student_name"] = student_name
        if chat_id and not m.get("chat_id"):
            m["chat_id"] = chat_id
        normalized.append(m)
    return normalized


def _build_casual_greeting_reply(message, user_name="Student"):
    norm = " ".join(str(message or "").lower().strip().rstrip("!?. ").split())
    if any(w in norm for w in ("thank", "thx", "ty")):
        return "You're welcome!"
    if any(w in norm for w in ("bye", "goodbye", "see ya", "see you", "take care")):
        return "Bye!"
    if "how are" in norm or "how r u" in norm or "how do you do" in norm:
        return "I'm good, thanks! How are you?"
    if any(g in norm for g in ("good morning", "good afternoon", "good evening", "good night")):
        return norm.capitalize()
    if any(w in norm for w in ("ok", "okay", "k", "kk", "alright", "fine", "sure", "got it", "understood", "noted", "cool", "great", "nice", "awesome")):
        return "Okay!"
    if norm.startswith("hello") or norm.startswith("helo"):
        return "Hello"
    if norm.startswith("hey"):
        return "Hey"
    return "Hi"


def _build_fallback_reply(history, message, user_name):
    msg_lower = message.lower().strip()
    prior_user_msgs = [m.get("text", "") for m in history if m.get("sender") == "student"]
    if _is_generic_greeting(message) and not _has_academic_signal(message):
        return _build_casual_greeting_reply(message, user_name)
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
    if _is_generic_greeting(new_message) and not _has_academic_signal(new_message):
        return _build_casual_greeting_reply(new_message, user_name)

    prior_student_topic = next(
        (
            m.get("text", "")
            for m in reversed(history or [])
            if m.get("sender") == "student" and m.get("text") and is_academic_video_query(query=m.get("text"))
        ),
        ""
    )
    if is_blocked_topic(new_message) or not is_academic_video_query(query=new_message, topic_hint=prior_student_topic):
        return "I am sorry, the dataset is unavailable for general or non-academic questions. Please ask a subject-related academic question."

    api_key, model, _ = get_grok_config()
    if api_key:
        try:
            endpoint, active_model = get_endpoint_and_model(api_key, model)
            headers = {
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json"
            }
            system_msg = (
                "You are an AI Academic Tutor inside the student's dashboard. "
                "Only answer academic and educational subject questions (math, science, computer science, humanities). "
                "If a prompt is unsafe or non-academic, reply only with: 'I am sorry, the dataset is unavailable for that request.' "
                "For valid academic questions, maintain a continuous context-aware conversation across turns, explain concepts clearly step-by-step, and use $...$ or $$...$$ for math formulas."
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


def _upsert_saved_session(saved_chats, chat_id, messages, now_ts, title=None, student_id="", student_name="", student_email=""):
    sessions = [dict(s) for s in (saved_chats or []) if isinstance(s, dict) and s.get("id")]
    if not messages:
        return sessions
    existing_idx = next((i for i, s in enumerate(sessions) if str(s.get("id")) == str(chat_id)), None)
    existing = sessions[existing_idx] if existing_idx is not None else {}
    s_uid = student_id or existing.get("student_id") or ""
    s_uname = student_name or existing.get("student_name") or "Student"
    s_uemail = student_email or existing.get("student_email") or ""
    normalized_msgs = _normalize_session_messages(messages, s_uid, s_uname, chat_id)
    resolved_title = title or existing.get("title") or _derive_chat_title(normalized_msgs)
    last_msg_ts = str(normalized_msgs[-1].get("timestamp") or now_ts) if normalized_msgs else now_ts
    session_obj = {
        "id": chat_id,
        "chat_id": chat_id,
        "student_id": s_uid,
        "student_name": s_uname,
        "student_email": s_uemail,
        "title": resolved_title,
        "messages": normalized_msgs,
        "status": compute_conversation_status(normalized_msgs),
        "created_at": existing.get("created_at") or str(normalized_msgs[0].get("timestamp") or now_ts),
        "updated_at": now_ts,
        "last_activity": last_msg_ts
    }
    if existing_idx is not None:
        sessions.pop(existing_idx)
    sessions.insert(0, session_obj)
    return sessions


def _apply_resolution_to_messages(messages, question_id, status_val, resolved_ts):
    found = False
    updated_list = []
    for raw in (messages or []):
        m = dict(raw)
        is_target_student = m.get("sender") == "student" and str(m.get("id") or m.get("question_id") or "") == str(question_id)
        is_target_ai = m.get("sender") == "ai" and str(m.get("question_id") or "") == str(question_id)
        if is_target_student or is_target_ai:
            m["resolution_status"] = status_val
            m["resolved_at"] = resolved_ts if status_val != "pending" else None
            found = True
        updated_list.append(m)
    return updated_list, found


@chat_bp.route("/chat", methods=["GET"])
def chat_redirect():
    return redirect("/#dashboardAiChatSection")


@chat_bp.route("/api/dashboard-chat", methods=["GET"])
def get_dashboard_chat():
    auth_user, err = require_authenticated_user()
    if err:
        return err

    user_id = auth_user["id"]
    user_name = auth_user.get("name") or "Student"
    doc = chat_col.find_one({"user_id": user_id})
    active_chat_id = (doc.get("active_chat_id") if doc else None) or ""
    raw_messages = doc.get("messages", []) if doc else []
    saved_chats = doc.get("saved_chats", []) if doc else []

    normalized_messages = _normalize_session_messages(raw_messages, user_id, user_name, active_chat_id)
    if normalized_messages and not saved_chats:
        now_ts = datetime.utcnow().isoformat() + "Z"
        active_chat_id = active_chat_id or f"s-{uuid.uuid4().hex[:8]}"
        saved_chats = _upsert_saved_session(
            saved_chats,
            active_chat_id,
            normalized_messages,
            now_ts,
            student_id=user_id,
            student_name=user_name
        )
        chat_col.update_one(
            {"user_id": user_id},
            {
                "$set": {
                    "student_id": user_id,
                    "student_name": user_name,
                    "user_name": user_name,
                    "active_chat_id": active_chat_id,
                    "messages": normalized_messages,
                    "saved_chats": saved_chats
                }
            }
        )
    else:
        normalized_saved = []
        for s in saved_chats:
            if not isinstance(s, dict) or not s.get("id"):
                continue
            sc = dict(s)
            sid = str(sc.get("id"))
            smsgs = _normalize_session_messages(sc.get("messages", []), user_id, user_name, sid)
            sc["chat_id"] = sid
            sc["student_id"] = sc.get("student_id") or user_id
            sc["student_name"] = sc.get("student_name") or user_name
            sc["messages"] = smsgs
            sc["status"] = compute_conversation_status(smsgs)
            if not sc.get("last_activity"):
                sc["last_activity"] = sc.get("updated_at") or sc.get("created_at") or ""
            normalized_saved.append(sc)
        saved_chats = normalized_saved

    return jsonify({
        "user_id": user_id,
        "user_name": user_name,
        "active_chat_id": active_chat_id,
        "messages": clean_doc(normalized_messages),
        "saved_chats": clean_doc(saved_chats),
        "server_time": datetime.utcnow().isoformat() + "Z"
    })


@chat_bp.route("/api/dashboard-chat", methods=["POST"])
def send_dashboard_chat():
    auth_user, err = require_authenticated_user()
    if err:
        return err

    data = request.get_json() or {}
    user_id = auth_user["id"]
    user_name = auth_user.get("name") or "Student"
    user_email = str(auth_user.get("email") or "").strip().lower()
    message = str(data.get("message") or "").strip()
    req_chat_id = str(data.get("chat_id") or "").strip()

    if not message:
        return jsonify({"error": "Message cannot be empty"}), 400

    doc = chat_col.find_one({"user_id": user_id})
    history = doc.get("messages", []) if doc else []
    saved_chats = doc.get("saved_chats", []) if doc else []
    doc_active_id = str(doc.get("active_chat_id") or "") if doc else ""
    active_chat_id = req_chat_id or doc_active_id or f"s-{uuid.uuid4().hex[:8]}"

    if req_chat_id and saved_chats:
        matched_session = next((s for s in saved_chats if str(s.get("id")) == req_chat_id), None)
        if matched_session and (not history or doc_active_id != req_chat_id):
            history = list(matched_session.get("messages", []))

    history = _normalize_session_messages(history, user_id, user_name, active_chat_id)

    student_ts = datetime.utcnow().isoformat() + "Z"
    question_id = f"c-{uuid.uuid4().hex[:8]}"
    student_msg = {
        "id": question_id,
        "question_id": question_id,
        "sender": "student",
        "text": message,
        "timestamp": student_ts,
        "resolution_status": "pending",
        "student_id": user_id,
        "student_name": user_name,
        "chat_id": active_chat_id
    }

    ai_text = generate_dashboard_chat_reply(history, message, user_name)
    prior_student_topic = next(
        (
            m.get("text", "")
            for m in reversed(history)
            if m.get("sender") == "student" and m.get("text") and is_academic_video_query(query=m.get("text"))
        ),
        ""
    )
    youtube_video = None
    if not is_refusal_reply(ai_text) and not is_blocked_topic(message):
        youtube_video = find_youtube_video(
            query=message,
            topic_hint=prior_student_topic
        )
    ai_ts = datetime.utcnow().isoformat() + "Z"
    ai_msg = {
        "id": f"c-{uuid.uuid4().hex[:8]}",
        "question_id": question_id,
        "sender": "ai",
        "text": ai_text,
        "youtube_video": youtube_video,
        "timestamp": ai_ts,
        "resolution_status": "pending",
        "resolved_at": None,
        "student_id": user_id,
        "student_name": user_name,
        "chat_id": active_chat_id
    }

    new_messages = list(history) + [student_msg, ai_msg]
    updated_saved = _upsert_saved_session(
        saved_chats,
        active_chat_id,
        new_messages,
        ai_ts,
        student_id=user_id,
        student_name=user_name,
        student_email=user_email
    )

    if doc:
        chat_col.update_one(
            {"user_id": user_id},
            {
                "$set": {
                    "student_id": user_id,
                    "student_name": user_name,
                    "student_email": user_email,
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
            "student_id": user_id,
            "user_name": user_name,
            "student_name": user_name,
            "student_email": user_email,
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


@chat_bp.route("/api/dashboard-chat/resolution", methods=["POST"])
def update_dashboard_chat_resolution():
    auth_user, err = require_authenticated_user()
    if err:
        return err

    data = request.get_json() or {}
    user_id = auth_user["id"]
    user_name = auth_user.get("name") or "Student"
    chat_id = str(data.get("chat_id") or "").strip()
    question_id = str(data.get("question_id") or "").strip()
    status_val = str(data.get("status") or "").strip().lower()

    if status_val not in VALID_RESOLUTION_STATUSES:
        return jsonify({"error": "Invalid resolution status"}), 400
    if not question_id:
        return jsonify({"error": "question_id is required"}), 400

    doc = chat_col.find_one({"user_id": user_id})
    if not doc:
        return jsonify({"error": "Conversation not found"}), 404

    now_ts = datetime.utcnow().isoformat() + "Z"
    active_chat_id = str(doc.get("active_chat_id") or "")
    target_chat_id = chat_id or active_chat_id

    norm_active = _normalize_session_messages(doc.get("messages", []), user_id, user_name, active_chat_id)
    updated_active_msgs, found_in_active = _apply_resolution_to_messages(norm_active, question_id, status_val, now_ts)

    saved_chats = [dict(s) for s in (doc.get("saved_chats") or []) if isinstance(s, dict)]
    if not saved_chats and norm_active:
        saved_chats = _upsert_saved_session(
            [],
            target_chat_id or f"s-{uuid.uuid4().hex[:8]}",
            updated_active_msgs if found_in_active else norm_active,
            now_ts,
            student_id=user_id,
            student_name=user_name
        )

    found_in_saved = False
    target_conv_status = status_val
    new_saved_chats = []
    for s in saved_chats:
        sc = dict(s)
        sid = str(sc.get("id") or "")
        smsgs = _normalize_session_messages(sc.get("messages", []), user_id, user_name, sid)
        if not target_chat_id or sid == target_chat_id or any(str(m.get("id") or m.get("question_id") or "") == question_id for m in smsgs):
            smsgs, matched_here = _apply_resolution_to_messages(smsgs, question_id, status_val, now_ts)
            if matched_here:
                found_in_saved = True
                sc["messages"] = smsgs
                sc["status"] = compute_conversation_status(smsgs)
                sc["updated_at"] = now_ts
                sc["last_activity"] = now_ts
                sc["student_id"] = user_id
                sc["student_name"] = user_name
                sc["chat_id"] = sid
                target_conv_status = sc["status"]
        new_saved_chats.append(sc)

    if not found_in_active and not found_in_saved:
        return jsonify({"error": "Question not found in your conversations"}), 404

    final_active_msgs = updated_active_msgs if found_in_active else norm_active
    if not final_active_msgs and found_in_saved and target_chat_id == active_chat_id:
        matched_sess = next((s for s in new_saved_chats if str(s.get("id")) == target_chat_id), None)
        if matched_sess:
            final_active_msgs = matched_sess.get("messages", [])

    chat_col.update_one(
        {"user_id": user_id},
        {
            "$set": {
                "student_id": user_id,
                "student_name": user_name,
                "user_name": user_name,
                "messages": final_active_msgs,
                "saved_chats": new_saved_chats,
                "updated_at": now_ts
            }
        }
    )

    return jsonify({
        "active_chat_id": active_chat_id,
        "chat_id": target_chat_id,
        "question_id": question_id,
        "resolution_status": status_val,
        "conversation_status": target_conv_status,
        "messages": clean_doc(final_active_msgs),
        "saved_chats": clean_doc(new_saved_chats),
        "server_time": now_ts
    })


@chat_bp.route("/api/dashboard-chat/new", methods=["POST"])
@chat_bp.route("/api/dashboard-chat", methods=["DELETE"])
def start_new_dashboard_chat():
    auth_user, err = require_authenticated_user()
    if err:
        return err

    user_id = auth_user["id"]
    user_name = auth_user.get("name") or "Student"
    now_ts = datetime.utcnow().isoformat() + "Z"

    doc = chat_col.find_one({"user_id": user_id})
    saved_chats = doc.get("saved_chats", []) if doc else []
    old_messages = doc.get("messages", []) if doc else []
    old_chat_id = (doc.get("active_chat_id") if doc else None) or f"s-{uuid.uuid4().hex[:8]}"

    if old_messages:
        saved_chats = _upsert_saved_session(
            saved_chats,
            old_chat_id,
            old_messages,
            now_ts,
            student_id=user_id,
            student_name=user_name
        )

    new_chat_id = f"s-{uuid.uuid4().hex[:8]}"
    chat_col.update_one(
        {"user_id": user_id},
        {
            "$set": {
                "student_id": user_id,
                "student_name": user_name,
                "user_name": user_name,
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
    auth_user, err = require_authenticated_user()
    if err:
        return err

    data = request.get_json() or {}
    user_id = auth_user["id"]
    user_name = auth_user.get("name") or "Student"
    target_chat_id = str(data.get("chat_id") or "").strip()
    now_ts = datetime.utcnow().isoformat() + "Z"

    doc = chat_col.find_one({"user_id": user_id})
    if not doc:
        return jsonify({"error": "No saved chats found"}), 404

    saved_chats = doc.get("saved_chats", [])
    old_messages = doc.get("messages", [])
    old_chat_id = doc.get("active_chat_id")
    if old_messages and old_chat_id and str(old_chat_id) != target_chat_id:
        saved_chats = _upsert_saved_session(
            saved_chats,
            old_chat_id,
            old_messages,
            now_ts,
            student_id=user_id,
            student_name=user_name
        )

    target = next((s for s in saved_chats if str(s.get("id")) == target_chat_id), None)
    if not target:
        return jsonify({"error": "Saved chat not found"}), 404

    target_msgs = _normalize_session_messages(list(target.get("messages", [])), user_id, user_name, target_chat_id)
    chat_col.update_one(
        {"user_id": user_id},
        {
            "$set": {
                "student_id": user_id,
                "student_name": user_name,
                "user_name": user_name,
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
