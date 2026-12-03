import os
import smtplib
from email.message import EmailMessage


def get_smtp_config():
    host = (os.getenv("MAIL_SERVER") or os.getenv("SMTP_HOST") or "smtp.gmail.com").strip()
    port_raw = os.getenv("MAIL_PORT") or os.getenv("SMTP_PORT") or "587"
    try:
        port = int(str(port_raw).strip())
    except ValueError:
        port = 587
    username = (os.getenv("MAIL_USERNAME") or os.getenv("SMTP_USER") or "").strip()
    password = (os.getenv("MAIL_PASSWORD") or os.getenv("SMTP_PASSWORD") or "").strip()
    sender = (os.getenv("MAIL_DEFAULT_SENDER") or os.getenv("SMTP_FROM") or username).strip()
    use_ssl_raw = os.getenv("MAIL_USE_SSL")
    if use_ssl_raw is None:
        use_ssl = port == 465
    else:
        use_ssl = str(use_ssl_raw).strip().lower() == "true"
    use_tls_raw = os.getenv("MAIL_USE_TLS")
    if use_tls_raw is None:
        use_tls = not use_ssl
    else:
        use_tls = str(use_tls_raw).strip().lower() == "true"
    return {
        "host": host,
        "port": port,
        "username": username,
        "password": password,
        "sender": sender,
        "use_tls": use_tls,
        "use_ssl": use_ssl,
    }


def build_unresolved_help_email(student_name, question_text="", custom_message=""):
    safe_name = str(student_name or "Student").strip() or "Student"
    cleaned_q = " ".join(str(question_text or "").split())[:140]
    cleaned_msg = str(custom_message or "").strip()
    if cleaned_msg:
        if cleaned_msg.lower().startswith(("hi ", "hello ", "dear ")):
            return cleaned_msg
        question_line = f'\n\nQuestion: "{cleaned_q}"' if cleaned_q else ""
        return f"Hi {safe_name},\n\n{cleaned_msg}{question_line}\n\nBest regards,\nAI Doubt Solver Support Team"

    q_part = f' ("{cleaned_q}")' if cleaned_q else ""
    return (
        f"Hi {safe_name},\n\n"
        f"Sorry for the inconvenience. There was an error on the AI side while answering your question{q_part}. "
        "We are looking into it and will solve it as soon as possible.\n\n"
        "Best regards,\nAI Doubt Solver Support Team"
    )


def send_smtp_email(to_email, subject, body):
    recipient = str(to_email or "").strip()
    if not recipient or "@" not in recipient:
        raise ValueError("Valid student email address is required")

    cfg = get_smtp_config()
    if not cfg["username"] or not cfg["password"]:
        raise RuntimeError("SMTP credentials (MAIL_USERNAME and MAIL_PASSWORD) are not configured")

    msg = EmailMessage()
    msg["Subject"] = str(subject or "Update on Your AI Study Chat Question - AI Doubt Solver").strip()
    msg["From"] = cfg["sender"]
    msg["To"] = recipient
    msg.set_content(str(body or "").strip())

    if cfg["use_ssl"]:
        with smtplib.SMTP_SSL(cfg["host"], cfg["port"], timeout=15) as server:
            server.login(cfg["username"], cfg["password"])
            server.send_message(msg)
    else:
        with smtplib.SMTP(cfg["host"], cfg["port"], timeout=15) as server:
            server.ehlo()
            if cfg["use_tls"]:
                server.starttls()
                server.ehlo()
            server.login(cfg["username"], cfg["password"])
            server.send_message(msg)
