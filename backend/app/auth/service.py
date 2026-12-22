"""SQLite-backed RBAC user store, PBKDF2 password hashing, JWT tokens, and FastAPI dependencies."""

from __future__ import annotations

from contextlib import closing, contextmanager
from dataclasses import dataclass
from functools import lru_cache
import hashlib
import hmac
import json
import logging
from pathlib import Path
import re
import secrets
import sqlite3
import threading
import time
from typing import Any, Callable, Dict, Iterator, List, Optional
import uuid

from fastapi import Depends, HTTPException, Header
import jwt

from app.config import Settings, get_settings


class OtpCooldownError(ValueError):
    """Raised when an OTP send or resend request arrives before the cooldown expires."""

    def __init__(self, retry_after: int) -> None:
        self.retry_after = max(1, int(retry_after))
        super().__init__(f"Please wait {self.retry_after}s before requesting another verification code.")


VALID_ROLES = ("viewer", "operator", "admin", "superadmin")

ROLE_PERMISSIONS: Dict[str, List[str]] = {
    "viewer": ["graph:read", "impact:read", "ai:query"],
    "operator": ["graph:read", "impact:read", "ai:query", "ingest:write", "project:delete"],
    "admin": [
        "graph:read",
        "impact:read",
        "ai:query",
        "ingest:write",
        "project:delete",
        "workspace:manage",
    ],
    # Website owner (superadmin): strictly platform metadata & user directory — ZERO access to tenant files/graph/nodes.
    "superadmin": [
        "platform:users",
        "platform:stats",
        "platform:connection",
        "platform:system",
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
    company: Optional[str] = None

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
            "company": self.company,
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
                ("company", "TEXT"),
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
                CREATE TABLE IF NOT EXISTS project_owners (
                    project_name TEXT PRIMARY KEY,
                    owner_username TEXT NOT NULL,
                    owner_role TEXT NOT NULL,
                    created_at INTEGER NOT NULL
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
                    salt TEXT NOT NULL DEFAULT '',
                    created_at INTEGER NOT NULL DEFAULT 0,
                    exp INTEGER NOT NULL,
                    attempts INTEGER NOT NULL DEFAULT 0,
                    consumed INTEGER NOT NULL DEFAULT 0,
                    used_reason TEXT NOT NULL DEFAULT ''
                )
                """
            )
            vc_cols = {
                row["name"] for row in conn.execute("PRAGMA table_info(verification_codes)").fetchall()
            }
            for col_name, col_def in (
                ("salt", "TEXT NOT NULL DEFAULT ''"),
                ("created_at", "INTEGER NOT NULL DEFAULT 0"),
                ("used_reason", "TEXT NOT NULL DEFAULT ''"),
            ):
                if col_name not in vc_cols:
                    conn.execute(f"ALTER TABLE verification_codes ADD COLUMN {col_name} {col_def}")

            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS otp_resend_cooldowns (
                    contact_key TEXT PRIMARY KEY,
                    last_sent_at INTEGER NOT NULL,
                    verification_id TEXT NOT NULL
                )
                """
            )
            conn.commit()

    def _bootstrap_default_users(self) -> None:
        now = int(time.time())
        with self._lock, self._connect() as conn:
            cnt = conn.execute("SELECT COUNT(*) AS cnt FROM users").fetchone()["cnt"]
            if cnt == 0:
                defaults = [
                    ("explorer", "Explorer (Viewer)", "viewer", ["*"], self.settings.auth_bootstrap_viewer_password, "Viewer#Cognivex26"),
                    ("ingestor", "Pipeline Operator", "operator", ["*"], self.settings.auth_bootstrap_operator_password, "Operator#Cognivex26"),
                    ("admin", "System Administrator", "admin", ["*"], self.settings.auth_bootstrap_admin_password, "Admin#Cognivex26"),
                ]
                is_local = self.settings.app_env.lower() == "local"
                for uname, dname, role, projects, raw_pw, repo_default in defaults:
                    effective_pw = (raw_pw or "").strip()
                    if not is_local and (effective_pw == repo_default or len(effective_pw) < 8):
                        effective_pw = secrets.token_urlsafe(24)
                        logging.getLogger("cognivex.security").warning(
                            "bootstrap_password_randomized user=%s reason=missing_short_or_default_in_non_local_env",
                            uname,
                        )
                    elif len(effective_pw) < 8:
                        effective_pw = repo_default
                    conn.execute(
                        """
                        INSERT INTO users (username, display_name, role, allowed_projects, password_hash, disabled, created_at, updated_at)
                        VALUES (?, ?, ?, ?, ?, 0, ?, ?)
                        """,
                        (uname, dname, role, json.dumps(projects), hash_password(effective_pw), now, now),
                    )
                conn.commit()
        self._ensure_env_superadmin()

    def _ensure_env_superadmin(self) -> None:
        """Create or update the hidden website-owner (superadmin) from env vars only (never hardcoded)."""
        sa_user = (self.settings.auth_superadmin_username or "").strip().lower()
        sa_pw = self.settings.auth_superadmin_password or ""
        if not sa_user or len(sa_pw) < 8:
            return
        now = int(time.time())
        with self._lock, self._connect() as conn:
            existing = conn.execute(
                "SELECT username FROM users WHERE lower(username) = ?",
                (sa_user,),
            ).fetchone()
            pw_hash = hash_password(sa_pw)
            if existing:
                conn.execute(
                    """
                    UPDATE users
                    SET role = 'superadmin', password_hash = ?, disabled = 0, updated_at = ?
                    WHERE lower(username) = ?
                    """,
                    (pw_hash, now, sa_user),
                )
            else:
                conn.execute(
                    """
                    INSERT INTO users (username, display_name, role, allowed_projects, password_hash, disabled, created_at, updated_at)
                    VALUES (?, 'Platform Owner', 'superadmin', '[]', ?, 0, ?, ?)
                    """,
                    (sa_user, pw_hash, now, now),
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
            "company": row["company"] if "company" in keys else None,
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

    def _hash_otp_secret(self, verification_id: str, otp: str, salt_hex: str) -> str:
        if not salt_hex:
            return self._hash_challenge_secret(verification_id, otp)
        return hashlib.pbkdf2_hmac(
            "sha256",
            f"{verification_id}:{otp}".encode("utf-8"),
            bytes.fromhex(salt_hex),
            60_000,
        ).hex()

    @staticmethod
    def _cooldown_keys(username: str, email: str, phone: str) -> List[str]:
        keys: List[str] = []
        if email:
            keys.append(f"email:{email.strip().lower()}")
        if phone:
            digits = re.sub(r"\D", "", phone)
            if digits:
                keys.append(f"phone:{digits}")
        if not keys and username:
            keys.append(f"user:{username.strip().lower()}")
        return keys

    def _enforce_otp_cooldown(self, conn: sqlite3.Connection, keys: List[str], now: int) -> int:
        cooldown_sec = int(self.settings.otp_resend_cooldown_sec)
        if cooldown_sec <= 0 or not keys:
            return cooldown_sec
        placeholders = ",".join("?" for _ in keys)
        rows = conn.execute(
            f"SELECT last_sent_at FROM otp_resend_cooldowns WHERE contact_key IN ({placeholders})",
            keys,
        ).fetchall()
        for r in rows:
            elapsed = now - int(r["last_sent_at"])
            if elapsed < cooldown_sec:
                raise OtpCooldownError(cooldown_sec - elapsed)
        return cooldown_sec

    def _issue_verification_locked(
        self,
        conn: sqlite3.Connection,
        *,
        username: str,
        email: str,
        phone: str,
        role: str,
        now: int,
        ttl_sec: Optional[int] = None,
    ) -> Dict[str, Any]:
        eff_ttl = int(ttl_sec if ttl_sec is not None else self.settings.otp_ttl_sec)
        cooldown_keys = self._cooldown_keys(username, email, phone)
        cooldown_sec = self._enforce_otp_cooldown(conn, cooldown_keys, now)

        vid = uuid.uuid4().hex
        otp = f"{secrets.randbelow(1_000_000):06d}"
        salt_hex = secrets.token_hex(16)
        code_hash = self._hash_otp_secret(vid, otp, salt_hex)

        # Clean up only stale entries past expiry so recent consumed/verified rows retain one-time auditability.
        conn.execute("DELETE FROM verification_codes WHERE exp < ?", (now - 3600,))
        conn.execute(
            "DELETE FROM otp_resend_cooldowns WHERE last_sent_at < ?",
            (now - max(cooldown_sec, 60) * 10,),
        )
        conn.execute(
            """
            INSERT INTO verification_codes (id, username, email, phone, role, code_hash, salt, created_at, exp, attempts, consumed, used_reason)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 0, 0, '')
            """,
            (vid, username, email, phone, role, code_hash, salt_hex, now, now + eff_ttl),
        )
        for key in cooldown_keys:
            conn.execute(
                """
                INSERT INTO otp_resend_cooldowns (contact_key, last_sent_at, verification_id)
                VALUES (?, ?, ?)
                ON CONFLICT(contact_key) DO UPDATE SET last_sent_at = excluded.last_sent_at, verification_id = excluded.verification_id
                """,
                (key, now, vid),
            )
        conn.commit()
        return {"verificationId": vid, "code": otp, "expiresIn": eff_ttl, "resendCooldownSec": cooldown_sec}

    def create_verification_code(
        self,
        username: str,
        email: str,
        phone: str,
        role: str,
        ttl_sec: Optional[int] = None,
    ) -> Dict[str, Any]:
        now = int(time.time())
        with self._lock, self._connect() as conn:
            return self._issue_verification_locked(
                conn,
                username=username,
                email=email,
                phone=phone,
                role=role,
                now=now,
                ttl_sec=ttl_sec,
            )

    def resend_verification_code(
        self,
        previous_verification_id: str,
        username: str,
        email: str,
        phone: str,
        role: str,
        ttl_sec: Optional[int] = None,
    ) -> Dict[str, Any]:
        prev_id = (previous_verification_id or "").strip()
        if not prev_id:
            raise ValueError("Missing verification session ID. Submit the signup form to request a code.")
        now = int(time.time())
        with self._lock, self._connect() as conn:
            prev = conn.execute("SELECT * FROM verification_codes WHERE id = ?", (prev_id,)).fetchone()
            if not prev:
                raise ValueError("Verification session not found. Submit the signup form again.")
            if prev["username"] != username or prev["email"] != email or prev["phone"] != phone or prev["role"] != role:
                raise ValueError("Account details changed after requesting the code. Return to form and submit again.")
            if bool(prev["consumed"]) and prev["used_reason"] == "verified":
                raise ValueError("This verification session was already completed.")

            issued = self._issue_verification_locked(
                conn,
                username=username,
                email=email,
                phone=phone,
                role=role,
                now=now,
                ttl_sec=ttl_sec,
            )
            conn.execute(
                "UPDATE verification_codes SET consumed = 1, used_reason = 'superseded' WHERE id = ? AND consumed = 0",
                (prev_id,),
            )
            conn.commit()
            return issued

    def rollback_failed_verification(
        self,
        verification_id: str,
        username: str,
        email: str,
        phone: str,
    ) -> None:
        vid = (verification_id or "").strip()
        keys = self._cooldown_keys(username, email, phone)
        with self._lock, self._connect() as conn:
            if vid:
                conn.execute(
                    "UPDATE verification_codes SET consumed = 1, used_reason = 'delivery_failed' WHERE id = ? AND consumed = 0",
                    (vid,),
                )
            if keys:
                placeholders = ",".join("?" for _ in keys)
                conn.execute(
                    f"DELETE FROM otp_resend_cooldowns WHERE contact_key IN ({placeholders}) AND verification_id = ?",
                    [*keys, vid],
                )
            conn.commit()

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
        max_attempts = int(self.settings.otp_max_attempts)
        ttl_minutes = max(1, round(int(self.settings.otp_ttl_sec) / 60))
        with self._lock, self._connect() as conn:
            row = conn.execute("SELECT * FROM verification_codes WHERE id = ?", (vid,)).fetchone()
            if not row:
                raise ValueError("Verification session not found or expired. Request a new verification code.")
            if bool(row["consumed"]):
                reason = row["used_reason"] if "used_reason" in row.keys() else ""
                if reason == "verified":
                    raise ValueError("This verification code has already been used. Request a new verification code.")
                if reason == "max_attempts":
                    raise ValueError(
                        f"Maximum incorrect attempts ({max_attempts}) reached. Request a new verification code."
                    )
                if reason == "expired":
                    raise ValueError(
                        f"Verification code expired after {ttl_minutes} minutes. Request a new verification code."
                    )
                raise ValueError("Verification session expired or was invalidated. Request a new verification code.")
            if int(row["exp"]) < now:
                conn.execute(
                    "UPDATE verification_codes SET consumed = 1, used_reason = 'expired' WHERE id = ?",
                    (vid,),
                )
                conn.commit()
                raise ValueError(f"Verification code expired after {ttl_minutes} minutes. Request a new code.")
            if row["username"] != username or row["email"] != email or row["phone"] != phone:
                raise ValueError("Account details changed after requesting the verification code. Send a new code.")
            attempts = int(row["attempts"]) + 1
            salt_hex = row["salt"] if "salt" in row.keys() else ""
            candidate = self._hash_otp_secret(vid, otp, salt_hex)
            if not hmac.compare_digest(row["code_hash"], candidate):
                if attempts >= max_attempts:
                    conn.execute(
                        "UPDATE verification_codes SET attempts = ?, consumed = 1, used_reason = 'max_attempts' WHERE id = ?",
                        (attempts, vid),
                    )
                    conn.commit()
                    raise ValueError(
                        f"Maximum incorrect attempts ({max_attempts}) reached. Request a new verification code."
                    )
                conn.execute("UPDATE verification_codes SET attempts = ? WHERE id = ?", (attempts, vid))
                conn.commit()
                raise ValueError(f"Invalid verification code ({max_attempts - attempts} attempt(s) remaining).")
            conn.execute(
                "UPDATE verification_codes SET attempts = ?, consumed = 1, used_reason = 'verified' WHERE id = ?",
                (attempts, vid),
            )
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
        company: Optional[str] = None,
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
        if allowed_projects is None:
            projects = ["*"]
        else:
            projects = [p.strip().upper() for p in allowed_projects if p.strip()]
        clean_company = re.sub(r"\s+", " ", (company or "").strip())[:100] or None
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
                INSERT INTO users (username, display_name, role, allowed_projects, password_hash, email, phone, company, email_verified, phone_verified, disabled, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?, ?)
                """,
                (
                    uname,
                    (display_name or raw_user).strip(),
                    role,
                    json.dumps(projects),
                    pw_hash,
                    norm_email,
                    norm_phone,
                    clean_company,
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
            company=row["company"] if "company" in keys else None,
        )

    def grant_project_access(self, username: str, project_name: str) -> List[str]:
        """Add `project_name` to a user's `allowed_projects` (used for self-registered company admin ownership)."""
        proj = (project_name or "").strip().upper()
        if not proj:
            return []
        uname = username.strip().lower()
        now = int(time.time())
        with self._lock, self._connect() as conn:
            row = conn.execute("SELECT allowed_projects FROM users WHERE lower(username) = ?", (uname,)).fetchone()
            if not row:
                return []
            current: List[str] = json.loads(row["allowed_projects"])
            if "*" in current or proj in [p.upper() for p in current]:
                return current
            updated = sorted({*(p.upper() for p in current), proj})
            conn.execute(
                "UPDATE users SET allowed_projects = ?, updated_at = ? WHERE lower(username) = ?",
                (json.dumps(updated), now, uname),
            )
            conn.commit()
            return updated

    def set_project_owner(self, project_name: str, owner_username: str, owner_role: str) -> None:
        """Record the original uploader of a project (INSERT OR IGNORE preserves first owner)."""
        proj = (project_name or "").strip().upper()
        if not proj:
            return
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                INSERT OR IGNORE INTO project_owners (project_name, owner_username, owner_role, created_at)
                VALUES (?, ?, ?, ?)
                """,
                (proj, owner_username.strip().lower(), owner_role, int(time.time())),
            )
            conn.commit()

    def get_project_owner(self, project_name: str) -> Optional[Dict[str, Any]]:
        proj = (project_name or "").strip().upper()
        if not proj:
            return None
        with self._lock, self._connect() as conn:
            row = conn.execute(
                "SELECT project_name, owner_username, owner_role, created_at FROM project_owners WHERE project_name = ?",
                (proj,),
            ).fetchone()
        if not row:
            return None
        return {
            "projectName": row["project_name"],
            "ownerUsername": row["owner_username"],
            "ownerRole": row["owner_role"],
            "createdAt": row["created_at"],
        }

    def delete_project_owner(self, project_name: str) -> None:
        proj = (project_name or "").strip().upper()
        if not proj:
            return
        with self._lock, self._connect() as conn:
            conn.execute("DELETE FROM project_owners WHERE project_name = ?", (proj,))
            conn.commit()

    def get_platform_overview(self) -> Dict[str, Any]:
        """Return strictly metadata/counts for website owner (superadmin): NO file, node, or project contents."""
        with self._lock, self._connect() as conn:
            rows = conn.execute("SELECT role, company, disabled FROM users").fetchall()
        counts_by_role: Dict[str, int] = {r: 0 for r in VALID_ROLES}
        companies: Dict[str, Dict[str, int]] = {}
        for row in rows:
            role = row["role"]
            counts_by_role[role] = counts_by_role.get(role, 0) + 1
            comp = (row["company"] or "").strip() or "(No company)"
            bucket = companies.setdefault(comp, {"admins": 0, "operators": 0, "viewers": 0, "total": 0})
            if role == "admin":
                bucket["admins"] += 1
            elif role == "operator":
                bucket["operators"] += 1
            elif role == "viewer":
                bucket["viewers"] += 1
            bucket["total"] += 1
        return {
            "totalUsers": len(rows),
            "countsByRole": counts_by_role,
            "companies": [{"company": name, **counts} for name, counts in sorted(companies.items())],
        }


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
        raise HTTPException(status_code=401, detail="Authentication required. Sign in to access GraphTrace.")
    token = authorization[7:].strip()
    if not token:
        raise HTTPException(status_code=401, detail="Authentication token is empty.")
    return store.verify_token(token)


def require_role(*allowed_roles: str) -> Callable[[AuthenticatedUser], AuthenticatedUser]:
    allowed = set(allowed_roles)

    def _dependency(user: AuthenticatedUser = Depends(get_current_user)) -> AuthenticatedUser:
        if user.role not in allowed:
            logging.getLogger("cognivex.security").warning(
                "rbac_denied user=%s role=%s required=%s", user.username, user.role, sorted(allowed)
            )
            raise HTTPException(
                status_code=403,
                detail=f"Role '{user.role}' is not permitted for this operation. Required: {sorted(allowed)}.",
            )
        return user

    return _dependency


def enforce_project_permission(user: AuthenticatedUser, project_name: Optional[str]) -> None:
    """Verify user is allowed to access/modify `project_name` when scoped projects are set."""
    if user.role == "superadmin":
        raise HTTPException(
            status_code=403,
            detail="Website owner (superadmin) cannot access tenant files, graph data, or project contents.",
        )
    allowed = [p.upper() for p in user.allowed_projects]
    if "*" in allowed:
        return
    target = (project_name or "DEFAULT").strip().upper()
    if target not in allowed:
        raise HTTPException(
            status_code=403,
            detail=f"User '{user.username}' is not permitted to access or manage project '{target}'.",
        )
