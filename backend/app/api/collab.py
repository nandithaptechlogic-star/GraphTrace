"""API endpoints for opt-in admin-operator linking, share links, silent node edits, and admin-only activity."""

from __future__ import annotations

import hashlib
import json
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field

from app.auth.service import AuthenticatedUser, enforce_project_permission, get_current_user, require_role
from app.collab.store import CollabStore, LinkConflictError, get_collab_store

router = APIRouter(prefix="/api/collab", tags=["collab"])


class LinkRequestPayload(BaseModel):
    operator_username: str = Field(default="", max_length=60)


class AcceptLinkPayload(BaseModel):
    invite_token: Optional[str] = Field(default=None, max_length=128)
    link_id: Optional[str] = Field(default=None, max_length=64)


class ShareLinkPayload(BaseModel):
    node_id: str = Field(..., min_length=1, max_length=300)
    node_label: str = Field(..., min_length=1, max_length=200)
    project_name: str = Field(default="", max_length=80)


class NodeNotePayload(BaseModel):
    note: str = Field(..., max_length=2000)
    project_name: Optional[str] = Field(default=None, max_length=80)


@router.post("/links/request")
def request_operator_link(
    payload: LinkRequestPayload,
    admin: AuthenticatedUser = Depends(require_role("admin")),
    store: CollabStore = Depends(get_collab_store),
):
    return {"link": store.create_link_request(admin.username, payload.operator_username)}


@router.post("/links/accept")
def accept_operator_link(
    payload: AcceptLinkPayload,
    operator: AuthenticatedUser = Depends(require_role("operator")),
    store: CollabStore = Depends(get_collab_store),
):
    try:
        return {"link": store.accept_link(operator.username, payload.invite_token, payload.link_id)}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except LinkConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc


@router.post("/links/{link_id}/decline")
def decline_operator_link(
    link_id: str,
    operator: AuthenticatedUser = Depends(require_role("operator")),
    store: CollabStore = Depends(get_collab_store),
):
    try:
        return store.decline_link(operator.username, link_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("/links/{operator_username}/revoke")
def revoke_operator_link(
    operator_username: str,
    admin: AuthenticatedUser = Depends(require_role("admin")),
    store: CollabStore = Depends(get_collab_store),
):
    try:
        return store.revoke_link(admin.username, operator_username)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("/links")
def list_links(
    user: AuthenticatedUser = Depends(require_role("operator", "admin")),
    store: CollabStore = Depends(get_collab_store),
):
    if user.role == "admin":
        return {"links": store.list_links_for_admin(user.username)}
    return {"links": store.list_links_for_operator(user.username)}


@router.post("/shares")
def create_share_link(
    payload: ShareLinkPayload,
    admin: AuthenticatedUser = Depends(require_role("admin")),
    store: CollabStore = Depends(get_collab_store),
):
    return {"share": store.create_share_link(admin.username, payload.node_id, payload.node_label, payload.project_name)}


@router.get("/shares")
def list_share_links(
    user: AuthenticatedUser = Depends(require_role("viewer", "operator", "admin")),
    store: CollabStore = Depends(get_collab_store),
):
    shares = store.list_share_links(include_revoked=(user.role == "admin"))
    if user.role != "admin" and "*" not in user.allowed_projects:
        allowed = {p.upper() for p in user.allowed_projects}
        shares = [s for s in shares if (s.get("projectName") or "").upper() in allowed]
    return {"shares": shares}


@router.post("/shares/{token}/revoke")
def revoke_share_link(
    token: str,
    admin: AuthenticatedUser = Depends(require_role("admin")),
    store: CollabStore = Depends(get_collab_store),
):
    try:
        return store.revoke_share_link(admin.username, token)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("/shares/{token}/resolve")
def resolve_share_link(
    token: str,
    _user: AuthenticatedUser = Depends(require_role("viewer", "operator", "admin")),
    store: CollabStore = Depends(get_collab_store),
):
    try:
        return {"share": store.resolve_share_link(token)}
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.put("/nodes/{node_id:path}/note")
def update_node_note(
    node_id: str,
    payload: NodeNotePayload,
    user: AuthenticatedUser = Depends(require_role("operator", "admin")),
    store: CollabStore = Depends(get_collab_store),
):
    if user.role == "operator":
        enforce_project_permission(user, payload.project_name)
    return store.save_node_note(user.username, user.role, node_id, payload.note)


@router.get("/nodes/{node_id:path}/note")
def get_node_note(
    node_id: str,
    user: AuthenticatedUser = Depends(require_role("viewer", "operator", "admin")),
    store: CollabStore = Depends(get_collab_store),
):
    if user.role != "admin" and "*" not in user.allowed_projects:
        parts = (node_id or "").split(":")
        proj = parts[1].strip().upper() if len(parts) >= 3 and parts[1].strip() else None
        if not proj:
            raise HTTPException(status_code=403, detail="Project scope is required to read node notes.")
        enforce_project_permission(user, proj)
    return store.get_node_note(node_id)


@router.get("/activity")
def get_admin_activity(
    limit: int = Query(default=100, ge=1, le=500),
    admin: AuthenticatedUser = Depends(require_role("admin")),
    store: CollabStore = Depends(get_collab_store),
):
    return {"events": store.list_admin_activity(admin.username, limit=limit)}


@router.get("/activity/export")
def export_admin_activity(
    limit: int = Query(default=500, ge=1, le=500),
    admin: AuthenticatedUser = Depends(require_role("admin")),
    store: CollabStore = Depends(get_collab_store),
):
    events = store.list_admin_activity(admin.username, limit=limit)
    canonical = json.dumps(events, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return {
        "admin": admin.username,
        "count": len(events),
        "integritySha256": hashlib.sha256(canonical).hexdigest(),
        "events": events,
    }
