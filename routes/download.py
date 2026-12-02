import html
import io
import re
import fitz
from flask import Blueprint, jsonify, request, Response
from db import clean_doc, doubts_col
from routes.helpers import get_doubt_filter

download_bp = Blueprint("download", __name__)


def safe_filename(title):
    cleaned = re.sub(r"[^A-Za-z0-9._-]+", "-", str(title or "doubt-solution")).strip("-._")
    if not cleaned:
        cleaned = "doubt-solution"
    return f"{cleaned[:64]}.pdf"


def format_multiline(text):
    escaped = html.escape(str(text or "").strip())
    return escaped.replace("\n", "<br/>")


def build_doubt_pdf_html(doubt):
    title = html.escape(str(doubt.get("title") or "Doubt Solution"))
    subject = html.escape(str(doubt.get("subject") or "General"))
    level = html.escape(str(doubt.get("explanation_level") or "Standard").upper())
    created_at = html.escape(str(doubt.get("created_at") or "")[:10])
    question_html = format_multiline(doubt.get("question") or "")

    code_snippet = str(doubt.get("code_snippet") or "").strip()
    code_lang = html.escape(str(doubt.get("code_language") or "Code"))
    code_html = ""
    if code_snippet:
        code_html = f'<div class="section-label">Submitted {code_lang}</div><pre class="code-box">{html.escape(code_snippet)}</pre>'

    solution = doubt.get("solution") if isinstance(doubt.get("solution"), dict) else {}
    summary = str(solution.get("summary") or "").strip()
    summary_html = ""
    if summary:
        summary_html = f'<div class="summary-box"><div class="box-title">Quick Summary</div><p>{format_multiline(summary)}</p></div>'

    steps = solution.get("steps") if isinstance(solution.get("steps"), list) else []
    steps_parts = []
    for idx, step in enumerate(steps, start=1):
        if not isinstance(step, dict):
            continue
        num = html.escape(str(step.get("step_number") or idx))
        step_title = html.escape(str(step.get("title") or f"Step {idx}"))
        step_content = format_multiline(step.get("content") or "")
        steps_parts.append(
            f'<div class="step-card"><div class="step-title">Step {num}: {step_title}</div><p>{step_content}</p></div>'
        )
    steps_html = "".join(steps_parts)

    code_correction = str(solution.get("code_correction") or "").strip()
    correction_html = ""
    if code_correction:
        correction_html = f'<div class="section-label">Corrected Code</div><pre class="code-box">{html.escape(code_correction)}</pre>'

    final_answer = str(solution.get("final_answer") or "").strip()
    final_html = ""
    if final_answer:
        final_html = f'<div class="final-box"><div class="box-title">Final Answer</div><p>{format_multiline(final_answer)}</p></div>'

    key_takeaway = str(solution.get("key_takeaway") or "").strip()
    takeaway_html = ""
    if key_takeaway:
        takeaway_html = f'<div class="takeaway-box"><div class="box-title">Key Takeaway</div><p>{format_multiline(key_takeaway)}</p></div>'

    review = doubt.get("teacher_review") if isinstance(doubt.get("teacher_review"), dict) else {}
    review_html = ""
    if review.get("reviewed"):
        teacher_name = html.escape(str(review.get("teacher_name") or "Faculty"))
        note = format_multiline(review.get("note") or "Approved")
        review_html = f'<div class="review-box"><div class="box-title">Teacher Review ({teacher_name})</div><p>{note}</p></div>'

    follow_ups = doubt.get("follow_ups") if isinstance(doubt.get("follow_ups"), list) else []
    followup_parts = []
    for msg in follow_ups:
        if not isinstance(msg, dict):
            continue
        sender = html.escape(str(msg.get("sender") or "user").upper())
        text = format_multiline(msg.get("text") or "")
        if text:
            followup_parts.append(f'<div class="followup-item"><b>{sender}:</b> {text}</div>')
    followups_html = ""
    if followup_parts:
        followups_html = f'<div class="section-heading">Follow-up Discussion</div>{"".join(followup_parts)}'

    meta_line = f"{subject}  |  {level}"
    if created_at:
        meta_line = f"{meta_line}  |  {created_at}"

    return f"""<!DOCTYPE html>
<html>
<head>
<meta charset="utf-8" />
<style>
  body {{ font-family: Helvetica, Arial, sans-serif; color: #1e293b; font-size: 10.5pt; line-height: 1.5; }}
  .brand {{ font-size: 9pt; color: #0284c7; font-weight: bold; margin-bottom: 4pt; }}
  h1 {{ font-size: 16pt; color: #0f172a; margin: 0 0 4pt 0; }}
  .meta {{ font-size: 9pt; color: #64748b; margin-bottom: 12pt; }}
  .question-box {{ background-color: #f8fafc; border: 1px solid #cbd5e1; padding: 10pt; margin-bottom: 12pt; }}
  .summary-box {{ background-color: #eff6ff; border-left: 3pt solid #0284c7; padding: 9pt 10pt; margin-bottom: 12pt; }}
  .final-box {{ background-color: #f0fdf4; border: 1px solid #86efac; padding: 10pt; margin: 10pt 0; }}
  .takeaway-box {{ background-color: #fffbeb; border: 1px solid #fcd34d; padding: 10pt; margin: 10pt 0; }}
  .review-box {{ background-color: #f5f3ff; border: 1px solid #c4b5fd; padding: 10pt; margin: 10pt 0; }}
  .section-heading {{ font-size: 12.5pt; font-weight: bold; color: #0f172a; margin: 14pt 0 8pt 0; border-bottom: 1px solid #e2e8f0; padding-bottom: 3pt; }}
  .section-label {{ font-size: 9.5pt; font-weight: bold; color: #475569; margin: 8pt 0 4pt 0; }}
  .box-title {{ font-size: 10pt; font-weight: bold; color: #0f172a; margin-bottom: 4pt; }}
  .step-card {{ border: 1px solid #e2e8f0; padding: 9pt 10pt; margin-bottom: 8pt; }}
  .step-title {{ font-size: 10.5pt; font-weight: bold; color: #0284c7; margin-bottom: 4pt; }}
  .code-box {{ background-color: #f1f5f9; border: 1px solid #cbd5e1; padding: 8pt; font-family: Courier, monospace; font-size: 9pt; white-space: pre-wrap; }}
  .followup-item {{ margin-bottom: 6pt; padding: 6pt 8pt; background-color: #f8fafc; border: 1px solid #e2e8f0; }}
  p {{ margin: 0 0 4pt 0; }}
</style>
</head>
<body>
  <div class="brand">AcadAI Doubt Solver</div>
  <h1>{title}</h1>
  <div class="meta">{meta_line}</div>
  <div class="question-box">
    <div class="box-title">Question</div>
    <p>{question_html}</p>
  </div>
  {code_html}
  {summary_html}
  <div class="section-heading">AI Step-by-Step Solution</div>
  {steps_html}
  {correction_html}
  {final_html}
  {takeaway_html}
  {review_html}
  {followups_html}
</body>
</html>"""


def render_doubt_pdf_bytes(doubt):
    pdf_html = build_doubt_pdf_html(doubt)
    buffer = io.BytesIO()
    writer = fitz.DocumentWriter(buffer)
    story = fitz.Story(pdf_html)
    mediabox = fitz.paper_rect("a4")
    where = mediabox + (36, 36, -36, -36)
    more = True
    while more:
        dev = writer.begin_page(mediabox)
        more, _ = story.place(where)
        story.draw(dev, None)
        writer.end_page()
    writer.close()
    return buffer.getvalue()


@download_bp.route("/api/doubts/<doubt_id>/download", methods=["GET", "POST"])
def download_doubt_pdf(doubt_id):
    doc = doubts_col.find_one(get_doubt_filter(doubt_id))
    doubt = clean_doc(doc) if doc else None
    if not doubt and request.method == "POST":
        payload = request.get_json(silent=True) or {}
        candidate = payload.get("doubt") if isinstance(payload.get("doubt"), dict) else payload
        if isinstance(candidate, dict) and (candidate.get("question") or candidate.get("title")):
            doubt = candidate
    if not doubt:
        return jsonify({"error": "Doubt not found"}), 404

    pdf_bytes = render_doubt_pdf_bytes(doubt)
    filename = safe_filename(doubt.get("title") or doubt_id)
    resp = Response(pdf_bytes, mimetype="application/pdf")
    resp.headers["Content-Disposition"] = f'attachment; filename="{filename}"'
    return resp
