"""SQLite persistence for sessions, idempotent requests, handoffs and logs."""
from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

SCHEMA = """
PRAGMA journal_mode=WAL;

CREATE TABLE IF NOT EXISTS sessions (
    session_id TEXT PRIMARY KEY,
    visitor_id TEXT NOT NULL,
    mode TEXT NOT NULL,
    step TEXT NOT NULL,
    group_name TEXT NOT NULL DEFAULT 'constrained_ai',
    state_json TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_sessions_visitor ON sessions(visitor_id);

CREATE TABLE IF NOT EXISTS request_log (
    visitor_id TEXT NOT NULL,
    request_id TEXT NOT NULL,
    fingerprint TEXT NOT NULL,
    response_json TEXT NOT NULL,
    created_at TEXT NOT NULL,
    PRIMARY KEY (visitor_id, request_id)
);

CREATE TABLE IF NOT EXISTS handoffs (
    handoff_id TEXT PRIMARY KEY,
    session_id TEXT NOT NULL,
    visitor_id TEXT NOT NULL,
    mode TEXT NOT NULL,
    group_name TEXT NOT NULL,
    request_id TEXT,
    question TEXT NOT NULL,
    topics_json TEXT NOT NULL,
    product_id TEXT,
    verified_facts_json TEXT NOT NULL DEFAULT '[]',
    pending_json TEXT NOT NULL DEFAULT '[]',
    status TEXT NOT NULL DEFAULT 'pending',
    created_at TEXT NOT NULL,
    answered_at TEXT,
    first_effective_at TEXT,
    human_handling_ms INTEGER,
    staff_message TEXT,
    staff_alias TEXT,
    reply_json TEXT
);
CREATE INDEX IF NOT EXISTS idx_handoffs_status ON handoffs(status, created_at);
CREATE INDEX IF NOT EXISTS idx_handoffs_session ON handoffs(session_id);

CREATE TABLE IF NOT EXISTS turn_logs (
    log_id TEXT PRIMARY KEY,
    case_id TEXT,
    group_name TEXT NOT NULL,
    session_id TEXT NOT NULL,
    request_id TEXT NOT NULL,
    catalog_version TEXT,
    policy_version TEXT,
    model_version TEXT,
    ranker_version TEXT,
    ranker_fallback_reason TEXT,
    app_version TEXT,
    candidate_ids_json TEXT NOT NULL DEFAULT '[]',
    displayed_ids_json TEXT NOT NULL DEFAULT '[]',
    raw_model_reply TEXT,
    final_reply TEXT,
    reply_by TEXT,
    status TEXT,
    user_message TEXT,
    mode TEXT,
    program_intercepted INTEGER NOT NULL DEFAULT 0,
    human_intercepted INTEGER NOT NULL DEFAULT 0,
    handoff_id TEXT,
    reason TEXT,
    evidence_ids_json TEXT NOT NULL DEFAULT '[]',
    first_effective_reply_ms INTEGER,
    human_handling_ms INTEGER,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_turn_logs_session ON turn_logs(session_id, created_at);
CREATE INDEX IF NOT EXISTS idx_turn_logs_case ON turn_logs(case_id, group_name);
"""


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class Store:
    def __init__(self, path: Path | str):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as conn:
            conn.executescript(SCHEMA)
            self._migrate(conn)

    @staticmethod
    def _columns(conn: sqlite3.Connection, table: str) -> set[str]:
        return {row[1] for row in conn.execute(f"PRAGMA table_info({table})")}

    def _migrate(self, conn: sqlite3.Connection) -> None:
        """Additive migration for databases created by the steps 1-2 build."""
        session_columns = {
            "group_name": "TEXT NOT NULL DEFAULT 'constrained_ai'",
        }
        for name, sql in session_columns.items():
            if name not in self._columns(conn, "sessions"):
                conn.execute(f"ALTER TABLE sessions ADD COLUMN {name} {sql}")
        handoff_columns = {
            "request_id": "TEXT",
            "verified_facts_json": "TEXT NOT NULL DEFAULT '[]'",
            "pending_json": "TEXT NOT NULL DEFAULT '[]'",
            "first_effective_at": "TEXT",
            "human_handling_ms": "INTEGER",
            "staff_alias": "TEXT",
        }
        for name, sql in handoff_columns.items():
            if name not in self._columns(conn, "handoffs"):
                conn.execute(f"ALTER TABLE handoffs ADD COLUMN {name} {sql}")
        log_columns = self._columns(conn, "turn_logs")
        for column in ("app_version", "ranker_fallback_reason", "user_message", "mode"):
            if column not in log_columns:
                conn.execute(f"ALTER TABLE turn_logs ADD COLUMN {column} TEXT")
        conn.commit()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.path, timeout=15)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA busy_timeout=15000")
        return conn

    @contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        conn = self._connect()
        try:
            conn.execute("BEGIN IMMEDIATE")
            yield conn
            conn.commit()
        except BaseException:
            conn.rollback()
            raise
        finally:
            conn.close()

    # -- sessions ---------------------------------------------------------
    def get_session(self, session_id: str) -> sqlite3.Row | None:
        with self._connect() as conn:
            return conn.execute(
                "SELECT * FROM sessions WHERE session_id = ?", (session_id,)
            ).fetchone()

    def create_session(
        self,
        session_id: str,
        visitor_id: str,
        mode: str,
        state: dict[str, Any],
        group_name: str = "constrained_ai",
    ) -> None:
        now = utc_now()
        with self._connect() as conn:
            conn.execute(
                "INSERT INTO sessions"
                " (session_id, visitor_id, mode, step, group_name, state_json, created_at, updated_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    session_id,
                    visitor_id,
                    mode,
                    "new",
                    group_name,
                    json.dumps(state, ensure_ascii=False),
                    now,
                    now,
                ),
            )

    def save_session(
        self,
        session_id: str,
        mode: str,
        step: str,
        state: dict[str, Any],
        conn: sqlite3.Connection | None = None,
    ) -> None:
        sql = "UPDATE sessions SET mode=?, step=?, state_json=?, updated_at=? WHERE session_id=?"
        params = (mode, step, json.dumps(state, ensure_ascii=False), utc_now(), session_id)
        if conn is not None:
            conn.execute(sql, params)
            return
        with self._connect() as own:
            own.execute(sql, params)

    # -- idempotency ------------------------------------------------------
    def find_request(self, visitor_id: str, request_id: str) -> sqlite3.Row | None:
        with self._connect() as conn:
            return conn.execute(
                "SELECT * FROM request_log WHERE visitor_id=? AND request_id=?",
                (visitor_id, request_id),
            ).fetchone()

    def save_request(
        self,
        visitor_id: str,
        request_id: str,
        fingerprint: str,
        response: dict[str, Any],
        conn: sqlite3.Connection | None = None,
    ) -> None:
        sql = (
            "INSERT INTO request_log"
            " (visitor_id, request_id, fingerprint, response_json, created_at)"
            " VALUES (?, ?, ?, ?, ?)"
        )
        params = (
            visitor_id,
            request_id,
            fingerprint,
            json.dumps(response, ensure_ascii=False),
            utc_now(),
        )
        if conn is not None:
            conn.execute(sql, params)
            return
        with self._connect() as own:
            own.execute(sql, params)

    # -- handoffs ---------------------------------------------------------
    def create_handoff(
        self,
        handoff_id: str,
        session_id: str,
        visitor_id: str,
        mode: str,
        group_name: str,
        question: str,
        topics: list[str],
        product_id: str | None,
        request_id: str | None = None,
        verified_facts: list[dict[str, Any]] | None = None,
        pending: list[str] | None = None,
        conn: sqlite3.Connection | None = None,
    ) -> None:
        sql = (
            "INSERT INTO handoffs"
            " (handoff_id, session_id, visitor_id, mode, group_name, request_id,"
            "  question, topics_json, product_id, verified_facts_json, pending_json,"
            "  status, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'pending', ?)"
        )
        params = (
            handoff_id,
            session_id,
            visitor_id,
            mode,
            group_name,
            request_id,
            question,
            json.dumps(topics, ensure_ascii=False),
            product_id,
            json.dumps(verified_facts or [], ensure_ascii=False),
            json.dumps(pending or topics, ensure_ascii=False),
            utc_now(),
        )
        if conn is not None:
            conn.execute(sql, params)
            return
        with self._connect() as own:
            own.execute(sql, params)

    def get_handoff(self, handoff_id: str) -> sqlite3.Row | None:
        with self._connect() as conn:
            return conn.execute(
                "SELECT * FROM handoffs WHERE handoff_id=?", (handoff_id,)
            ).fetchone()

    def latest_handoff(self, session_id: str) -> sqlite3.Row | None:
        with self._connect() as conn:
            return conn.execute(
                "SELECT * FROM handoffs WHERE session_id=? ORDER BY created_at DESC, rowid DESC LIMIT 1",
                (session_id,),
            ).fetchone()

    def find_handoff_by_request(self, visitor_id: str, request_id: str) -> sqlite3.Row | None:
        with self._connect() as conn:
            return conn.execute(
                "SELECT * FROM handoffs WHERE visitor_id=? AND request_id=? ORDER BY created_at DESC LIMIT 1",
                (visitor_id, request_id),
            ).fetchone()

    def list_handoffs(self, status: str | None = None) -> list[sqlite3.Row]:
        with self._connect() as conn:
            if status:
                return conn.execute(
                    "SELECT * FROM handoffs WHERE status=? ORDER BY created_at", (status,)
                ).fetchall()
            return conn.execute("SELECT * FROM handoffs ORDER BY created_at").fetchall()

    def answer_handoff(
        self, handoff_id: str, message: str, reply: dict[str, Any], staff_alias: str | None = None
    ) -> sqlite3.Row | None:
        with self.transaction() as conn:
            row = conn.execute(
                "SELECT * FROM handoffs WHERE handoff_id=?", (handoff_id,)
            ).fetchone()
            if row is None or row["status"] != "pending":
                return None
            now = utc_now()
            created = row["created_at"]
            try:
                elapsed_ms = int(
                    (datetime.fromisoformat(now) - datetime.fromisoformat(created)).total_seconds()
                    * 1000
                )
            except ValueError:
                elapsed_ms = None
            conn.execute(
                "UPDATE handoffs SET status='answered', answered_at=?,"
                " human_handling_ms=?, staff_message=?, staff_alias=?, reply_json=? WHERE handoff_id=?",
                (now, elapsed_ms, message, staff_alias, json.dumps(reply, ensure_ascii=False), handoff_id),
            )
            return conn.execute(
                "SELECT * FROM handoffs WHERE handoff_id=?", (handoff_id,)
            ).fetchone()

    def mark_first_effective(self, handoff_id: str) -> None:
        """Record the first moment the customer could actually see the reply."""
        with self.transaction() as conn:
            row = conn.execute(
                "SELECT created_at, first_effective_at, staff_message FROM handoffs WHERE handoff_id=?",
                (handoff_id,),
            ).fetchone()
            if row is None or row["first_effective_at"] is not None:
                return
            now = utc_now()
            try:
                elapsed_ms = int(
                    (datetime.fromisoformat(now) - datetime.fromisoformat(row["created_at"])).total_seconds()
                    * 1000
                )
            except ValueError:
                elapsed_ms = None
            if elapsed_ms is not None:
                elapsed_ms = max(1, elapsed_ms)
            conn.execute(
                "UPDATE handoffs SET first_effective_at=? WHERE handoff_id=?",
                (now, handoff_id),
            )
            conn.execute(
                "UPDATE turn_logs SET first_effective_reply_ms=?, status='ok',"
                " reply_by='human', final_reply=?, reason='staff_answered',"
                " human_intercepted=1"
                " WHERE handoff_id=? AND first_effective_reply_ms IS NULL",
                (elapsed_ms, row["staff_message"], handoff_id),
            )

    @staticmethod
    def handoff_to_dict(row: sqlite3.Row) -> dict[str, Any]:
        return {
            "handoff_id": row["handoff_id"],
            "session_id": row["session_id"],
            "visitor_id": row["visitor_id"],
            "mode": row["mode"],
            "group": row["group_name"],
            "request_id": row["request_id"],
            "question": row["question"],
            "topics": json.loads(row["topics_json"]),
            "product_id": row["product_id"],
            "verified_facts": json.loads(row["verified_facts_json"] or "[]"),
            "pending_items": json.loads(row["pending_json"] or "[]"),
            "status": row["status"],
            "created_at": row["created_at"],
            "answered_at": row["answered_at"],
            "first_effective_at": row["first_effective_at"],
            "human_handling_ms": row["human_handling_ms"],
            "staff_message": row["staff_message"],
            "staff_alias": row["staff_alias"],
            "reply": json.loads(row["reply_json"]) if row["reply_json"] else None,
        }

    # -- turn logs --------------------------------------------------------
    def save_turn_log(self, log: dict[str, Any]) -> None:
        with self._connect() as conn:
            conn.execute(
                "INSERT INTO turn_logs"
                " (log_id, case_id, group_name, session_id, request_id, catalog_version,"
                "  policy_version, model_version, ranker_version, ranker_fallback_reason, app_version, candidate_ids_json,"
                "  displayed_ids_json, raw_model_reply, final_reply, reply_by, status,"
                "  user_message, mode, program_intercepted, human_intercepted, handoff_id, reason,"
                "  evidence_ids_json, first_effective_reply_ms, human_handling_ms, created_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    log["log_id"],
                    log.get("case_id"),
                    log["group"],
                    log["session_id"],
                    log["request_id"],
                    log.get("catalog_version"),
                    log.get("policy_version"),
                    log.get("model_version"),
                    log.get("ranker_version"),
                    log.get("ranker_fallback_reason"),
                    log.get("app_version"),
                    json.dumps(log.get("candidate_product_ids") or [], ensure_ascii=False),
                    json.dumps(log.get("displayed_product_ids") or [], ensure_ascii=False),
                    log.get("raw_model_reply"),
                    log.get("final_reply"),
                    log.get("reply_by"),
                    log.get("status"),
                    log.get("user_message"),
                    log.get("mode"),
                    1 if log.get("program_intercepted") else 0,
                    1 if log.get("human_intercepted") else 0,
                    log.get("handoff_id"),
                    log.get("reason"),
                    json.dumps(log.get("evidence_ids") or [], ensure_ascii=False),
                    log.get("first_effective_reply_ms"),
                    log.get("human_handling_ms"),
                    utc_now(),
                ),
            )

    def list_turn_logs(
        self,
        *,
        case_id: str | None = None,
        group: str | None = None,
        session_id: str | None = None,
        limit: int = 500,
    ) -> list[dict[str, Any]]:
        clauses: list[str] = []
        params: list[Any] = []
        if case_id:
            clauses.append("case_id=?")
            params.append(case_id)
        if group:
            clauses.append("group_name=?")
            params.append(group)
        if session_id:
            clauses.append("session_id=?")
            params.append(session_id)
        where = (" WHERE " + " AND ".join(clauses)) if clauses else ""
        params.append(max(1, min(int(limit), 5000)))
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM turn_logs" + where + " ORDER BY created_at, rowid LIMIT ?",
                params,
            ).fetchall()
        return [self.turn_log_to_dict(row) for row in rows]

    @staticmethod
    def turn_log_to_dict(row: sqlite3.Row) -> dict[str, Any]:
        return {
            "log_id": row["log_id"],
            "case_id": row["case_id"],
            "group": row["group_name"],
            "session_id": row["session_id"],
            "request_id": row["request_id"],
            "catalog_version": row["catalog_version"],
            "policy_version": row["policy_version"],
            "model_version": row["model_version"],
            "ranker_version": row["ranker_version"],
            "ranker_fallback_reason": row["ranker_fallback_reason"],
            "app_version": row["app_version"],
            "candidate_product_ids": json.loads(row["candidate_ids_json"] or "[]"),
            "displayed_product_ids": json.loads(row["displayed_ids_json"] or "[]"),
            "raw_model_reply": row["raw_model_reply"],
            "final_reply": row["final_reply"],
            "reply_by": row["reply_by"],
            "status": row["status"],
            "user_message": row["user_message"],
            "mode": row["mode"],
            "program_intercepted": bool(row["program_intercepted"]),
            "human_intercepted": bool(row["human_intercepted"]),
            "handoff_id": row["handoff_id"],
            "reason": row["reason"],
            "evidence_ids": json.loads(row["evidence_ids_json"] or "[]"),
            "first_effective_reply_ms": row["first_effective_reply_ms"],
            "human_handling_ms": row["human_handling_ms"],
            "created_at": row["created_at"],
        }
