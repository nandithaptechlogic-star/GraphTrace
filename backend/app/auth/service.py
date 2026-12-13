"""SQLite-backed RBAC user store, PBKDF2 password hashing, JWT tokens, and FastAPI dependencies."""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
import hashlib
import hmac
import json
from pathlib import Path
import re
import secrets
import sqlite3
import threading
import time
from typing import Any, Callable, Dict, List, Optional
import uuid

from fastapi import Depends, HTTPException, Header
import jwt

from app.config import Settings, get_settings

VALID_ROLES = ("viewer", "operator", "admin")

ROLE_PERMISSIONS: Dict[str, List[str]] = {
    "viewer": ["graph:read", "impact:read", "ai:query"],
    "operator": ["graph:read", "impact:read", "ai:query", "ingest:write", "project:delete"],
    "admin": [
        "graph:read",
        "impact:read",
        "ai:query",
        "ingest:write",
        "project:delete",
        "admin:users",
        "admin:connection",
        "admin:system",
    ],
}

USERNAME_RE = re.compile(r"^[a-zA-Z0-9_.\-]{3,40}$")
PBKDF2_ITERS = 240_000


def hash_password(password: str) -> str:
    if not password or len(password) < 8:
        raise ValueError("Password must be at least 8 characters long.")
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, PBKDF2_ITERS)
    return f"pbkdf2_sha256${PBKDF2_ITERS}${salt.hex()}${digest.hex()}"


def verify_password(password: str, encoded: str) -> bool:
    try:
        scheme, iters_s, salt_hex, expected_hex = encoded.split("$", 3)
        if scheme != "pbkdf2_sha256":
            return False
        iters = int(iters_s)
        salt = bytes.fromhex(salt_hex)
        expected = bytes.fromhex(expected_hex)
    except (ValueError, TypeError):
        return False
    candidate = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iters)
    return hmac.compare_digest(candidate, expected)


@dataclass
class AuthenticatedUser:
    username: str
    display_name: str
    role: str
    allowed_projects: List[str]
    jti: Optional[str] = None

    @property
    def permissions(self) -> List[str]:
        return ROLE_PERMISSIONS.get(self.role, [])

    def to_public_dict(self) -> Dict[str, Any]:
        return {
            "username": self.username,
            "displayName": self.display_name,
            "role": self.role,
            "allowedProjects": self.allowed_projects,
            "permissions": self.permissions,
        }


class AuthStore:
    """Thread-safe SQLite user, role, and token-revocation persistence."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.db_path = Path(settings.auth_db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._init_db()
        self._bootstrap_default_users()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path), timeout=10.0)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self) -> None:
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS users (
                    username TEXT PRIMARY KEY,
                    display_name TEXT NOT NULL,
                    role TEXT NOT NULL,
                    allowed_projects TEXT NOT NULL,
                    password_hash TEXT NOT NULL,
                    disabled INTEGER NOT NULL DEFAULT 0,
                    created_at INTEGER NOT NULL,
                    updated_at INTEGER NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS revoked_tokens (
                    jti TEXT PRIMARY KEY,
                    exp INTEGER NOT NULL
                )
                """
            )
            conn.commit()

    def _bootstrap_default_users(self) -> None:
        now = int(time.time())
        with self._lock, self._connect() as conn:
            cnt = conn.execute("SELECT COUNT(*) AS cnt FROM users").fetchone()["cnt"]
            if cnt > 0:
                return
            defaults = [
                ("explorer", "Explorer (Viewer)", "viewer", ["*"], self.settings.auth_bootstrap_viewer_password),
                ("ingestor", "Pipeline Operator", "operator", ["*"], self.settings.auth_bootstrap_operator_password),
                ("admin", "System Administrator", "admin", ["*"], self.settings.auth_bootstrap_admin_password),
            ]
            for uname, dname, role, projects, raw_pw in defaults:
                conn.execute(
                    """
                    INSERT INTO users (username, display_name, role, allowed_projects, password_hash, disabled, created_at, updated_at)
                    VALUES (?, ?, ?, ?, ?, 0, ?, ?)
                    """,
                    (uname, dname, role, json.dumps(projects), hash_password(raw_pw), now, now),
                )
            conn.commit()

    def _row_to_dict(self, row: sqlite3.Row) -> Dict[str, Any]:
        return {
            "username": row["username"],
            "displayName": row["display_name"],
            "role": row["role"],
            "allowedProjects": json.loads(row["allowed_projects"]),
            "permissions": ROLE_PERMISSIONS.get(row["role"], []),
            "disabled": bool(row["disabled"]),
            "createdAt": row["created_at"],
            "updatedAt": row["updated_at"],
        }

    def authenticate(self, username: str, password: str) -> Optional[AuthenticatedUser]:
        uname = (username or "").strip().lower()
        with self._lock, self._connect() as conn:
            row = conn.execute("SELECT * FROM users WHERE lower(username) = ?", (uname,)).fetchone()
        if not row or bool(row["disabled"]):
            return None
        if not verify_password(password, row["password_hash"]):
            return None
        return AuthenticatedUser(
            username=row["username"],
            display_name=row["display_name"],
            role=row["role"],
            allowed_projects=json.loads(row["allowed_projects"]),
        )

    def get_user(self, username: str) -> Optional[Dict[str, Any]]:
        with self._lock, self._connect() as conn:
            row = conn.execute("SELECT * FROM users WHERE lower(username) = ?", (username.strip().lower(),)).fetchone()
        return self._row_to_dict(row) if row else None

    def list_users(self) -> List[Dict[str, Any]]:
        with self._lock, self._connect() as conn:
            rows = conn.execute("SELECT * FROM users ORDER BY username").fetchall()
        return [self._row_to_dict(r) for r in rows]

    def create_user(
        self,
        username: str,
        display_name: str,
        role: str,
        password: str,
        allowed_projects: Optional[List[str]] = None,
    ) -> Dict[str, Any]:
        uname = (username or "").strip().lower()
        if not USERNAME_RE.match(uname):
            raise ValueError("Username must be 3-40 alphanumeric, '.', '-', or '_' characters.")
        if role not in VALID_ROLES:
            raise ValueError(f"Role must be one of {VALID_ROLES}.")
        pw_hash = hash_password(password)
        projects = [p.strip().upper() for p in (allowed_projects or ["*"]) if p.strip()] or ["*"]
        now = int(time.time())
        with self._lock, self._connect() as conn:
            existing = conn.execute("SELECT 1 FROM users WHERE username = ?", (uname,)).fetchone()
            if existing:
                raise ValueError(f"User '{uname}' already exists.")
            conn.execute(
                """
                INSERT INTO users (username, display_name, role, allowed_projects, password_hash, disabled, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, 0, ?, ?)
                """,
                (uname, (display_name or uname).strip(), role, json.dumps(projects), pw_hash, now, now),
            )
            conn.commit()
            row = conn.execute("SELECT * FROM users WHERE username = ?", (uname,)).fetchone()
        return self._row_to_dict(row)

    def update_user(
        self,
        username: str,
        acting_username: str,
        display_name: Optional[str] = None,
        role: Optional[str] = None,
        allowed_projects: Optional[List[str]] = None,
        disabled: Optional[bool] = None,
        new_password: Optional[str] = None,
    ) -> Dict[str, Any]:
        uname = username.strip().lower()
        now = int(time.time())
        with self._lock, self._connect() as conn:
            row = conn.execute("SELECT * FROM users WHERE username = ?", (uname,)).fetchone()
            if not row:
                raise KeyError(f"User '{uname}' not found.")

            next_role = role if role is not None else row["role"]
            if next_role not in VALID_ROLES:
                raise ValueError(f"Role must be one of {VALID_ROLES}.")
            next_disabled = bool(disabled) if disabled is not None else bool(row["disabled"])

            # Prevent removing or disabling the last active administrator
            if row["role"] == "admin" and not bool(row["disabled"]) and (next_role != "admin" or next_disabled):
                active_admins = conn.execute(
                    "SELECT COUNT(*) AS cnt FROM users WHERE role = 'admin' AND disabled = 0"
                ).fetchone()["cnt"]
                if active_admins <= 1:
                    raise ValueError("Cannot demote or disable the last active administrator.")

            if uname == acting_username and next_disabled:
                raise ValueError("Administrators cannot disable their own active account.")

            next_dname = display_name.strip() if display_name is not None and display_name.strip() else row["display_name"]
            next_projs = (
                [p.strip().upper() for p in allowed_projects if p.strip()] or ["*"]
                if allowed_projects is not None
                else json.loads(row["allowed_projects"])
            )
            next_pw_hash = hash_password(new_password) if new_password is not None else row["password_hash"]

            conn.execute(
                """
                UPDATE users
                SET display_name = ?, role = ?, allowed_projects = ?, password_hash = ?, disabled = ?, updated_at = ?
                WHERE username = ?
                """,
                (next_dname, next_role, json.dumps(next_projs), next_pw_hash, int(next_disabled), now, uname),
            )
            conn.commit()
            updated = conn.execute("SELECT * FROM users WHERE username = ?", (uname,)).fetchone()
        return self._row_to_dict(updated)

    def delete_user(self, username: str, acting_username: str) -> Dict[str, Any]:
        uname = username.strip().lower()
        if uname == acting_username:
            raise ValueError("Cannot delete your own currently signed-in account.")
        with self._lock, self._connect() as conn:
            row = conn.execute("SELECT * FROM users WHERE username = ?", (uname,)).fetchone()
            if not row:
                raise KeyError(f"User '{uname}' not found.")
            if row["role"] == "admin" and not bool(row["disabled"]):
                active_admins = conn.execute(
                    "SELECT COUNT(*) AS cnt FROM users WHERE role = 'admin' AND disabled = 0"
                ).fetchone()["cnt"]
                if active_admins <= 1:
                    raise ValueError("Cannot delete the last active administrator.")
            conn.execute("DELETE FROM users WHERE username = ?", (uname,))
            conn.commit()
        return {"username": uname, "status": "deleted"}

    def issue_token(self, user: AuthenticatedUser) -> str:
        now = int(time.time())
        jti = uuid.uuid4().hex
        payload = {
            "iss": "cognivex",
            "sub": user.username,
            "role": user.role,
            "allowed_projects": user.allowed_projects,
            "jti": jti,
            "iat": now,
            "exp": now + self.settings.auth_token_ttl_sec,
        }
        return jwt.encode(payload, self.settings.auth_jwt_secret, algorithm="HS256")

    def revoke_token(self, jti: str, exp: Optional[int] = None) -> None:
        if not jti:
            return
        now = int(time.time())
        expiry = exp or (now + self.settings.auth_token_ttl_sec)
        with self._lock, self._connect() as conn:
            conn.execute("DELETE FROM revoked_tokens WHERE exp < ?", (now,))
            conn.execute(
                "INSERT OR REPLACE INTO revoked_tokens (jti, exp) VALUES (?, ?)",
                (jti, int(expiry)),
            )
            conn.commit()

    def verify_token(self, token: str) -> AuthenticatedUser:
        try:
            payload = jwt.decode(
                token,
                self.settings.auth_jwt_secret,
                algorithms=["HS256"],
                issuer="cognivex",
            )
        except jwt.ExpiredSignatureError as exc:
            raise HTTPException(status_code=401, detail="Session expired. Please sign in again.") from exc
        except jwt.PyJWTError as exc:
            raise HTTPException(status_code=401, detail="Invalid authentication token.") from exc

        jti = str(payload.get("jti") or "")
        uname = str(payload.get("sub") or "")
        with self._lock, self._connect() as conn:
            if jti:
                rev = conn.execute("SELECT 1 FROM revoked_tokens WHERE jti = ?", (jti,)).fetchone()
                if rev:
                    raise HTTPException(status_code=401, detail="Session has been signed out.")
            row = conn.execute("SELECT * FROM users WHERE username = ?", (uname,)).fetchone()

        if not row or bool(row["disabled"]):
            raise HTTPException(status_code=401, detail="Account is disabled or unavailable.")

        return AuthenticatedUser(
            username=row["username"],
            display_name=row["display_name"],
            role=row["role"],
            allowed_projects=json.loads(row["allowed_projects"]),
            jti=jti or None,
        )


@lru_cache
def _cached_auth_store(db_path: str, secret: str) -> AuthStore:
    settings = get_settings()
    if str(settings.auth_db_path) != db_path or settings.auth_jwt_secret != secret:
        settings = Settings(auth_db_path=db_path, auth_jwt_secret=secret)
    return AuthStore(settings)


def get_auth_store(settings: Settings = Depends(get_settings)) -> AuthStore:
    return _cached_auth_store(str(settings.auth_db_path), settings.auth_jwt_secret)


def get_current_user(
    authorization: Optional[str] = Header(default=None, alias="Authorization"),
    store: AuthStore = Depends(get_auth_store),
) -> AuthenticatedUser:
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(status_code=401, detail="Authentication required. Sign in to access CogniVex.")
    token = authorization[7:].strip()
    if not token:
        raise HTTPException(status_code=401, detail="Authentication token is empty.")
    return store.verify_token(token)


def require_role(*allowed_roles: str) -> Callable[[AuthenticatedUser], AuthenticatedUser]:
    allowed = set(allowed_roles)

    def _dependency(user: AuthenticatedUser = Depends(get_current_user)) -> AuthenticatedUser:
        if user.role not in allowed:
            raise HTTPException(
                status_code=403,
                detail=f"Role '{user.role}' is not permitted for this operation. Required: {sorted(allowed)}.",
            )
        return user

    return _dependency


def enforce_project_permission(user: AuthenticatedUser, project_name: Optional[str]) -> None:
    """Verify operator/user is allowed to modify `project_name` when scoped projects are set."""
    if user.role == "admin":
        return
    allowed = [p.upper() for p in user.allowed_projects]
    if "*" in allowed:
        return
    target = (project_name or "DEFAULT").strip().upper()
    if target not in allowed:
        raise HTTPException(
            status_code=403,
            detail=f"User '{user.username}' is not permitted to ingest or manage project '{target}'.",
        )
