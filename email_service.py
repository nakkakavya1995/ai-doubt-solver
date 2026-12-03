import os
import smtplib
import socket
import ssl
from email.message import EmailMessage
import requests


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


def _send_via_https_api(to_email, subject, body, sender_email):
    webhook_url = (os.getenv("MAIL_WEBHOOK_URL") or "").strip()
    if webhook_url:
        resp = requests.post(
            webhook_url,
            json={"to": to_email, "subject": subject, "body": body, "from": sender_email},
            timeout=10,
        )
        body_lower = (resp.text or "").lstrip().lower()
        if "<!doctype" in body_lower or "<html" in body_lower or "accounts.google.com" in str(resp.url or "").lower():
            raise RuntimeError("Mail webhook returned an HTML/login page. Set Google Apps Script 'Who has access' to 'Anyone' and redeploy.")
        if 200 <= resp.status_code < 300:
            return "webhook"
        raise RuntimeError(f"Mail webhook returned HTTP {resp.status_code}")

    brevo_key = (os.getenv("BREVO_API_KEY") or "").strip()
    if brevo_key:
        sender_addr = sender_email or (os.getenv("BREVO_SENDER_EMAIL") or "").strip()
        if not sender_addr:
            raise ValueError("MAIL_DEFAULT_SENDER or MAIL_USERNAME is required for Brevo")
        resp = requests.post(
            "https://api.brevo.com/v3/smtp/email",
            headers={"api-key": brevo_key, "Content-Type": "application/json"},
            json={
                "sender": {"name": "AI Doubt Solver Support", "email": sender_addr},
                "to": [{"email": to_email}],
                "subject": subject,
                "textContent": body,
            },
            timeout=10,
        )
        if 200 <= resp.status_code < 300:
            return "brevo"
        raise RuntimeError(f"Brevo API error ({resp.status_code}): {resp.text[:180]}")

    resend_key = (os.getenv("RESEND_API_KEY") or "").strip()
    if resend_key:
        sender_addr = (os.getenv("RESEND_FROM") or sender_email or "onboarding@resend.dev").strip()
        resp = requests.post(
            "https://api.resend.com/emails",
            headers={"Authorization": f"Bearer {resend_key}", "Content-Type": "application/json"},
            json={
                "from": sender_addr,
                "to": [to_email],
                "subject": subject,
                "text": body,
            },
            timeout=10,
        )
        if 200 <= resp.status_code < 300:
            return "resend"
        raise RuntimeError(f"Resend API error ({resp.status_code}): {resp.text[:180]}")

    sendgrid_key = (os.getenv("SENDGRID_API_KEY") or "").strip()
    if sendgrid_key:
        if not sender_email:
            raise ValueError("MAIL_DEFAULT_SENDER or MAIL_USERNAME is required for SendGrid")
        resp = requests.post(
            "https://api.sendgrid.com/v3/mail/send",
            headers={"Authorization": f"Bearer {sendgrid_key}", "Content-Type": "application/json"},
            json={
                "personalizations": [{"to": [{"email": to_email}]}],
                "from": {"email": sender_email},
                "subject": subject,
                "content": [{"type": "text/plain", "value": body}],
            },
            timeout=10,
        )
        if 200 <= resp.status_code < 300:
            return "sendgrid"
        raise RuntimeError(f"SendGrid API error ({resp.status_code}): {resp.text[:180]}")

    return None


def _resolve_ipv4_hosts(host, port):
    try:
        infos = socket.getaddrinfo(host, port, socket.AF_INET, socket.SOCK_STREAM)
        ips = []
        for item in infos:
            ip = item[4][0]
            if ip not in ips:
                ips.append(ip)
        return ips[:2] if ips else [host]
    except OSError:
        return [host]


def _deliver_via_smtp_attempt(host, ip_addr, port, use_ssl, use_tls, username, password, msg):
    ctx = ssl.create_default_context()
    server = smtplib.SMTP_SSL(timeout=4, context=ctx) if use_ssl else smtplib.SMTP(timeout=4)
    server._host = host
    try:
        server.connect(ip_addr, port)
        server.ehlo()
        if not use_ssl and use_tls:
            server.starttls(context=ctx)
            server.ehlo()
        server.login(username, password)
        server.send_message(msg)
    finally:
        try:
            server.quit()
        except Exception:
            try:
                server.close()
            except Exception:
                pass


def send_smtp_email(to_email, subject, body):
    recipient = str(to_email or "").strip()
    if not recipient or "@" not in recipient:
        raise ValueError("Valid student email address is required")

    cfg = get_smtp_config()
    subj_str = str(subject or "Update on Your AI Study Chat Question - AI Doubt Solver").strip()
    body_str = str(body or "").strip()

    provider = _send_via_https_api(recipient, subj_str, body_str, cfg["sender"])
    if provider:
        return provider

    if not cfg["username"] or not cfg["password"]:
        raise RuntimeError("SMTP credentials (MAIL_USERNAME and MAIL_PASSWORD) are not configured")

    msg = EmailMessage()
    msg["Subject"] = subj_str
    msg["From"] = cfg["sender"]
    msg["To"] = recipient
    msg.set_content(body_str)

    attempts = [(cfg["port"], cfg["use_ssl"], cfg["use_tls"])]
    if cfg["port"] == 587:
        attempts.append((465, True, False))
    elif cfg["port"] == 465:
        attempts.append((587, False, True))

    last_os_err = None
    for port, use_ssl, use_tls in attempts:
        for ip_addr in _resolve_ipv4_hosts(cfg["host"], port):
            try:
                _deliver_via_smtp_attempt(
                    cfg["host"],
                    ip_addr,
                    port,
                    use_ssl,
                    use_tls,
                    cfg["username"],
                    cfg["password"],
                    msg,
                )
                return f"smtp:{port}"
            except smtplib.SMTPAuthenticationError:
                raise
            except (OSError, smtplib.SMTPException) as exc:
                last_os_err = exc

    if last_os_err:
        raise last_os_err
    return "smtp"
