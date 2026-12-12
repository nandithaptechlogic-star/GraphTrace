"""Neo4j driver manager separating read-only exploration from ingestion writes."""

from __future__ import annotations

import logging
from contextlib import contextmanager
from typing import Any, Dict, Iterator, List, Optional

import neo4j
from neo4j import Driver, GraphDatabase, Session
from neo4j.exceptions import DriverError, Neo4jError

from app.config import Settings

logger = logging.getLogger("cognivex.db")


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
        with self.read_session() as session:
            result = session.run(
                cypher,
                parameters=params or {},
                timeout=self.settings.graph_query_timeout_sec,
            )
            return [dict(record) for record in result]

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
