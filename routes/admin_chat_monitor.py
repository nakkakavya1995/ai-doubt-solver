import smtplib
import uuid
from datetime import datetime
from bson import ObjectId
from flask import Blueprint, jsonify, render_template, request
from db import clean_doc, is_mongo_alive, notifications_col, raw_db, users_col
from email_service import build_unresolved_help_email, send_smtp_email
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
    users_col.pull_from_mongo()
    lookup = {}
    for u in users_col.find({}, {"password": 0}):
        uid = str(u.get("id") or "")
        if uid:
            lookup[uid] = u
        oid = str(u.get("_id") or "")
        if oid and oid not in lookup:
            lookup[oid] = u
    return lookup


def _resolve_student_contact(student_id, chat_id="", req_email="", req_name=""):
    users_col.pull_from_mongo()
    chat_col.pull_from_mongo()

    candidates = []
    if student_id:
        candidates.append(users_col.find_one({"id": student_id}))
        candidates.append(users_col.find_one({"_id": student_id}))
        if is_mongo_alive():
            try:
                mongo_query = [{"id": student_id}]
                if ObjectId.is_valid(student_id):
                    mongo_query.append({"_id": ObjectId(student_id)})
                candidates.append(raw_db["users"].find_one({"$or": mongo_query}))
            except Exception:
                pass
    if req_email and "@" in req_email:
        candidates.append(users_col.find_one({"email": req_email.lower()}))
        if is_mongo_alive():
            try:
                candidates.append(raw_db["users"].find_one({"email": req_email.lower()}))
            except Exception:
                pass
    if req_name:
        candidates.append(users_col.find_one({"name": req_name}))

    for student in candidates:
        if isinstance(student, dict):
            email = str(student.get("email") or "").strip()
            name = str(student.get("name") or req_name or "Student").strip()
            if email and "@" in email:
                return email, name

    chat_doc = None
    if student_id:
        chat_doc = chat_col.find_one({"$or": [{"user_id": student_id}, {"student_id": student_id}]})
    if not chat_doc and chat_id:
        for d in chat_col.find({}):
            if str(d.get("active_chat_id") or "") == chat_id or any(
                str(s.get("id") or "") == chat_id for s in (d.get("saved_chats") or []) if isinstance(s, dict)
            ):
                chat_doc = d
                break

    if isinstance(chat_doc, dict):
        doc_email = str(chat_doc.get("student_email") or "").strip()
        doc_name = str(chat_doc.get("student_name") or chat_doc.get("user_name") or req_name or "Student").strip()
        if not doc_email and chat_id:
            for s in (chat_doc.get("saved_chats") or []):
                if isinstance(s, dict) and str(s.get("id") or "") == chat_id and s.get("student_email"):
                    doc_email = str(s.get("student_email") or "").strip()
                    break
        if doc_email and "@" in doc_email:
            return doc_email, doc_name

    if req_email and "@" in req_email:
        return req_email.strip(), (req_name or "Student")

    return "", (req_name or "Student")


def _collect_student_sessions(doc, user_map):
    student_id = str(doc.get("student_id") or doc.get("user_id") or "").strip()
    user_info = user_map.get(student_id) or {}
    student_email = str(user_info.get("email") or doc.get("student_email") or "").strip()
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
            "student_email": student_email,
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
                "student_email": student_email,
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
                "student_email": session.get("student_email") or "",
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
                "help_email_sent": bool(msg.get("help_email_sent")),
                "help_email_sent_at": msg.get("help_email_sent_at"),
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
                if msg.get("help_email_sent") and not target.get("help_email_sent"):
                    target["help_email_sent"] = True
                    target["help_email_sent_at"] = msg.get("help_email_sent_at")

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


def _mark_help_email_sent_on_messages(messages, question_id, sent_at, to_email, admin_name):
    updated = []
    matched = False
    for raw in (messages or []):
        m = dict(raw)
        is_q = m.get("sender") == "student" and str(m.get("id") or m.get("question_id") or "") == str(question_id)
        is_a = m.get("sender") == "ai" and str(m.get("question_id") or "") == str(question_id)
        if question_id and (is_q or is_a):
            m["help_email_sent"] = True
            m["help_email_sent_at"] = sent_at
            m["help_email_to"] = to_email
            m["help_email_by"] = admin_name
            matched = True
        updated.append(m)
    return updated, matched


@admin_chat_monitor_bp.route("/api/admin/ai-chats/send-email", methods=["POST"])
def admin_send_help_email():
    admin_user, err = require_admin_user()
    if err:
        return err

    data = request.get_json() or {}
    student_id = str(data.get("student_id") or "").strip()
    chat_id = str(data.get("chat_id") or "").strip()
    question_id = str(data.get("question_id") or "").strip()
    question_text = str(data.get("question") or "").strip()
    req_email = str(data.get("student_email") or "").strip()
    req_name = str(data.get("student_name") or "").strip()
    subject = str(data.get("subject") or "").strip() or "Update on Your AI Study Chat Question - AI Doubt Solver"
    custom_message = str(data.get("message") or "").strip()

    if not student_id and not req_email:
        return jsonify({"error": "student_id is required"}), 400

    to_email, student_name = _resolve_student_contact(
        student_id=student_id,
        chat_id=chat_id,
        req_email=req_email,
        req_name=req_name,
    )
    if not to_email or "@" not in to_email:
        return jsonify({"error": "Valid email address not found for this student"}), 404

    email_body = build_unresolved_help_email(student_name, question_text, custom_message)

    try:
        send_smtp_email(to_email=to_email, subject=subject, body=email_body)
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    except RuntimeError as exc:
        return jsonify({"error": str(exc)}), 400
    except smtplib.SMTPAuthenticationError:
        return jsonify({"error": "SMTP authentication failed. Check MAIL_USERNAME and Gmail App Password (MAIL_PASSWORD)."}), 502
    except smtplib.SMTPException as exc:
        return jsonify({
            "error": f"SMTP error while sending email: {exc}",
            "smtp_blocked": True,
            "to_email": to_email,
            "email_subject": subject,
            "email_body": email_body,
        }), 502
    except OSError as exc:
        return jsonify({
            "error": f"Outbound SMTP connection failed ({exc}). Render free tier blocks ports 587/465; set BREVO_API_KEY or MAIL_WEBHOOK_URL in Render Environment Variables for HTTPS port 443 delivery, or click 'Open in Gmail' below.",
            "smtp_blocked": True,
            "to_email": to_email,
            "email_subject": subject,
            "email_body": email_body,
        }), 502
    except Exception as exc:
        return jsonify({"error": f"Failed to send email: {exc}"}), 502

    sent_at = datetime.utcnow().isoformat() + "Z"
    admin_name = str(admin_user.get("name") or "Administrator").strip()

    doc = chat_col.find_one({"user_id": student_id})
    if doc and question_id:
        active_msgs = doc.get("messages") or []
        updated_active, matched_active = _mark_help_email_sent_on_messages(
            active_msgs, question_id, sent_at, to_email, admin_name
        )
        saved_chats = []
        matched_saved = False
        for s in (doc.get("saved_chats") or []):
            if not isinstance(s, dict):
                continue
            sc = dict(s)
            if not chat_id or str(sc.get("id")) == chat_id or any(
                str(m.get("id") or m.get("question_id") or "") == question_id for m in (sc.get("messages") or [])
            ):
                smsgs, m_here = _mark_help_email_sent_on_messages(
                    sc.get("messages") or [], question_id, sent_at, to_email, admin_name
                )
                if m_here:
                    sc["messages"] = smsgs
                    matched_saved = True
            saved_chats.append(sc)
        if matched_active or matched_saved:
            chat_col.update_one(
                {"user_id": student_id},
                {
                    "$set": {
                        "messages": updated_active if matched_active else active_msgs,
                        "saved_chats": saved_chats,
                        "updated_at": sent_at,
                    }
                }
            )

    notifications_col.insert_one({
        "id": f"n-{uuid.uuid4().hex[:8]}",
        "user_id": student_id,
        "title": "Support Update From Admin",
        "message": f"An email update was sent to {to_email} regarding your unresolved AI chat question.",
        "read": False,
        "timestamp": sent_at,
        "link": "/#dashboardAiChatSection"
    })

    return jsonify({
        "message": f"Help email sent via SMTP to {to_email}",
        "to_email": to_email,
        "sent_at": sent_at,
        "chat_id": chat_id,
        "question_id": question_id,
    })
