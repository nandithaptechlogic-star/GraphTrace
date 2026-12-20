"""SQLite-backed opt-in admin-operator linking, share links, silent node edits, and admin-only activity."""

from __future__ import annotations

from contextlib import closing, contextmanager
from functools import lru_cache
from pathlib import Path
import secrets
import sqlite3
import threading
import time
from typing import Any, Dict, Iterator, List, Optional

from fastapi import Depends

from app.config import Settings, get_settings


class LinkConflictError(Exception):
    """Raised when an operator tries to link to a second admin while already linked."""


class CollabStore:
    """Thread-safe SQLite store for links, shares, silent node edits, and private admin activity."""

    def __init__(self, db_path: str) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._init_db()

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        with closing(sqlite3.connect(str(self.db_path), timeout=10.0)) as conn:
            conn.row_factory = sqlite3.Row
            with conn:
                yield conn

    def _init_db(self) -> None:
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS admin_operator_links (
                    id TEXT PRIMARY KEY,
                    admin_username TEXT NOT NULL,
                    operator_username TEXT NOT NULL,
                    status TEXT NOT NULL,
                    invite_token TEXT UNIQUE,
                    created_at INTEGER NOT NULL,
                    updated_at INTEGER NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS share_links (
                    token TEXT PRIMARY KEY,
                    node_id TEXT NOT NULL,
                    node_label TEXT NOT NULL,
                    project_name TEXT NOT NULL DEFAULT '',
                    created_by TEXT NOT NULL,
                    created_at INTEGER NOT NULL,
                    revoked INTEGER NOT NULL DEFAULT 0
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS node_edits (
                    node_id TEXT PRIMARY KEY,
                    note TEXT NOT NULL,
                    updated_at INTEGER NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS activity_events (
                    id TEXT PRIMARY KEY,
                    admin_username TEXT NOT NULL,
                    actor TEXT NOT NULL,
                    role TEXT NOT NULL,
                    action TEXT NOT NULL,
                    target TEXT NOT NULL,
                    silent INTEGER NOT NULL DEFAULT 0,
                    created_at INTEGER NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE INDEX IF NOT EXISTS idx_activity_admin_created_at
                ON activity_events(admin_username, created_at DESC)
                """
            )
            conn.commit()

    # --- Opt-in Admin-Operator Linking ---

    def create_link_request(self, admin_username: str, operator_username: str = "") -> Dict[str, Any]:
        now = int(time.time())
        link_id = f"lnk-{secrets.token_hex(6)}"
        invite_token = f"inv-{secrets.token_urlsafe(18)}"
        op_norm = (operator_username or "").strip().lower()
        with self._lock, self._connect() as conn:
            if op_norm:
                existing = conn.execute(
                    "SELECT * FROM admin_operator_links WHERE admin_username = ? AND operator_username = ? AND status IN ('pending', 'linked')",
                    (admin_username, op_norm),
                ).fetchone()
                if existing:
                    return dict(existing)
            conn.execute(
                """
                INSERT INTO admin_operator_links (id, admin_username, operator_username, status, invite_token, created_at, updated_at)
                VALUES (?, ?, ?, 'pending', ?, ?, ?)
                """,
                (link_id, admin_username, op_norm, invite_token, now, now),
            )
            conn.commit()
            row = conn.execute("SELECT * FROM admin_operator_links WHERE id = ?", (link_id,)).fetchone()
        return dict(row)

    def accept_link(self, operator_username: str, invite_token: Optional[str] = None, link_id: Optional[str] = None) -> Dict[str, Any]:
        now = int(time.time())
        op_norm = operator_username.strip().lower()
        with self._lock, self._connect() as conn:
            if invite_token:
                row = conn.execute(
                    "SELECT * FROM admin_operator_links WHERE invite_token = ? AND status = 'pending'",
                    (invite_token.strip(),),
                ).fetchone()
            elif link_id:
                row = conn.execute(
                    "SELECT * FROM admin_operator_links WHERE id = ? AND status = 'pending'",
                    (link_id.strip(),),
                ).fetchone()
            else:
                raise ValueError("Provide either invite_token or link_id to accept a link request.")
            if not row:
                raise KeyError("Pending link request or invite token not found.")
            target_op = (row["operator_username"] or "").strip().lower()
            if target_op and target_op != op_norm:
                raise PermissionError("This link request is assigned to a different operator account.")
            # Strict 1-Admin -> Many-Operators: an operator may be linked to AT MOST ONE admin at a time.
            existing_link = conn.execute(
                "SELECT admin_username FROM admin_operator_links WHERE operator_username = ? AND status = 'linked'",
                (op_norm,),
            ).fetchone()
            if existing_link and existing_link["admin_username"] != row["admin_username"]:
                raise LinkConflictError(
                    "This operator is already linked to another admin. An operator can only be linked to one admin at a time."
                )
            conn.execute(
                """
                UPDATE admin_operator_links
                SET operator_username = ?, status = 'linked', invite_token = NULL, updated_at = ?
                WHERE id = ?
                """,
                (op_norm, now, row["id"]),
            )
            conn.execute(
                """
                INSERT INTO activity_events (id, admin_username, actor, role, action, target, silent, created_at)
                VALUES (?, ?, ?, 'operator', 'Accepted opt-in admin link', ?, 0, ?)
                """,
                (f"evt-{secrets.token_hex(6)}", row["admin_username"], op_norm, row["id"], now),
            )
            conn.commit()
            updated = conn.execute("SELECT * FROM admin_operator_links WHERE id = ?", (row["id"],)).fetchone()
        return dict(updated)

    def decline_link(self, operator_username: str, link_id: str) -> Dict[str, Any]:
        now = int(time.time())
        op_norm = operator_username.strip().lower()
        with self._lock, self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM admin_operator_links WHERE id = ? AND operator_username = ? AND status = 'pending'",
                (link_id.strip(), op_norm),
            ).fetchone()
            if not row:
                raise KeyError("Pending link request not found.")
            conn.execute(
                "UPDATE admin_operator_links SET status = 'declined', invite_token = NULL, updated_at = ? WHERE id = ?",
                (now, row["id"]),
            )
            conn.commit()
            return {"id": row["id"], "status": "declined"}

    def revoke_link(self, admin_username: str, operator_username: str) -> Dict[str, Any]:
        now = int(time.time())
        op_norm = operator_username.strip().lower()
        with self._lock, self._connect() as conn:
            cur = conn.execute(
                """
                UPDATE admin_operator_links
                SET status = 'revoked', invite_token = NULL, updated_at = ?
                WHERE admin_username = ? AND operator_username = ? AND status IN ('pending', 'linked')
                """,
                (now, admin_username, op_norm),
            )
            conn.commit()
            if cur.rowcount == 0:
                raise KeyError(f"No active link found for operator '{op_norm}'.")
        return {"operatorUsername": op_norm, "status": "revoked"}

    def list_links_for_admin(self, admin_username: str) -> List[Dict[str, Any]]:
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                "SELECT id, admin_username, operator_username, status, invite_token, created_at, updated_at FROM admin_operator_links WHERE admin_username = ? ORDER BY updated_at DESC",
                (admin_username,),
            ).fetchall()
        return [dict(r) for r in rows]

    def list_links_for_operator(self, operator_username: str) -> List[Dict[str, Any]]:
        op_norm = operator_username.strip().lower()
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                "SELECT id, admin_username, status, created_at, updated_at FROM admin_operator_links WHERE operator_username = ? ORDER BY updated_at DESC",
                (op_norm,),
            ).fetchall()
        return [dict(r) for r in rows]

    def get_linked_admins(self, operator_username: str) -> List[str]:
        op_norm = operator_username.strip().lower()
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                "SELECT admin_username FROM admin_operator_links WHERE operator_username = ? AND status = 'linked'",
                (op_norm,),
            ).fetchall()
        return [r["admin_username"] for r in rows]

    # --- Share Links ---

    def create_share_link(self, admin_username: str, node_id: str, node_label: str, project_name: str = "") -> Dict[str, Any]:
        now = int(time.time())
        token = f"shr-{secrets.token_urlsafe(16)}"
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                INSERT INTO share_links (token, node_id, node_label, project_name, created_by, created_at, revoked)
                VALUES (?, ?, ?, ?, ?, ?, 0)
                """,
                (token, node_id.strip(), node_label.strip(), (project_name or "").strip().upper(), admin_username, now),
            )
            conn.commit()
        return {
            "token": token,
            "nodeId": node_id.strip(),
            "nodeLabel": node_label.strip(),
            "projectName": (project_name or "").strip().upper(),
            "revoked": False,
            "createdAt": now,
        }

    def list_share_links(self, include_revoked: bool = False) -> List[Dict[str, Any]]:
        with self._lock, self._connect() as conn:
            sql = (
                "SELECT token, node_id, node_label, project_name, created_at, revoked FROM share_links ORDER BY created_at DESC"
                if include_revoked
                else "SELECT token, node_id, node_label, project_name, created_at, revoked FROM share_links WHERE revoked = 0 ORDER BY created_at DESC"
            )
            rows = conn.execute(sql).fetchall()
        return [
            {
                "token": r["token"],
                "nodeId": r["node_id"],
                "nodeLabel": r["node_label"],
                "projectName": r["project_name"],
                "revoked": bool(r["revoked"]),
                "createdAt": r["created_at"],
            }
            for r in rows
        ]

    def resolve_share_link(self, token: str) -> Dict[str, Any]:
        with self._lock, self._connect() as conn:
            row = conn.execute(
                "SELECT token, node_id, node_label, project_name, revoked FROM share_links WHERE token = ?",
                (token.strip(),),
            ).fetchone()
        if not row or bool(row["revoked"]):
            raise KeyError("Share link not found or has been revoked.")
        # Never leak created_by or internal audit metadata to non-admins.
        return {
            "token": row["token"],
            "nodeId": row["node_id"],
            "nodeLabel": row["node_label"],
            "projectName": row["project_name"],
        }

    def revoke_share_link(self, admin_username: str, token: str) -> Dict[str, Any]:
        with self._lock, self._connect() as conn:
            cur = conn.execute(
                "UPDATE share_links SET revoked = 1 WHERE token = ? AND created_by = ?",
                (token.strip(), admin_username),
            )
            conn.commit()
            if cur.rowcount == 0:
                raise KeyError("Share link not found.")
        return {"token": token.strip(), "revoked": True}

    # --- Node Note Edits (Silent for Admin) & Admin-Only Activity ---

    def save_node_note(self, actor: str, role: str, node_id: str, note: str) -> Dict[str, Any]:
        now = int(time.time())
        clean_id = node_id.strip()
        clean_note = (note or "").strip()[:2000]
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                INSERT INTO node_edits (node_id, note, updated_at)
                VALUES (?, ?, ?)
                ON CONFLICT(node_id) DO UPDATE SET note = excluded.note, updated_at = excluded.updated_at
                """,
                (clean_id, clean_note, now),
            )
            if role == "admin":
                # Silent admin edit: recorded strictly in admin-only activity feed; zero metadata on node response.
                conn.execute(
                    """
                    INSERT INTO activity_events (id, admin_username, actor, role, action, target, silent, created_at)
                    VALUES (?, ?, ?, 'admin', 'Silent edit (hidden from non-admins)', ?, 1, ?)
                    """,
                    (f"evt-{secrets.token_hex(6)}", actor, actor, clean_id, now),
                )
            elif role == "operator":
                linked_rows = conn.execute(
                    "SELECT admin_username FROM admin_operator_links WHERE operator_username = ? AND status = 'linked'",
                    (actor.strip().lower(),),
                ).fetchall()
                for lr in linked_rows:
                    conn.execute(
                        """
                        INSERT INTO activity_events (id, admin_username, actor, role, action, target, silent, created_at)
                        VALUES (?, ?, ?, 'operator', 'Updated node note', ?, 0, ?)
                        """,
                        (f"evt-{secrets.token_hex(6)}", lr["admin_username"], actor.strip().lower(), clean_id, now),
                    )
            conn.commit()
        return {"nodeId": clean_id, "note": clean_note}

    def get_node_note(self, node_id: str) -> Dict[str, Any]:
        with self._lock, self._connect() as conn:
            row = conn.execute("SELECT node_id, note FROM node_edits WHERE node_id = ?", (node_id.strip(),)).fetchone()
        # Strictly strip updated_at / updatedBy / silent flags from response.
        return {"nodeId": node_id.strip(), "note": row["note"] if row else ""}

    def list_admin_activity(self, admin_username: str, limit: int = 100) -> List[Dict[str, Any]]:
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                """
                SELECT id, actor, role, action, target, silent, created_at
                FROM activity_events
                WHERE admin_username = ?
                ORDER BY created_at DESC
                LIMIT ?
                """,
                (admin_username, max(1, min(limit, 500))),
            ).fetchall()
        return [
            {
                "id": r["id"],
                "actor": r["actor"],
                "role": r["role"],
                "action": r["action"],
                "target": r["target"],
                "silent": bool(r["silent"]),
                "createdAt": r["created_at"],
            }
            for r in rows
        ]


@lru_cache
def _cached_collab_store(db_path: str) -> CollabStore:
    return CollabStore(db_path)


def get_collab_store(settings: Settings = Depends(get_settings)) -> CollabStore:
    return _cached_collab_store(str(settings.auth_db_path))
