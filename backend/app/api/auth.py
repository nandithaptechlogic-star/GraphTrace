"""Authentication endpoints: login, logout, session identity, and password rotation."""

from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Header
from pydantic import BaseModel, Field

from app.auth.service import AuthStore, AuthenticatedUser, get_auth_store, get_current_user
from app.config import Settings, get_settings

router = APIRouter(prefix="/api/auth", tags=["auth"])


class LoginRequest(BaseModel):
    username: str = Field(..., min_length=1, max_length=60)
    password: str = Field(..., min_length=1, max_length=256)


class ChangePasswordRequest(BaseModel):
    current_password: str = Field(..., min_length=1, max_length=256)
    new_password: str = Field(..., min_length=8, max_length=256)


@router.post("/login")
def login(payload: LoginRequest, store: AuthStore = Depends(get_auth_store)):
    user = store.authenticate(payload.username, payload.password)
    if user is None:
        raise HTTPException(status_code=401, detail="Invalid username or password.")
    token = store.issue_token(user)
    return {
        "accessToken": token,
        "tokenType": "bearer",
        "expiresIn": store.settings.auth_token_ttl_sec,
        "user": user.to_public_dict(),
    }


@router.post("/demo")
def demo_viewer_login(
    settings: Settings = Depends(get_settings),
    store: AuthStore = Depends(get_auth_store),
):
    if not settings.auth_demo_viewer_enabled:
        raise HTTPException(status_code=403, detail="Read-only demo viewer login is disabled.")
    user_rec = store.get_user("explorer")
    if not user_rec or user_rec.get("disabled") or user_rec.get("role") != "viewer":
        raise HTTPException(status_code=404, detail="Read-only demo viewer account is unavailable.")
    viewer = AuthenticatedUser(
        username=user_rec["username"],
        display_name=user_rec["displayName"],
        role=user_rec["role"],
        allowed_projects=user_rec["allowedProjects"],
    )
    return {
        "accessToken": store.issue_token(viewer),
        "tokenType": "bearer",
        "expiresIn": store.settings.auth_token_ttl_sec,
        "user": viewer.to_public_dict(),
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
