from flask import Blueprint, jsonify, render_template, request
from db import clean_doc, users_col
from routes.auth_helpers import require_admin_user
from routes.chat import (
    _normalize_session_messages,
    chat_col,
    compute_conversation_status,
    normalize_resolution_status,
)

admin_chat_monitor_bp = Blueprint("admin_chat_monitor", __name__)


@admin_chat_monitor_bp.route("/admin/ai-chats", methods=["GET"])
def page_admin_ai_chats():
    return render_template("admin.html")


def _user_lookup_map():
    lookup = {}
    for u in users_col.find({}, {"password": 0}):
        uid = str(u.get("id") or "")
        if uid:
            lookup[uid] = u
    return lookup


def _collect_student_sessions(doc, user_map):
    student_id = str(doc.get("student_id") or doc.get("user_id") or "").strip()
    user_info = user_map.get(student_id) or {}
    student_name = str(
        user_info.get("name")
        or doc.get("student_name")
        or doc.get("user_name")
        or "Student"
    ).strip()

    sessions_by_id = {}
    for raw_sess in (doc.get("saved_chats") or []):
        if not isinstance(raw_sess, dict) or not raw_sess.get("id"):
            continue
        cid = str(raw_sess.get("id"))
        msgs = _normalize_session_messages(
            raw_sess.get("messages") or [],
            student_id,
            student_name,
            cid,
        )
        if not msgs:
            continue
        last_ts = str(
            raw_sess.get("last_activity")
            or raw_sess.get("updated_at")
            or (msgs[-1].get("timestamp") if msgs else "")
            or raw_sess.get("created_at")
            or ""
        )
        sessions_by_id[cid] = {
            "chat_id": cid,
            "student_id": student_id,
            "student_name": student_name,
            "title": raw_sess.get("title") or "Study Conversation",
            "messages": msgs,
            "status": compute_conversation_status(msgs),
            "created_at": str(raw_sess.get("created_at") or (msgs[0].get("timestamp") if msgs else "")),
            "updated_at": str(raw_sess.get("updated_at") or last_ts),
            "last_activity": last_ts,
        }

    active_msgs = doc.get("messages") or []
    active_cid = str(doc.get("active_chat_id") or "")
    if active_msgs:
        cid = active_cid or f"s-{student_id}"
        norm_active = _normalize_session_messages(active_msgs, student_id, student_name, cid)
        existing = sessions_by_id.get(cid)
        if not existing or len(norm_active) >= len(existing.get("messages") or []):
            last_ts = str(norm_active[-1].get("timestamp") or doc.get("updated_at") or "")
            sessions_by_id[cid] = {
                "chat_id": cid,
                "student_id": student_id,
                "student_name": student_name,
                "title": (existing.get("title") if existing else None) or str(norm_active[0].get("text") or "Study Conversation")[:46],
                "messages": norm_active,
                "status": compute_conversation_status(norm_active),
                "created_at": (existing.get("created_at") if existing else None) or str(norm_active[0].get("timestamp") or doc.get("created_at") or ""),
                "updated_at": str(doc.get("updated_at") or last_ts),
                "last_activity": last_ts,
            }

    return list(sessions_by_id.values())


def _extract_question_rows(session):
    msgs = session.get("messages") or []
    pairs = []
    pair_by_qid = {}

    for msg in msgs:
        if not isinstance(msg, dict):
            continue
        sender = msg.get("sender")
        if sender == "student":
            qid = str(msg.get("question_id") or msg.get("id") or "")
            row = {
                "student_id": session.get("student_id") or "",
                "student_name": session.get("student_name") or "Student",
                "chat_id": session.get("chat_id") or "",
                "conversation_title": session.get("title") or "Study Conversation",
                "conversation_status": session.get("status") or "pending",
                "question_id": qid,
                "question": str(msg.get("text") or ""),
                "ai_response": "",
                "ai_preview": "Waiting for AI response...",
                "date": str(msg.get("timestamp") or session.get("created_at") or ""),
                "created_at": str(session.get("created_at") or ""),
                "last_activity": str(session.get("last_activity") or msg.get("timestamp") or ""),
                "resolution_status": normalize_resolution_status(msg.get("resolution_status")),
                "resolved_at": msg.get("resolved_at"),
                "message_count": len(msgs),
            }
            pairs.append(row)
            if qid:
                pair_by_qid[qid] = row
        elif sender == "ai":
            qid = str(msg.get("question_id") or "")
            target = pair_by_qid.get(qid)
            if not target and pairs:
                for candidate in reversed(pairs):
                    if not candidate["ai_response"]:
                        target = candidate
                        break
            if target:
                ai_txt = str(msg.get("text") or "").strip()
                target["ai_response"] = ai_txt
                clean_preview = " ".join(ai_txt.split())
                target["ai_preview"] = (clean_preview[:110] + "...") if len(clean_preview) > 110 else (clean_preview or "—")
                if msg.get("timestamp") and str(msg["timestamp"]) > str(target["last_activity"]):
                    target["last_activity"] = str(msg["timestamp"])
                if target["resolution_status"] == "pending" and msg.get("resolution_status"):
                    target["resolution_status"] = normalize_resolution_status(msg.get("resolution_status"))
                if msg.get("resolved_at") and not target.get("resolved_at"):
                    target["resolved_at"] = msg.get("resolved_at")

    return pairs


@admin_chat_monitor_bp.route("/api/admin/ai-chats", methods=["GET"])
def admin_list_ai_chats():
    _, err = require_admin_user()
    if err:
        return err

    chat_col.pull_from_mongo()
    status_filter = str(request.args.get("status") or "all").strip().lower()
    search_q = str(request.args.get("q") or "").strip().lower()

    user_map = _user_lookup_map()
    all_rows = []
    conv_ids = set()

    for doc in chat_col.find({}):
        sessions = _collect_student_sessions(doc, user_map)
        for sess in sessions:
            conv_ids.add((sess["student_id"], sess["chat_id"]))
            all_rows.extend(_extract_question_rows(sess))

    if search_q:
        searched_rows = [
            r for r in all_rows
            if search_q in str(r.get("student_name") or "").lower()
            or search_q in str(r.get("student_id") or "").lower()
            or search_q in str(r.get("question") or "").lower()
        ]
    else:
        searched_rows = all_rows

    counts = {
        "all": len(searched_rows),
        "pending": sum(1 for r in searched_rows if r["resolution_status"] == "pending"),
        "resolved": sum(1 for r in searched_rows if r["resolution_status"] == "resolved"),
        "unresolved": sum(1 for r in searched_rows if r["resolution_status"] == "unresolved"),
        "conversations": len(conv_ids),
    }

    if status_filter in ("pending", "resolved", "unresolved"):
        filtered_rows = [r for r in searched_rows if r["resolution_status"] == status_filter]
    else:
        filtered_rows = list(searched_rows)

    filtered_rows.sort(key=lambda r: str(r.get("date") or r.get("last_activity") or ""), reverse=True)

    return jsonify({
        "items": clean_doc(filtered_rows),
        "counts": counts,
        "total": len(filtered_rows),
    })


@admin_chat_monitor_bp.route("/api/admin/ai-chats/<chat_id>", methods=["GET"])
def admin_get_ai_chat_detail(chat_id):
    _, err = require_admin_user()
    if err:
        return err

    chat_col.pull_from_mongo()
    student_id_param = str(request.args.get("student_id") or "").strip()
    user_map = _user_lookup_map()

    query = {"user_id": student_id_param} if student_id_param else {}
    for doc in chat_col.find(query):
        sessions = _collect_student_sessions(doc, user_map)
        for sess in sessions:
            if str(sess.get("chat_id")) == str(chat_id):
                return jsonify({"conversation": clean_doc(sess)})

    return jsonify({"error": "Conversation not found"}), 404
