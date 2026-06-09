"""
Notification module.
  icp_score > 85  →  WhatsApp message (immediate hot lead alert)
  icp_score > 70  →  Email (immediate)
  weekly          →  Digest of top new leads + pipeline movement
"""
from __future__ import annotations

import logging
import os
import smtplib
import urllib.parse
from datetime import datetime, timedelta
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText

import httpx
from sqlmodel import Session, select

from config import SCORE_EXCELLENT, SCORE_GOOD
from database import Lead, LeadStatus, engine

logger = logging.getLogger(__name__)

CALLMEBOT_PHONE  = os.getenv("CALLMEBOT_PHONE", "")
CALLMEBOT_APIKEY = os.getenv("CALLMEBOT_APIKEY", "")
GMAIL_USER       = os.getenv("GMAIL_USER", "")
GMAIL_APP_PASS   = os.getenv("GMAIL_APP_PASS", "")
NOTIFY_EMAIL     = os.getenv("NOTIFY_EMAIL", GMAIL_USER)

SCORE_WHATSAPP = 85
SCORE_EMAIL    = 70


def send_whatsapp(message: str) -> bool:
    if not CALLMEBOT_PHONE or not CALLMEBOT_APIKEY:
        logger.warning("[whatsapp] Credentials not set — skipping")
        return False
    encoded = urllib.parse.quote(message)
    url = f"https://api.callmebot.com/whatsapp.php?phone={CALLMEBOT_PHONE}&text={encoded}&apikey={CALLMEBOT_APIKEY}"
    try:
        resp = httpx.get(url, timeout=15)
        return resp.status_code == 200
    except Exception as e:
        logger.error(f"[whatsapp] Failed: {e}")
        return False


def send_email(subject: str, body_html: str) -> bool:
    if not GMAIL_USER or not GMAIL_APP_PASS or not NOTIFY_EMAIL:
        logger.warning("[email] Gmail credentials not set — skipping")
        return False
    msg = MIMEMultipart("alternative")
    msg["Subject"] = subject
    msg["From"]    = GMAIL_USER
    msg["To"]      = NOTIFY_EMAIL
    msg.attach(MIMEText(body_html, "html"))
    try:
        with smtplib.SMTP_SSL("smtp.gmail.com", 465) as smtp:
            smtp.login(GMAIL_USER, GMAIL_APP_PASS)
            smtp.sendmail(GMAIL_USER, NOTIFY_EMAIL, msg.as_string())
        return True
    except Exception as e:
        logger.error(f"[email] Failed: {e}")
        return False


def notify_lead(lead: Lead) -> None:
    """Fire immediate alerts for high-scoring leads."""
    score = lead.icp_score or 0
    if score < SCORE_EMAIL:
        return

    label = "HOT LEAD" if score >= SCORE_WHATSAPP else "Good ICP Match"
    subject = f"[Customer Discovery] {label}: {lead.name} @ {lead.company} — {score}/100"

    if score >= SCORE_WHATSAPP:
        send_whatsapp(
            f"🎯 {label}: {lead.name} @ {lead.company} | ICP {score}/100\n"
            f"{lead.fit_headline or ''}"
        )

    import json
    reasons = json.loads(lead.fit_reasons or "[]")
    questions = json.loads(lead.discovery_questions or "[]")
    qs_html = "".join(f"<li>{q}</li>" for q in questions)

    body = f"""
    <h2>{label}: {lead.name} @ {lead.company}</h2>
    <p><strong>ICP Score:</strong> {score}/100</p>
    <p><strong>Headline:</strong> {lead.fit_headline or '—'}</p>
    <p><strong>Why they fit:</strong></p>
    <ul>{''.join(f'<li>{r}</li>' for r in reasons)}</ul>
    <p><strong>Top discovery questions:</strong></p>
    <ul>{qs_html}</ul>
    <p><a href="http://localhost:8002/lead/{lead.id}">Open in pipeline →</a></p>
    """
    send_email(subject, body)


def send_weekly_report() -> None:
    """Weekly digest: top new leads + pipeline summary."""
    with Session(engine) as session:
        cutoff = datetime.utcnow() - timedelta(days=7)
        new_leads = session.exec(
            select(Lead).where(
                Lead.found_at >= cutoff,
                Lead.icp_score >= SCORE_GOOD,
            )
        ).all()
        new_leads = sorted(new_leads, key=lambda l: l.icp_score or 0, reverse=True)[:10]

        active = session.exec(
            select(Lead).where(
                Lead.status.in_([
                    LeadStatus.CONTACTED, LeadStatus.CALL_SCHEDULED,
                    LeadStatus.CALL_DONE, LeadStatus.QUALIFIED, LeadStatus.PILOT,
                ])
            )
        ).all()

    if not new_leads and not active:
        logger.info("[weekly] Nothing to report")
        return

    rows = "".join(
        f"<tr><td>{l.name}</td><td>{l.company}</td>"
        f"<td>{l.icp_score}</td><td>{l.fit_headline or '—'}</td></tr>"
        for l in new_leads
    )
    pipeline_rows = "".join(
        f"<tr><td>{l.name}</td><td>{l.company}</td><td>{l.status}</td></tr>"
        for l in active
    )

    body = f"""
    <h2>Customer Discovery — Weekly Digest</h2>
    <h3>Top New Leads (last 7 days)</h3>
    <table border="1" cellpadding="4">
      <tr><th>Name</th><th>Company</th><th>Score</th><th>Headline</th></tr>
      {rows}
    </table>
    <h3>Active Pipeline ({len(active)} leads)</h3>
    <table border="1" cellpadding="4">
      <tr><th>Name</th><th>Company</th><th>Status</th></tr>
      {pipeline_rows}
    </table>
    <p><a href="http://localhost:8002">Open pipeline →</a></p>
    """
    send_email("[Customer Discovery] Weekly Digest", body)
    logger.info(f"[weekly] Sent digest: {len(new_leads)} new leads, {len(active)} active")
