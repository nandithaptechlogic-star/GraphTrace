"""CAPTCHA SVG rendering and real Brevo / Gmail SMTP / Twilio SMS delivery helpers."""

from __future__ import annotations

from email.message import EmailMessage
import html
import logging
import secrets
import smtplib
import ssl
from typing import Dict

import httpx

from app.config import Settings

logger = logging.getLogger("cognivex.auth.notifications")

_CAPTCHA_ALPHABET = "23456789ABCDEFGHJKLMNPQRSTUVWXYZ"
_BREVO_API_URL = "https://api.brevo.com/v3/smtp/email"


def generate_captcha_text(length: int = 6) -> str:
    return "".join(secrets.choice(_CAPTCHA_ALPHABET) for _ in range(length))


def render_captcha_svg(code: str) -> str:
    """Render an unambiguous distorted SVG CAPTCHA without leaking the code in readable text tags."""
    width = 210
    height = 64
    lines = []
    for _ in range(4):
        x1 = secrets.randbelow(30)
        y1 = 10 + secrets.randbelow(height - 20)
        cx = 70 + secrets.randbelow(70)
        cy = 5 + secrets.randbelow(height - 10)
        x2 = width - secrets.randbelow(30)
        y2 = 10 + secrets.randbelow(height - 20)
        lines.append(
            f'<path d="M {x1} {y1} Q {cx} {cy} {x2} {y2}" fill="none" stroke="#6366f1" '
            f'stroke-opacity="0.45" stroke-width="1.6" />'
        )

    dots = []
    for _ in range(18):
        dx = 6 + secrets.randbelow(width - 12)
        dy = 6 + secrets.randbelow(height - 12)
        dots.append(f'<circle cx="{dx}" cy="{dy}" r="1.3" fill="#94a3b8" fill-opacity="0.55" />')

    chars = []
    step = 28
    start_x = 24
    palette = ["#e2e8f0", "#a5b4fc", "#34d399", "#fbbf24", "#38bdf8"]
    for idx, ch in enumerate(code):
        x = start_x + idx * step + secrets.randbelow(5) - 2
        y = 40 + secrets.randbelow(8) - 4
        rot = secrets.randbelow(28) - 14
        fill = palette[idx % len(palette)]
        chars.append(
            f'<text x="{x}" y="{y}" fill="{fill}" font-family="ui-monospace, monospace" '
            f'font-size="25" font-weight="700" transform="rotate({rot} {x} {y})">{html.escape(ch)}</text>'
        )

    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" width="{width}" height="{height}" '
        f'role="img" aria-label="Security verification image">'
        f'<rect width="{width}" height="{height}" rx="8" fill="#0f172a" />'
        + "".join(lines)
        + "".join(dots)
        + "".join(chars)
        + "</svg>"
    )


def brevo_is_configured(settings: Settings) -> bool:
    return bool((settings.brevo_api_key or "").strip())


def smtp_is_configured(settings: Settings) -> bool:
    return bool((settings.smtp_user or "").strip() and (settings.smtp_password or "").strip())


def email_delivery_is_configured(settings: Settings) -> bool:
    return brevo_is_configured(settings) or smtp_is_configured(settings)


def twilio_is_configured(settings: Settings) -> bool:
    return bool(
        (settings.twilio_account_sid or "").strip()
        and (settings.twilio_auth_token or "").strip()
        and (settings.twilio_from_number or "").strip()
    )


def _send_email_brevo(
    settings: Settings,
    to_email: str,
    to_name: str,
    subject: str,
    text_body: str,
    html_body: str,
) -> Dict[str, str]:
    api_key = (settings.brevo_api_key or "").strip()
    if not api_key:
        return {
            "status": "not_configured",
            "detail": "Set BREVO_API_KEY and BREVO_SENDER_EMAIL in backend/.env to deliver real emails.",
        }
    sender_email = (settings.brevo_sender_email or settings.smtp_from or settings.smtp_user or "").strip()
    if not sender_email:
        return {
            "status": "failed",
            "detail": "BREVO_API_KEY is set, but BREVO_SENDER_EMAIL is missing in backend/.env. Set a verified Brevo sender address.",
        }
    sender_name = (settings.brevo_sender_name or "GraphTrace").strip() or "GraphTrace"

    try:
        with httpx.Client(timeout=12.0) as client:
            resp = client.post(
                _BREVO_API_URL,
                headers={
                    "api-key": api_key,
                    "Content-Type": "application/json",
                    "Accept": "application/json",
                },
                json={
                    "sender": {"name": sender_name, "email": sender_email},
                    "to": [{"email": to_email, "name": (to_name or to_email).strip()}],
                    "subject": subject,
                    "textContent": text_body,
                    "htmlContent": html_body,
                },
            )
        if 200 <= resp.status_code < 300:
            return {"status": "sent", "detail": f"Email sent to {to_email} via Brevo."}

        err_msg = f"HTTP {resp.status_code}"
        try:
            err_body = resp.json()
            if isinstance(err_body, dict) and err_body.get("message"):
                err_msg = f"HTTP {resp.status_code}: {str(err_body['message'])[:180]}"
        except Exception:
            pass
        logger.warning("Brevo email delivery failed (%s)", err_msg)
        return {
            "status": "failed",
            "detail": f"Brevo email delivery failed ({err_msg}). Verify BREVO_API_KEY and verified BREVO_SENDER_EMAIL.",
        }
    except Exception as exc:
        logger.warning("Brevo email delivery exception (%s)", type(exc).__name__)
        return {
            "status": "failed",
            "detail": f"Brevo email delivery failed ({type(exc).__name__}). Verify network access and BREVO_API_KEY.",
        }


def _send_email_smtp(settings: Settings, to_email: str, subject: str, text_body: str, html_body: str) -> Dict[str, str]:
    if not smtp_is_configured(settings):
        return {
            "status": "not_configured",
            "detail": "Set BREVO_API_KEY and BREVO_SENDER_EMAIL (or SMTP_USER and SMTP_PASSWORD) in backend/.env to deliver real emails.",
        }

    sender = (settings.smtp_from or settings.smtp_user).strip()
    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = f"GraphTrace <{sender}>"
    msg["To"] = to_email
    msg.set_content(text_body)
    msg.add_alternative(html_body, subtype="html")

    try:
        context = ssl.create_default_context()
        with smtplib.SMTP(settings.smtp_host, int(settings.smtp_port), timeout=12) as server:
            server.ehlo()
            server.starttls(context=context)
            server.ehlo()
            server.login(settings.smtp_user.strip(), settings.smtp_password.strip())
            server.send_message(msg)
        return {"status": "sent", "detail": f"Email sent to {to_email} via {settings.smtp_host}."}
    except Exception as exc:
        logger.warning("SMTP delivery failed (%s)", type(exc).__name__)
        return {
            "status": "failed",
            "detail": f"SMTP delivery failed ({type(exc).__name__}). Verify Gmail App Password and SMTP settings.",
        }


def _send_email(
    settings: Settings,
    to_email: str,
    to_name: str,
    subject: str,
    text_body: str,
    html_body: str,
) -> Dict[str, str]:
    if brevo_is_configured(settings):
        return _send_email_brevo(settings, to_email, to_name, subject, text_body, html_body)
    if smtp_is_configured(settings):
        return _send_email_smtp(settings, to_email, subject, text_body, html_body)
    return {
        "status": "not_configured",
        "detail": "Set BREVO_API_KEY and BREVO_SENDER_EMAIL (or SMTP_USER and SMTP_PASSWORD) in backend/.env to deliver real emails.",
    }


def send_verification_email(
    settings: Settings,
    to_email: str,
    username: str,
    role: str,
    code: str,
    ttl_sec: int = 300,
) -> Dict[str, str]:
    safe_user = html.escape(username)
    safe_role = html.escape(role)
    safe_code = html.escape(code)
    ttl_minutes = max(1, round(ttl_sec / 60))
    text_body = (
        f"Hi {username},\n\n"
        f"Your GraphTrace verification code for the {role} account is: {code}\n"
        f"This code expires in {ttl_minutes} minutes and can only be used once.\n\n"
        f"If you did not request this account, you can safely ignore this email."
    )
    html_body = (
        f"<div style='font-family:Segoe UI,sans-serif;max-width:520px;margin:0 auto;padding:20px;background:#0f172a;color:#e2e8f0;border-radius:10px;'>"
        f"<h2 style='margin:0 0 12px;color:#ffffff;'>GraphTrace Account Verification</h2>"
        f"<p style='margin:0 0 12px;'>Hi <strong>{safe_user}</strong>, enter this 6-digit OTP to create your <strong>{safe_role}</strong> account:</p>"
        f"<div style='font-size:28px;font-weight:700;letter-spacing:6px;padding:14px 18px;background:#1e293b;color:#a5b4fc;border-radius:8px;text-align:center;'>{safe_code}</div>"
        f"<p style='margin:14px 0 0;font-size:13px;color:#94a3b8;'>Expires in {ttl_minutes} minutes. Single-use only (max 5 attempts).</p>"
        f"</div>"
    )
    return _send_email(settings, to_email, username, "Your GraphTrace verification code", text_body, html_body)


def send_welcome_email(settings: Settings, to_email: str, username: str, role: str) -> Dict[str, str]:
    safe_user = html.escape(username)
    safe_role = html.escape(role)
    text_body = (
        f"Welcome to GraphTrace, {username}!\n\n"
        f"Your {role} workspace account is now active.\n"
        f"You can sign in to explore Neo4j enterprise knowledge graphs, dependency traces, impact analysis, and plain-English queries.\n\n"
        f"— GraphTrace"
    )
    html_body = (
        f"<div style='font-family:Segoe UI,sans-serif;max-width:520px;margin:0 auto;padding:20px;background:#0f172a;color:#e2e8f0;border-radius:10px;'>"
        f"<h2 style='margin:0 0 12px;color:#ffffff;'>Welcome to GraphTrace</h2>"
        f"<p style='margin:0 0 10px;'>Hi <strong>{safe_user}</strong>, your <strong>{safe_role}</strong> account is active.</p>"
        f"<p style='margin:0 0 10px;'>Sign in to explore COBOL systems, SQL schemas, and polyglot codebases inside the interactive knowledge graph workbench.</p>"
        f"<p style='margin:16px 0 0;font-size:13px;color:#94a3b8;'>— GraphTrace</p>"
        f"</div>"
    )
    return _send_email(settings, to_email, username, f"Welcome to GraphTrace, {username}", text_body, html_body)


def send_verification_sms(settings: Settings, to_phone: str, code: str, ttl_sec: int = 300) -> Dict[str, str]:
    ttl_minutes = max(1, round(ttl_sec / 60))
    if not twilio_is_configured(settings):
        return {
            "status": "not_configured",
            "detail": "Set TWILIO_ACCOUNT_SID, TWILIO_AUTH_TOKEN, and TWILIO_FROM_NUMBER in backend/.env to deliver real SMS OTPs.",
        }

    sid = settings.twilio_account_sid.strip()
    token = settings.twilio_auth_token.strip()
    from_num = settings.twilio_from_number.strip()
    url = f"https://api.twilio.com/2010-04-01/Accounts/{sid}/Messages.json"

    try:
        with httpx.Client(timeout=10.0) as client:
            resp = client.post(
                url,
                auth=(sid, token),
                data={
                    "To": to_phone,
                    "From": from_num,
                    "Body": f"GraphTrace verification code: {code}. Valid for {ttl_minutes} minutes.",
                },
            )
        if 200 <= resp.status_code < 300:
            return {"status": "sent", "detail": f"SMS sent to {to_phone}."}
        return {"status": "failed", "detail": f"SMS gateway returned HTTP {resp.status_code}."}
    except Exception as exc:
        logger.warning("Twilio SMS delivery failed (%s)", type(exc).__name__)
        return {"status": "failed", "detail": f"SMS delivery failed ({type(exc).__name__})."}
