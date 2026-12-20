"""Authentication endpoints: login, self-registration with CAPTCHA & verification, logout, and password rotation."""

from __future__ import annotations

import hmac
import logging
import threading
import time
from typing import Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Header
from pydantic import BaseModel, Field

_security_logger = logging.getLogger("cognivex.security")
_LOGIN_WINDOW_SEC = 300.0
_LOGIN_MAX_FAILURES = 5
_login_failures: Dict[str, List[float]] = {}
_login_lock = threading.Lock()


def _check_login_lockout(identifier: str) -> None:
    key = (identifier or "").strip().lower()
    if not key:
        return
    now = time.monotonic()
    cutoff = now - _LOGIN_WINDOW_SEC
    with _login_lock:
        recent = [t for t in _login_failures.get(key, []) if t >= cutoff]
        if len(recent) >= _LOGIN_MAX_FAILURES:
            retry_after = max(1, int(_LOGIN_WINDOW_SEC - (now - recent[0])))
            _security_logger.warning("auth_lockout identifier=%s retry_after=%s", key, retry_after)
            raise HTTPException(
                status_code=429,
                detail=f"Too many failed sign-in attempts. Try again in {retry_after}s.",
                headers={"Retry-After": str(retry_after)},
            )
        if recent:
            _login_failures[key] = recent
        elif key in _login_failures:
            del _login_failures[key]


def _record_login_failure(identifier: str) -> None:
    key = (identifier or "").strip().lower()
    if not key:
        return
    now = time.monotonic()
    cutoff = now - _LOGIN_WINDOW_SEC
    with _login_lock:
        if len(_login_failures) > 1000:
            stale = [k for k, v in _login_failures.items() if not v or v[-1] < cutoff]
            for k in stale:
                del _login_failures[k]
        recent = [t for t in _login_failures.get(key, []) if t >= cutoff]
        recent.append(now)
        _login_failures[key] = recent
    _security_logger.warning("auth_failed identifier=%s failures=%d", key, len(recent))


def _clear_login_failures(identifier: str) -> None:
    key = (identifier or "").strip().lower()
    with _login_lock:
        _login_failures.pop(key, None)

from app.auth.notifications import (
    brevo_is_configured,
    email_delivery_is_configured,
    generate_captcha_text,
    render_captcha_svg,
    send_verification_email,
    send_verification_sms,
    send_welcome_email,
    smtp_is_configured,
    twilio_is_configured,
)
from app.auth.service import AuthStore, AuthenticatedUser, OtpCooldownError, get_auth_store, get_current_user
from app.config import Settings, get_settings

router = APIRouter(prefix="/api/auth", tags=["auth"])


class LoginRequest(BaseModel):
    username: str = Field(..., min_length=1, max_length=120)
    password: str = Field(..., min_length=1, max_length=256)


class ChangePasswordRequest(BaseModel):
    current_password: str = Field(..., min_length=1, max_length=256)
    new_password: str = Field(..., min_length=8, max_length=256)


class SendVerificationRequest(BaseModel):
    username: str = Field(..., min_length=3, max_length=60)
    email: str = Field(default="", max_length=120)
    phone: str = Field(default="", max_length=24)
    role: str = Field(default="viewer", min_length=4, max_length=20)
    password: str = Field(..., min_length=8, max_length=256)
    confirm_password: str = Field(..., min_length=8, max_length=256)
    captcha_id: str = Field(..., min_length=8, max_length=64)
    captcha_answer: str = Field(..., min_length=1, max_length=16)
    accepted_terms: bool = False
    admin_invite_code: str = Field(default="", max_length=128)


class ResendVerificationRequest(BaseModel):
    verification_id: str = Field(..., min_length=8, max_length=64)
    username: str = Field(..., min_length=3, max_length=60)
    email: str = Field(default="", max_length=120)
    phone: str = Field(default="", max_length=24)
    role: str = Field(default="viewer", min_length=4, max_length=20)
    display_name: Optional[str] = Field(default=None, max_length=80)
    admin_invite_code: str = Field(default="", max_length=128)


class RegisterRequest(BaseModel):
    verification_id: str = Field(..., min_length=8, max_length=64)
    verification_code: str = Field(..., min_length=6, max_length=12)
    username: str = Field(..., min_length=3, max_length=60)
    display_name: Optional[str] = Field(default=None, max_length=80)
    email: str = Field(default="", max_length=120)
    phone: str = Field(default="", max_length=24)
    role: str = Field(default="viewer", min_length=4, max_length=20)
    password: str = Field(..., min_length=8, max_length=256)
    confirm_password: str = Field(..., min_length=8, max_length=256)
    accepted_terms: bool = False
    admin_invite_code: str = Field(default="", max_length=128)


def _check_admin_signup_authorization(role: str, invite_code: str, settings: Settings) -> None:
    if role != "admin":
        return
    configured_code = (settings.auth_admin_signup_code or "").strip()
    if not configured_code:
        raise HTTPException(
            status_code=403,
            detail="Administrator self-registration requires AUTH_ADMIN_SIGNUP_CODE in backend/.env, or provisioning by an existing Administrator.",
        )
    if not invite_code or not hmac.compare_digest(invite_code.strip(), configured_code):
        raise HTTPException(status_code=403, detail="Invalid Administrator invite code.")


@router.get("/captcha")
def get_captcha(store: AuthStore = Depends(get_auth_store)):
    answer = generate_captcha_text(6)
    cid = store.create_captcha(answer, ttl_sec=300)
    return {
        "captchaId": cid,
        "svg": render_captcha_svg(answer),
        "expiresIn": 300,
    }


@router.get("/registration-config")
def get_registration_config(settings: Settings = Depends(get_settings)):
    return {
        "emailConfigured": email_delivery_is_configured(settings),
        "brevoConfigured": brevo_is_configured(settings),
        "smtpConfigured": smtp_is_configured(settings),
        "smsConfigured": twilio_is_configured(settings),
        "adminInviteConfigured": bool((settings.auth_admin_signup_code or "").strip()),
        "otpTtlSec": int(settings.otp_ttl_sec),
        "otpMaxAttempts": int(settings.otp_max_attempts),
        "resendCooldownSec": int(settings.otp_resend_cooldown_sec),
        "roles": ["viewer", "operator", "admin"],
    }


def _deliver_otp_channels(
    *,
    settings: Settings,
    store: AuthStore,
    issued: dict,
    username: str,
    display_name: str,
    email: str,
    phone: str,
    role: str,
) -> dict:
    has_email = bool(email)
    has_phone = bool(phone)
    email_ready = email_delivery_is_configured(settings)
    sms_ready = twilio_is_configured(settings)
    can_deliver_live = (has_email and email_ready) or (has_phone and sms_ready)

    if settings.app_env != "local" and not can_deliver_live:
        store.rollback_failed_verification(issued["verificationId"], username, email, phone)
        raise HTTPException(
            status_code=503,
            detail="Email or SMS verification gateway must be configured for the selected contact channel in production.",
        )

    email_result = (
        send_verification_email(
            settings=settings,
            to_email=email,
            username=display_name,
            role=role,
            code=issued["code"],
            ttl_sec=int(settings.otp_ttl_sec),
        )
        if has_email
        else {"status": "skipped", "detail": "No email address provided."}
    )
    sms_result = (
        send_verification_sms(
            settings=settings,
            to_phone=phone,
            code=issued["code"],
            ttl_sec=int(settings.otp_ttl_sec),
        )
        if has_phone
        else {"status": "skipped", "detail": "No phone number provided."}
    )

    if has_email and email_ready and email_result["status"] == "failed":
        store.rollback_failed_verification(issued["verificationId"], username, email, phone)
        raise HTTPException(status_code=502, detail=email_result["detail"])
    if not has_email and has_phone and sms_ready and sms_result["status"] == "failed":
        store.rollback_failed_verification(issued["verificationId"], username, email, phone)
        raise HTTPException(status_code=502, detail=sms_result["detail"])

    sandbox_code = None
    if not can_deliver_live and settings.app_env == "local":
        sandbox_code = issued["code"]

    return {
        "verificationId": issued["verificationId"],
        "expiresIn": issued["expiresIn"],
        "resendCooldownSec": issued["resendCooldownSec"],
        "maxAttempts": int(settings.otp_max_attempts),
        "email": email,
        "phone": phone,
        "emailDelivery": email_result,
        "smsDelivery": sms_result,
        "localSandboxCode": sandbox_code,
    }


@router.post("/send-verification")
def send_verification(
    payload: SendVerificationRequest,
    settings: Settings = Depends(get_settings),
    store: AuthStore = Depends(get_auth_store),
):
    if not payload.accepted_terms:
        raise HTTPException(status_code=400, detail="You must accept the Terms & Conditions to continue.")
    if payload.password != payload.confirm_password:
        raise HTTPException(status_code=400, detail="Password and Confirm Password do not match.")
    _check_admin_signup_authorization(payload.role, payload.admin_invite_code, settings)

    try:
        normalized = store.validate_registration_inputs(
            username=payload.username,
            email=payload.email,
            phone=payload.phone,
            role=payload.role,
        )
        store.verify_and_consume_captcha(payload.captcha_id, payload.captcha_answer)
        issued = store.create_verification_code(
            username=normalized["username"],
            email=normalized["email"],
            phone=normalized["phone"],
            role=normalized["role"],
        )
    except OtpCooldownError as exc:
        raise HTTPException(
            status_code=429,
            detail=str(exc),
            headers={"Retry-After": str(exc.retry_after)},
        ) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    return _deliver_otp_channels(
        settings=settings,
        store=store,
        issued=issued,
        username=normalized["username"],
        display_name=normalized["displayName"],
        email=normalized["email"],
        phone=normalized["phone"],
        role=normalized["role"],
    )


@router.post("/resend-verification")
def resend_verification(
    payload: ResendVerificationRequest,
    settings: Settings = Depends(get_settings),
    store: AuthStore = Depends(get_auth_store),
):
    _check_admin_signup_authorization(payload.role, payload.admin_invite_code, settings)
    try:
        normalized = store.validate_registration_inputs(
            username=payload.username,
            email=payload.email,
            phone=payload.phone,
            role=payload.role,
            display_name=payload.display_name,
        )
        issued = store.resend_verification_code(
            previous_verification_id=payload.verification_id,
            username=normalized["username"],
            email=normalized["email"],
            phone=normalized["phone"],
            role=normalized["role"],
        )
    except OtpCooldownError as exc:
        raise HTTPException(
            status_code=429,
            detail=str(exc),
            headers={"Retry-After": str(exc.retry_after)},
        ) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    return _deliver_otp_channels(
        settings=settings,
        store=store,
        issued=issued,
        username=normalized["username"],
        display_name=normalized["displayName"],
        email=normalized["email"],
        phone=normalized["phone"],
        role=normalized["role"],
    )


@router.post("/register")
def register_account(
    payload: RegisterRequest,
    settings: Settings = Depends(get_settings),
    store: AuthStore = Depends(get_auth_store),
):
    if not payload.accepted_terms:
        raise HTTPException(status_code=400, detail="You must accept the Terms & Conditions before creating an account.")
    if payload.password != payload.confirm_password:
        raise HTTPException(status_code=400, detail="Password and Confirm Password do not match.")
    _check_admin_signup_authorization(payload.role, payload.admin_invite_code, settings)

    try:
        normalized = store.validate_registration_inputs(
            username=payload.username,
            email=payload.email,
            phone=payload.phone,
            role=payload.role,
            display_name=payload.display_name,
        )
        store.verify_and_consume_code(
            verification_id=payload.verification_id,
            username=normalized["username"],
            email=normalized["email"],
            phone=normalized["phone"],
            code=payload.verification_code,
        )
        created = store.create_user(
            username=normalized["username"],
            display_name=normalized["displayName"],
            role=normalized["role"],
            password=payload.password,
            allowed_projects=["*"],
            email=normalized["email"] or None,
            phone=normalized["phone"] or None,
            email_verified=bool(normalized["email"] and email_delivery_is_configured(settings)),
            phone_verified=bool(normalized["phone"] and twilio_is_configured(settings)),
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    welcome_result = (
        send_welcome_email(
            settings=settings,
            to_email=normalized["email"],
            username=normalized["displayName"],
            role=normalized["role"],
        )
        if normalized["email"]
        else {"status": "skipped", "detail": "Phone-only account registered — no email address provided."}
    )

    auth_user = AuthenticatedUser(
        username=created["username"],
        display_name=created["displayName"],
        role=created["role"],
        allowed_projects=created["allowedProjects"],
        email=created.get("email"),
        phone=created.get("phone"),
    )
    return {
        "accessToken": store.issue_token(auth_user),
        "tokenType": "bearer",
        "expiresIn": store.settings.auth_token_ttl_sec,
        "user": auth_user.to_public_dict(),
        "welcomeEmail": welcome_result,
    }


@router.post("/login")
def login(payload: LoginRequest, store: AuthStore = Depends(get_auth_store)):
    _check_login_lockout(payload.username)
    user = store.authenticate(payload.username, payload.password)
    if user is None:
        _record_login_failure(payload.username)
        raise HTTPException(status_code=401, detail="Invalid username/email or password.")
    _clear_login_failures(payload.username)
    token = store.issue_token(user)
    return {
        "accessToken": token,
        "tokenType": "bearer",
        "expiresIn": store.settings.auth_token_ttl_sec,
        "user": user.to_public_dict(),
    }


@router.post("/demo")
def demo_operator_login(
    settings: Settings = Depends(get_settings),
    store: AuthStore = Depends(get_auth_store),
):
    if not settings.auth_demo_viewer_enabled:
        raise HTTPException(status_code=403, detail="Demo operator login is disabled.")
    user_rec = store.get_user("ingestor")
    if not user_rec or user_rec.get("disabled") or user_rec.get("role") != "operator":
        raise HTTPException(status_code=404, detail="Demo operator account is unavailable.")
    operator = AuthenticatedUser(
        username=user_rec["username"],
        display_name=user_rec["displayName"],
        role=user_rec["role"],
        allowed_projects=user_rec["allowedProjects"],
    )
    return {
        "accessToken": store.issue_token(operator),
        "tokenType": "bearer",
        "expiresIn": store.settings.auth_token_ttl_sec,
        "user": operator.to_public_dict(),
    }


@router.post("/logout")
def logout(
    authorization: Optional[str] = Header(default=None, alias="Authorization"),
    user: AuthenticatedUser = Depends(get_current_user),
    store: AuthStore = Depends(get_auth_store),
):
    if user.jti:
        store.revoke_token(user.jti)
    return {"status": "signed_out", "username": user.username}


@router.get("/me")
def me(user: AuthenticatedUser = Depends(get_current_user)):
    return {"user": user.to_public_dict()}


@router.post("/change-password")
def change_password(
    payload: ChangePasswordRequest,
    user: AuthenticatedUser = Depends(get_current_user),
    store: AuthStore = Depends(get_auth_store),
):
    if store.authenticate(user.username, payload.current_password) is None:
        raise HTTPException(status_code=401, detail="Current password is incorrect.")
    try:
        updated = store.update_user(
            username=user.username,
            acting_username=user.username,
            new_password=payload.new_password,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if user.jti:
        store.revoke_token(user.jti)
    fresh = AuthenticatedUser(
        username=updated["username"],
        display_name=updated["displayName"],
        role=updated["role"],
        allowed_projects=updated["allowedProjects"],
    )
    return {
        "status": "password_updated",
        "accessToken": store.issue_token(fresh),
        "user": fresh.to_public_dict(),
    }
