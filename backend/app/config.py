"""Application configuration loaded from environment variables and .env."""

from functools import lru_cache
from pathlib import Path
import secrets
from typing import List

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


BACKEND_ROOT = Path(__file__).resolve().parent.parent
_EPHEMERAL_JWT_SECRET = secrets.token_urlsafe(48)


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(BACKEND_ROOT / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_env: str = "local"
    app_port: int = 8000
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"
    cors_origin_regex: str = ""

    neo4j_uri: str = "bolt://127.0.0.1:7687"
    neo4j_database: str = "neo4j"
    neo4j_read_user: str = "neo4j"
    neo4j_read_password: str = ""
    neo4j_write_user: str = "neo4j"
    neo4j_write_password: str = ""

    graph_max_depth: int = Field(default=5, ge=1, le=10)
    graph_max_nodes: int = Field(default=200, ge=10, le=1000)
    graph_query_timeout_sec: float = Field(default=10.0, ge=1.0, le=60.0)

    ai_provider: str = "ollama"
    ai_allow_external: bool = True
    ai_timeout_sec: float = Field(default=45.0, ge=5.0, le=180.0)
    ollama_base_url: str = "http://127.0.0.1:11434"
    ollama_model: str = "qwen2.5-coder:7b"
    hosted_ai_base_url: str = "https://api.openai.com/v1"
    hosted_ai_api_key: str = ""
    hosted_ai_model: str = "gpt-4o-mini"
    gemini_api_key: str = ""
    gemini_model: str = "gemini-3.5-flash-lite"

    ingest_api_key: str = ""
    github_token: str = ""
    rate_limit_per_minute: int = Field(default=60, ge=5, le=1000)

    auth_jwt_secret: str = Field(default_factory=lambda: _EPHEMERAL_JWT_SECRET)
    auth_token_ttl_sec: int = Field(default=28800, ge=300, le=604800)
    auth_db_path: str = str(BACKEND_ROOT / ".cognivex_auth.db")
    auth_bootstrap_viewer_password: str = "Viewer#Cognivex26"
    auth_bootstrap_operator_password: str = "Operator#Cognivex26"
    auth_bootstrap_admin_password: str = "Admin#Cognivex26"
    auth_demo_viewer_enabled: bool = True
    auth_admin_signup_code: str = ""
    auth_superadmin_username: str = ""
    auth_superadmin_password: str = ""

    smtp_host: str = "smtp.gmail.com"
    smtp_port: int = Field(default=587, ge=1, le=65535)
    smtp_user: str = ""
    smtp_password: str = ""
    smtp_from: str = ""

    brevo_api_key: str = ""
    brevo_sender_email: str = ""
    brevo_sender_name: str = "CogniVex"

    otp_ttl_sec: int = Field(default=300, ge=60, le=900)
    otp_max_attempts: int = Field(default=5, ge=1, le=10)
    otp_resend_cooldown_sec: int = Field(default=60, ge=0, le=300)

    twilio_account_sid: str = ""
    twilio_auth_token: str = ""
    twilio_from_number: str = ""

    cobol_parser_jar: str = str(BACKEND_ROOT.parent / "parser" / "target" / "cognivex-cobol-parser.jar")
    cobol_max_file_bytes: int = Field(default=1_048_576, ge=1024, le=10_485_760)

    @property
    def cors_origin_list(self) -> List[str]:
        return [o.strip().rstrip("/") for o in self.cors_origins.split(",") if o.strip()]

    @property
    def resolved_parser_jar(self) -> Path:
        p = Path(self.cobol_parser_jar)
        if p.is_absolute():
            return p
        return (BACKEND_ROOT / p).resolve()

    def get_security_warnings(self) -> List[str]:
        """Return non-fatal configuration warnings for non-local deployments."""
        warnings: List[str] = []
        if self.app_env.lower() == "local":
            return warnings
        if self.auth_jwt_secret == _EPHEMERAL_JWT_SECRET:
            warnings.append("AUTH_JWT_SECRET is unset; using ephemeral secret (sessions reset on restart).")
        default_pw_fields = (
            ("AUTH_BOOTSTRAP_VIEWER_PASSWORD", self.auth_bootstrap_viewer_password, "Viewer#Cognivex26"),
            ("AUTH_BOOTSTRAP_OPERATOR_PASSWORD", self.auth_bootstrap_operator_password, "Operator#Cognivex26"),
            ("AUTH_BOOTSTRAP_ADMIN_PASSWORD", self.auth_bootstrap_admin_password, "Admin#Cognivex26"),
        )
        for env_name, current, default_val in default_pw_fields:
            if current == default_val:
                warnings.append(f"{env_name} is using the repository default; rotate in hosting env vars.")
        if self.cors_origins.strip() == "*":
            warnings.append("CORS_ORIGINS is set to '*'; restrict to explicit frontend origins.")
        return warnings


@lru_cache
def get_settings() -> Settings:
    return Settings()
