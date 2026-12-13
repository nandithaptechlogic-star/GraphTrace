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

USERNAME_RE = re.compile(r"^[a-zA-Z0-9_.\-@+ ]{3,60}$")
EMAIL_RE = re.compile(r"^[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]{2,}$")
PHONE_DIGITS_RE = re.compile(r"^\+?[0-9\s\-().]{7,20}$")
PBKDF2_ITERS = 240_000


def normalize_username(raw: str) -> str:
    return re.sub(r"\s+", " ", (raw or "").strip()).lower()


def normalize_email(raw: str) -> str:
    return (raw or "").strip().lower()


def normalize_phone(raw: str) -> str:
    cleaned = (raw or "").strip()
    if not PHONE_DIGITS_RE.match(cleaned):
        raise ValueError("Enter a valid phone number (7 to 15 digits, optional + country code).")
    digits = re.sub(r"\D", "", cleaned)
    if len(digits) < 7 or len(digits) > 15:
        raise ValueError("Phone number must contain between 7 and 15 digits.")
    return f"+{digits}" if cleaned.startswith("+") else digits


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
    email: Optional[str] = None
    phone: Optional[str] = None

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
            "email": self.email,
            "phone": self.phone,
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
                    email TEXT,
                    phone TEXT,
                    email_verified INTEGER NOT NULL DEFAULT 0,
                    phone_verified INTEGER NOT NULL DEFAULT 0,
                    disabled INTEGER NOT NULL DEFAULT 0,
                    created_at INTEGER NOT NULL,
                    updated_at INTEGER NOT NULL
                )
                """
            )
            existing_cols = {
                row["name"] for row in conn.execute("PRAGMA table_info(users)").fetchall()
            }
            for col_name, col_def in (
                ("email", "TEXT"),
                ("phone", "TEXT"),
                ("email_verified", "INTEGER NOT NULL DEFAULT 0"),
                ("phone_verified", "INTEGER NOT NULL DEFAULT 0"),
            ):
                if col_name not in existing_cols:
                    conn.execute(f"ALTER TABLE users ADD COLUMN {col_name} {col_def}")

            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS revoked_tokens (
                    jti TEXT PRIMARY KEY,
                    exp INTEGER NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS captcha_challenges (
                    id TEXT PRIMARY KEY,
                    answer_hash TEXT NOT NULL,
                    exp INTEGER NOT NULL,
                    used INTEGER NOT NULL DEFAULT 0
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS verification_codes (
                    id TEXT PRIMARY KEY,
                    username TEXT NOT NULL,
                    email TEXT NOT NULL,
                    phone TEXT NOT NULL,
                    role TEXT NOT NULL,
                    code_hash TEXT NOT NULL,
                    exp INTEGER NOT NULL,
                    attempts INTEGER NOT NULL DEFAULT 0,
                    consumed INTEGER NOT NULL DEFAULT 0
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
        keys = set(row.keys())
        return {
            "username": row["username"],
            "displayName": row["display_name"],
            "role": row["role"],
            "allowedProjects": json.loads(row["allowed_projects"]),
            "permissions": ROLE_PERMISSIONS.get(row["role"], []),
            "email": row["email"] if "email" in keys else None,
            "phone": row["phone"] if "phone" in keys else None,
            "emailVerified": bool(row["email_verified"]) if "email_verified" in keys else False,
            "phoneVerified": bool(row["phone_verified"]) if "phone_verified" in keys else False,
            "disabled": bool(row["disabled"]),
            "createdAt": row["created_at"],
            "updatedAt": row["updated_at"],
        }

    def authenticate(self, username: str, password: str) -> Optional[AuthenticatedUser]:
        raw = (username or "").strip()
        identifier = normalize_username(raw)
        if not identifier:
            return None
        phone_digits = ""
        if PHONE_DIGITS_RE.match(raw):
            digits = re.sub(r"\D", "", raw)
            if 7 <= len(digits) <= 15:
                phone_digits = digits
        with self._lock, self._connect() as conn:
            if phone_digits:
                row = conn.execute(
                    """
                    SELECT * FROM users
                    WHERE lower(username) = ?
                       OR (email IS NOT NULL AND lower(email) = ?)
                       OR (phone IS NOT NULL AND replace(phone, '+', '') = ?)
                    """,
                    (identifier, identifier, phone_digits),
                ).fetchone()
            else:
                row = conn.execute(
                    "SELECT * FROM users WHERE lower(username) = ? OR (email IS NOT NULL AND lower(email) = ?)",
                    (identifier, identifier),
                ).fetchone()
        if not row or bool(row["disabled"]):
            return None
        if not verify_password(password, row["password_hash"]):
            return None
        keys = set(row.keys())
        return AuthenticatedUser(
            username=row["username"],
            display_name=row["display_name"],
            role=row["role"],
            allowed_projects=json.loads(row["allowed_projects"]),
            email=row["email"] if "email" in keys else None,
            phone=row["phone"] if "phone" in keys else None,
        )

    def get_user(self, username: str) -> Optional[Dict[str, Any]]:
        with self._lock, self._connect() as conn:
            row = conn.execute("SELECT * FROM users WHERE lower(username) = ?", (username.strip().lower(),)).fetchone()
        return self._row_to_dict(row) if row else None

    def list_users(self) -> List[Dict[str, Any]]:
        with self._lock, self._connect() as conn:
            rows = conn.execute("SELECT * FROM users ORDER BY username").fetchall()
        return [self._row_to_dict(r) for r in rows]

    def _hash_challenge_secret(self, challenge_id: str, value: str) -> str:
        return hmac.new(
            self.settings.auth_jwt_secret.encode("utf-8"),
            f"{challenge_id}:{value}".encode("utf-8"),
            hashlib.sha256,
        ).hexdigest()

    def create_captcha(self, answer: str, ttl_sec: int = 300) -> str:
        now = int(time.time())
        cid = uuid.uuid4().hex
        ans_hash = self._hash_challenge_secret(cid, answer.strip().upper())
        with self._lock, self._connect() as conn:
            conn.execute("DELETE FROM captcha_challenges WHERE exp < ? OR used = 1", (now,))
            conn.execute(
                "INSERT INTO captcha_challenges (id, answer_hash, exp, used) VALUES (?, ?, ?, 0)",
                (cid, ans_hash, now + ttl_sec),
            )
            conn.commit()
        return cid

    def verify_and_consume_captcha(self, captcha_id: str, answer: str) -> None:
        cid = (captcha_id or "").strip()
        ans = (answer or "").strip().upper()
        if not cid or not ans:
            raise ValueError("Complete the CAPTCHA security check before continuing.")
        now = int(time.time())
        with self._lock, self._connect() as conn:
            row = conn.execute("SELECT * FROM captcha_challenges WHERE id = ?", (cid,)).fetchone()
            if not row or bool(row["used"]):
                raise ValueError("CAPTCHA challenge is invalid or was already used. Refresh and try again.")
            if int(row["exp"]) < now:
                conn.execute("UPDATE captcha_challenges SET used = 1 WHERE id = ?", (cid,))
                conn.commit()
                raise ValueError("CAPTCHA challenge expired. Refresh and solve a new challenge.")
            expected = row["answer_hash"]
            candidate = self._hash_challenge_secret(cid, ans)
            if not hmac.compare_digest(expected, candidate):
                conn.execute("UPDATE captcha_challenges SET used = 1 WHERE id = ?", (cid,))
                conn.commit()
                raise ValueError("Incorrect CAPTCHA text. Refresh and try again.")
            conn.execute("UPDATE captcha_challenges SET used = 1 WHERE id = ?", (cid,))
            conn.commit()

    def validate_registration_inputs(
        self,
        username: str,
        email: Optional[str],
        phone: Optional[str],
        role: str,
        display_name: Optional[str] = None,
    ) -> Dict[str, str]:
        raw_user = re.sub(r"\s+", " ", (username or "").strip())
        uname = raw_user.lower()
        if not USERNAME_RE.match(raw_user):
            raise ValueError("Username must be 3-60 characters (letters, numbers, spaces, ., -, _, +, or @).")
        if role not in VALID_ROLES:
            raise ValueError(f"Role must be one of {VALID_ROLES}.")

        norm_email = normalize_email(email or "")
        raw_phone = (phone or "").strip()
        if not norm_email and not raw_phone:
            raise ValueError("Enter a Gmail / email address or a phone number (at least one is required).")
        if norm_email and not EMAIL_RE.match(norm_email):
            raise ValueError("Enter a valid Gmail / email address (for example, name@gmail.com).")
        norm_phone = normalize_phone(raw_phone) if raw_phone else ""
        phone_digits = re.sub(r"\D", "", norm_phone) if norm_phone else ""

        with self._lock, self._connect() as conn:
            if conn.execute("SELECT 1 FROM users WHERE lower(username) = ?", (uname,)).fetchone():
                raise ValueError(f"Username '{raw_user}' is already registered. Choose another username.")
            if norm_email and conn.execute(
                "SELECT 1 FROM users WHERE email IS NOT NULL AND lower(email) = ?",
                (norm_email,),
            ).fetchone():
                raise ValueError(f"An account with email '{norm_email}' already exists. Sign in instead.")
            if phone_digits and conn.execute(
                "SELECT 1 FROM users WHERE phone IS NOT NULL AND replace(phone, '+', '') = ?",
                (phone_digits,),
            ).fetchone():
                raise ValueError(f"An account with phone '{norm_phone}' already exists. Sign in instead.")

        return {
            "username": uname,
            "displayName": (display_name or raw_user).strip(),
            "email": norm_email,
            "phone": norm_phone,
            "role": role,
        }

    def create_verification_code(
        self,
        username: str,
        email: str,
        phone: str,
        role: str,
        ttl_sec: int = 600,
    ) -> Dict[str, Any]:
        now = int(time.time())
        vid = uuid.uuid4().hex
        otp = f"{secrets.randbelow(1_000_000):06d}"
        code_hash = self._hash_challenge_secret(vid, otp)
        with self._lock, self._connect() as conn:
            conn.execute("DELETE FROM verification_codes WHERE exp < ? OR consumed = 1", (now,))
            conn.execute(
                """
                INSERT INTO verification_codes (id, username, email, phone, role, code_hash, exp, attempts, consumed)
                VALUES (?, ?, ?, ?, ?, ?, ?, 0, 0)
                """,
                (vid, username, email, phone, role, code_hash, now + ttl_sec),
            )
            conn.commit()
        return {"verificationId": vid, "code": otp, "expiresIn": ttl_sec}

    def verify_and_consume_code(
        self,
        verification_id: str,
        username: str,
        email: str,
        phone: str,
        code: str,
    ) -> None:
        vid = (verification_id or "").strip()
        otp = (code or "").strip()
        if not vid or not otp:
            raise ValueError("Enter the 6-digit verification code sent to complete registration.")
        now = int(time.time())
        with self._lock, self._connect() as conn:
            row = conn.execute("SELECT * FROM verification_codes WHERE id = ?", (vid,)).fetchone()
            if not row or bool(row["consumed"]):
                raise ValueError("Verification session expired or was already used. Request a new verification code.")
            if int(row["exp"]) < now:
                conn.execute("UPDATE verification_codes SET consumed = 1 WHERE id = ?", (vid,))
                conn.commit()
                raise ValueError("Verification code expired after 10 minutes. Request a new code.")
            if row["username"] != username or row["email"] != email or row["phone"] != phone:
                raise ValueError("Account details changed after requesting the verification code. Send a new code.")
            attempts = int(row["attempts"]) + 1
            candidate = self._hash_challenge_secret(vid, otp)
            if not hmac.compare_digest(row["code_hash"], candidate):
                if attempts >= 5:
                    conn.execute("UPDATE verification_codes SET attempts = ?, consumed = 1 WHERE id = ?", (attempts, vid))
                    conn.commit()
                    raise ValueError("Too many incorrect verification attempts. Request a new verification code.")
                conn.execute("UPDATE verification_codes SET attempts = ? WHERE id = ?", (attempts, vid))
                conn.commit()
                raise ValueError(f"Invalid verification code ({5 - attempts} attempt(s) remaining).")
            conn.execute("UPDATE verification_codes SET consumed = 1 WHERE id = ?", (vid,))
            conn.commit()

    def create_user(
        self,
        username: str,
        display_name: str,
        role: str,
        password: str,
        allowed_projects: Optional[List[str]] = None,
        email: Optional[str] = None,
        phone: Optional[str] = None,
        email_verified: bool = False,
        phone_verified: bool = False,
    ) -> Dict[str, Any]:
        raw_user = re.sub(r"\s+", " ", (username or "").strip())
        uname = raw_user.lower()
        if not USERNAME_RE.match(raw_user):
            raise ValueError("Username must be 3-60 characters (letters, numbers, spaces, ., -, _, +, or @).")
        if role not in VALID_ROLES:
            raise ValueError(f"Role must be one of {VALID_ROLES}.")
        pw_hash = hash_password(password)
        projects = [p.strip().upper() for p in (allowed_projects or ["*"]) if p.strip()] or ["*"]
        norm_email = normalize_email(email) if email else None
        norm_phone = normalize_phone(phone) if phone else None
        phone_digits = re.sub(r"\D", "", norm_phone) if norm_phone else None
        now = int(time.time())
        with self._lock, self._connect() as conn:
            existing = conn.execute("SELECT 1 FROM users WHERE lower(username) = ?", (uname,)).fetchone()
            if existing:
                raise ValueError(f"User '{raw_user}' already exists.")
            if norm_email:
                dup_email = conn.execute(
                    "SELECT 1 FROM users WHERE email IS NOT NULL AND lower(email) = ?",
                    (norm_email,),
                ).fetchone()
                if dup_email:
                    raise ValueError(f"Email '{norm_email}' is already linked to another account.")
            if phone_digits:
                dup_phone = conn.execute(
                    "SELECT 1 FROM users WHERE phone IS NOT NULL AND replace(phone, '+', '') = ?",
                    (phone_digits,),
                ).fetchone()
                if dup_phone:
                    raise ValueError(f"Phone '{norm_phone}' is already linked to another account.")
            conn.execute(
                """
                INSERT INTO users (username, display_name, role, allowed_projects, password_hash, email, phone, email_verified, phone_verified, disabled, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?, ?)
                """,
                (
                    uname,
                    (display_name or raw_user).strip(),
                    role,
                    json.dumps(projects),
                    pw_hash,
                    norm_email,
                    norm_phone,
                    int(email_verified),
                    int(phone_verified),
                    now,
                    now,
                ),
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

        keys = set(row.keys())
        return AuthenticatedUser(
            username=row["username"],
            display_name=row["display_name"],
            role=row["role"],
            allowed_projects=json.loads(row["allowed_projects"]),
            jti=jti or None,
            email=row["email"] if "email" in keys else None,
            phone=row["phone"] if "phone" in keys else None,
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
