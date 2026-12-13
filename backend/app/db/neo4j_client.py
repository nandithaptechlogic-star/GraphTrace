"""Neo4j driver manager separating read-only exploration from ingestion writes."""

from __future__ import annotations

import logging
from contextlib import contextmanager
import re
from typing import Any, Dict, Iterator, List, Optional

import neo4j
from neo4j import Driver, GraphDatabase, Session
from neo4j.exceptions import DriverError, Neo4jError

from app.config import Settings

logger = logging.getLogger("cognivex.db")

_WRITE_CYPHER_RE = re.compile(
    r"\b(?:CREATE|MERGE|DELETE|DETACH|DROP|REMOVE|FOREACH|GRANT|DENY|REVOKE|ALTER)\b"
    r"|\bLOAD\s+CSV\b"
    r"|\bSET\s+[A-Za-z_][A-Za-z0-9_]*\s*(?:\.|=|[\+]=|:)"
    r"|\bCALL\s+(?:dbms\.security|db\.create|apoc\.cypher\.doIt)\b",
    re.IGNORECASE,
)


def _strip_cypher_literals_and_comments(cypher: str) -> str:
    """Remove Cypher comments, quoted strings, and backticked identifiers before clause checks."""
    cleaned = re.sub(r"/\*.*?\*/", " ", cypher, flags=re.DOTALL)
    cleaned = re.sub(r"//[^\r\n]*", " ", cleaned)
    cleaned = re.sub(r"'(?:\\.|''|[^'\\])*'", " '' ", cleaned)
    cleaned = re.sub(r'"(?:\\.|""|[^"\\])*"', ' "" ', cleaned)
    cleaned = re.sub(r"`(?:``|[^`])*`", " `` ", cleaned)
    return cleaned


def validate_read_only_cypher(cypher: str) -> None:
    """Reject write or administrative clauses before executing any read query."""
    stripped = _strip_cypher_literals_and_comments(cypher or "")
    m = _WRITE_CYPHER_RE.search(stripped)
    if m:
        raise DatabaseUnavailableError(
            f"Write or administrative Cypher clause '{m.group(0).strip()}' is blocked on read-only connections."
        )


class DatabaseUnavailableError(RuntimeError):
    """Raised when Neo4j cannot be reached or fails health checks."""


class Neo4jManager:
    """Manages separate read and write Neo4j drivers.

    Using distinct credentials allows public deployments to bind the explorer
    to a read-only Neo4j role while restricting writes to authenticated ingestion.
    """

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self._read_driver: Optional[Driver] = None
        self._write_driver: Optional[Driver] = None

    def _build_driver(self, user: str, password: str) -> Driver:
        return GraphDatabase.driver(
            self.settings.neo4j_uri,
            auth=(user, password),
            connection_timeout=5.0,
            max_connection_lifetime=1800,
        )

    @property
    def read_driver(self) -> Driver:
        if self._read_driver is None:
            self._read_driver = self._build_driver(
                self.settings.neo4j_read_user,
                self.settings.neo4j_read_password,
            )
        return self._read_driver

    @property
    def write_driver(self) -> Driver:
        if self._write_driver is None:
            self._write_driver = self._build_driver(
                self.settings.neo4j_write_user,
                self.settings.neo4j_write_password,
            )
        return self._write_driver

    def close(self) -> None:
        if self._read_driver is not None:
            self._read_driver.close()
            self._read_driver = None
        if self._write_driver is not None:
            self._write_driver.close()
            self._write_driver = None

    @contextmanager
    def read_session(self) -> Iterator[Session]:
        try:
            with self.read_driver.session(
                database=self.settings.neo4j_database,
                default_access_mode=neo4j.READ_ACCESS,
            ) as session:
                yield session
        except (Neo4jError, DriverError) as exc:
            logger.error("Neo4j read error: %s", getattr(exc, "code", None) or type(exc).__name__)
            raise DatabaseUnavailableError(f"Graph database read failed: {exc}") from exc
        except OSError as exc:
            logger.error("Neo4j connection error: %s", type(exc).__name__)
            raise DatabaseUnavailableError("Unable to reach Neo4j database.") from exc

    @contextmanager
    def write_session(self) -> Iterator[Session]:
        try:
            with self.write_driver.session(
                database=self.settings.neo4j_database,
                default_access_mode=neo4j.WRITE_ACCESS,
            ) as session:
                yield session
        except (Neo4jError, DriverError) as exc:
            logger.error("Neo4j write error: %s", getattr(exc, "code", None) or type(exc).__name__)
            raise DatabaseUnavailableError(f"Graph database write failed: {exc}") from exc
        except OSError as exc:
            logger.error("Neo4j connection error: %s", type(exc).__name__)
            raise DatabaseUnavailableError("Unable to reach Neo4j database.") from exc

    def run_read(self, cypher: str, params: Optional[Dict[str, Any]] = None) -> List[Dict[str, Any]]:
        """Execute an approved, parameterized, bounded read-only Cypher query."""
        validate_read_only_cypher(cypher)
        with self.read_session() as session:
            result = session.run(
                cypher,
                parameters=params or {},
                timeout=self.settings.graph_query_timeout_sec,
            )
            return [dict(record) for record in result]

    def provision_reader_account(self) -> Dict[str, Any]:
        """Ensure dedicated least-privilege reader credentials exist in Neo4j when configured."""
        r_user = (self.settings.neo4j_read_user or "").strip()
        w_user = (self.settings.neo4j_write_user or "").strip()
        r_pw = self.settings.neo4j_read_password or ""
        if not r_user or r_user == w_user or not r_pw:
            return {"provisioned": False, "separateReadUser": False, "edition": "unknown"}
        if not re.match(r"^[A-Za-z_][A-Za-z0-9_]{2,40}$", r_user):
            raise ValueError(f"Invalid Neo4j read username format: {r_user}")

        edition = "community"
        enterprise_role_applied = False
        try:
            with self.write_driver.session(database="system", default_access_mode=neo4j.WRITE_ACCESS) as s:
                s.run(
                    f"CREATE USER `{r_user}` IF NOT EXISTS SET PASSWORD $pw CHANGE NOT REQUIRED",
                    pw=r_pw,
                ).consume()
                try:
                    self.read_driver.verify_connectivity()
                except Neo4jError:
                    s.run(
                        f"ALTER USER `{r_user}` SET PASSWORD $pw CHANGE NOT REQUIRED",
                        pw=r_pw,
                    ).consume()
                try:
                    s.run(f"GRANT ROLE reader TO `{r_user}`").consume()
                    enterprise_role_applied = True
                    edition = "enterprise"
                except Neo4jError:
                    edition = "community"
            return {
                "provisioned": True,
                "separateReadUser": True,
                "readUser": r_user,
                "edition": edition,
                "enterpriseRoleApplied": enterprise_role_applied,
            }
        except Exception as exc:
            logger.warning("Reader account provisioning skipped/failed: %s", type(exc).__name__)
            return {"provisioned": False, "separateReadUser": r_user != w_user, "error": str(exc)}

    def get_edition(self) -> str:
        try:
            rows = self.run_read("CALL dbms.components() YIELD edition RETURN edition LIMIT 1")
            if rows and rows[0].get("edition"):
                return str(rows[0]["edition"]).lower()
        except Exception:
            pass
        return "unknown"

    def check_health(self) -> Dict[str, Any]:
        try:
            self.read_driver.verify_connectivity()
            rows = self.run_read("RETURN 1 AS ok")
            return {
                "connected": bool(rows and rows[0].get("ok") == 1),
                "database": self.settings.neo4j_database,
                "uri_scheme": self.settings.neo4j_uri.split("://")[0],
            }
        except Exception as exc:
            return {
                "connected": False,
                "database": self.settings.neo4j_database,
                "error": str(exc),
            }
