"""
db.py
Unified Database Repository for SMART FLYING INSIGHTS.

Supports SQLite (default local database) with a clean repository interface
that can be switched to Supabase (PostgreSQL) by setting DB_BACKEND=supabase
in backend/.env and running backend/supabase_schema.sql in your Supabase project.
"""

import json
import os
import sqlite3
from typing import Any, Dict, List, Optional


class DatabaseRepository:
    """Abstract interface implemented by SQLiteRepository and SupabaseRepository."""

    def init_schema(self) -> None:
        raise NotImplementedError

    # --- Users ---
    def get_user(self, user_id: int) -> Optional[Dict[str, Any]]:
        raise NotImplementedError

    def get_user_by_identifier(self, identifier: str) -> Optional[Dict[str, Any]]:
        raise NotImplementedError

    def get_user_by_phone(self, phone: str) -> Optional[Dict[str, Any]]:
        raise NotImplementedError

    def get_all_users(self) -> List[Dict[str, Any]]:
        raise NotImplementedError

    def create_user(
        self,
        login_method: str,
        identifier: str,
        name: Optional[str] = None,
        password_hash: Optional[str] = None,
        phone: Optional[str] = None,
        gender: Optional[str] = None,
        academic_info: Optional[str] = None,
        is_admin: int = 0,
        profile_complete: int = 0,
    ) -> Dict[str, Any]:
        raise NotImplementedError

    def update_user(self, user_id: int, fields: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        raise NotImplementedError

    def is_phone_taken(self, phone: str, exclude_user_id: int) -> bool:
        raise NotImplementedError

    # --- Flights ---
    def list_flights_for_user(self, user_id: int) -> List[Dict[str, Any]]:
        raise NotImplementedError

    def list_all_flights(self) -> List[Dict[str, Any]]:
        raise NotImplementedError

    def get_flight(self, flight_id: int) -> Optional[Dict[str, Any]]:
        raise NotImplementedError

    def create_flight(self, flight_data: Dict[str, Any]) -> Dict[str, Any]:
        raise NotImplementedError

    def delete_flight(self, flight_id: int) -> bool:
        raise NotImplementedError

    def get_next_flight_number(self, user_id: int) -> int:
        raise NotImplementedError

    # --- Instructor Remarks ---
    def get_remark(self, flight_id: int) -> Optional[Dict[str, Any]]:
        raise NotImplementedError

    def create_remark_if_missing(
        self, flight_id: int, instructor_name: str, instructor_title: str, remark: str
    ) -> Dict[str, Any]:
        raise NotImplementedError

    # --- Auth Tokens (OTP & Password Reset) ---
    def save_auth_token(
        self,
        target: str,
        token_type: str,
        delivery_method: str,
        code_hash: str,
        expires_at: float,
    ) -> None:
        raise NotImplementedError

    def get_auth_token(self, target: str, token_type: str) -> Optional[Dict[str, Any]]:
        raise NotImplementedError

    def increment_auth_token_attempts(self, token_id: int) -> int:
        raise NotImplementedError

    def delete_auth_token(self, target: str, token_type: str) -> None:
        raise NotImplementedError

    # --- Rate Limits ---
    def prune_and_count_rate_limit(
        self, scope: str, scope_key: str, window_start: float
    ) -> int:
        raise NotImplementedError

    def record_rate_limit(self, scope: str, scope_key: str, timestamp: float) -> None:
        raise NotImplementedError


class SQLiteRepository(DatabaseRepository):
    """Complete single-file SQLite database implementation."""

    def __init__(self, db_path: str):
        self.db_path = db_path
        os.makedirs(os.path.dirname(os.path.abspath(db_path)), exist_ok=True)

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path, timeout=30)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA busy_timeout = 30000")
        conn.execute("PRAGMA journal_mode = WAL")
        conn.execute("PRAGMA foreign_keys = ON")
        return conn

    def init_schema(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS users (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    login_method TEXT NOT NULL,
                    email TEXT UNIQUE,
                    phone TEXT,
                    name TEXT,
                    gender TEXT,
                    academic_info TEXT,
                    password_hash TEXT,
                    otp_hash TEXT,
                    otp_expires_at REAL,
                    is_admin INTEGER NOT NULL DEFAULT 0,
                    profile_complete INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                );

                CREATE TABLE IF NOT EXISTS flights (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id INTEGER,
                    flight_number INTEGER,
                    name TEXT NOT NULL,
                    original_filename TEXT,
                    stored_filename TEXT NOT NULL,
                    is_base_flight INTEGER NOT NULL DEFAULT 0,
                    start_time TEXT,
                    end_time TEXT,
                    point_count INTEGER NOT NULL DEFAULT 0,
                    duration_s REAL NOT NULL DEFAULT 0,
                    duration_hms TEXT,
                    total_distance_km REAL NOT NULL DEFAULT 0,
                    avg_speed_kmh REAL NOT NULL DEFAULT 0,
                    max_speed_kmh REAL NOT NULL DEFAULT 0,
                    min_speed_kmh REAL NOT NULL DEFAULT 0,
                    min_alt_m REAL NOT NULL DEFAULT 0,
                    max_alt_m REAL NOT NULL DEFAULT 0,
                    avg_alt_m REAL NOT NULL DEFAULT 0,
                    alt_variation_m REAL NOT NULL DEFAULT 0,
                    avg_climb_rate_ms REAL NOT NULL DEFAULT 0,
                    avg_descent_rate_ms REAL NOT NULL DEFAULT 0,
                    max_climb_rate_ms REAL NOT NULL DEFAULT 0,
                    max_descent_rate_ms REAL NOT NULL DEFAULT 0,
                    speed_consistency_score REAL NOT NULL DEFAULT 0,
                    altitude_stability_score REAL NOT NULL DEFAULT 0,
                    flight_stability_score REAL NOT NULL DEFAULT 0,
                    overall_index REAL NOT NULL DEFAULT 0,
                    metrics_json TEXT NOT NULL,
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                );

                CREATE INDEX IF NOT EXISTS idx_flights_user_id ON flights(user_id);

                CREATE TABLE IF NOT EXISTS flight_plans (
                    flight_id INTEGER PRIMARY KEY,
                    planned_speed_kmh REAL,
                    planned_distance_km REAL,
                    planned_duration_hms TEXT,
                    route_label TEXT,
                    FOREIGN KEY (flight_id) REFERENCES flights(id) ON DELETE CASCADE
                );

                CREATE TABLE IF NOT EXISTS instructor_remarks (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    flight_id INTEGER NOT NULL UNIQUE,
                    instructor_name TEXT NOT NULL,
                    instructor_title TEXT NOT NULL,
                    remark TEXT NOT NULL,
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                );

                CREATE TABLE IF NOT EXISTS otp_verifications (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    target TEXT NOT NULL,
                    purpose TEXT NOT NULL,
                    delivery_method TEXT NOT NULL,
                    otp_hash TEXT NOT NULL,
                    attempts INTEGER NOT NULL DEFAULT 0,
                    expires_at REAL NOT NULL,
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                );

                CREATE INDEX IF NOT EXISTS idx_otp_verifications_lookup
                    ON otp_verifications(target, purpose);

                CREATE TABLE IF NOT EXISTS reset_rate_limits (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    scope TEXT NOT NULL,
                    scope_key TEXT NOT NULL,
                    requested_at REAL NOT NULL
                );

                CREATE INDEX IF NOT EXISTS idx_rate_limits_lookup
                    ON reset_rate_limits(scope, scope_key);
                """
            )

    # --- Users ---
    def _row_to_user(self, row: Optional[sqlite3.Row]) -> Optional[Dict[str, Any]]:
        if not row:
            return None
        d = dict(row)
        d["identifier"] = d.get("email") or d.get("phone") or ""
        return d

    def get_user(self, user_id: int) -> Optional[Dict[str, Any]]:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
            return self._row_to_user(row)

    def get_user_by_identifier(self, identifier: str) -> Optional[Dict[str, Any]]:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM users WHERE email = ? OR phone = ?",
                (identifier, identifier),
            ).fetchone()
            return self._row_to_user(row)

    def get_user_by_phone(self, phone: str) -> Optional[Dict[str, Any]]:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM users WHERE phone = ?", (phone,)).fetchone()
            return self._row_to_user(row)

    def get_all_users(self) -> List[Dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute("SELECT * FROM users ORDER BY created_at DESC").fetchall()
            return [self._row_to_user(r) for r in rows]

    def create_user(
        self,
        login_method: str,
        identifier: str,
        name: Optional[str] = None,
        password_hash: Optional[str] = None,
        phone: Optional[str] = None,
        gender: Optional[str] = None,
        academic_info: Optional[str] = None,
        is_admin: int = 0,
        profile_complete: int = 0,
    ) -> Dict[str, Any]:
        email_val = None if login_method == "phone" else identifier
        phone_val = identifier if (login_method == "phone" and not phone) else phone
        with self._connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO users (
                    login_method, email, phone, name, gender, academic_info,
                    password_hash, is_admin, profile_complete
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    login_method,
                    email_val,
                    phone_val,
                    name,
                    gender,
                    academic_info,
                    password_hash,
                    is_admin,
                    profile_complete,
                ),
            )
            user_id = cur.lastrowid
            row = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
            return self._row_to_user(row)

    def update_user(self, user_id: int, fields: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        if not fields:
            return self.get_user(user_id)
        mapped = dict(fields)
        if "identifier" in mapped:
            mapped["email"] = mapped.pop("identifier")
        allowed = {
            "login_method", "email", "phone", "name", "gender", "academic_info",
            "password_hash", "otp_hash", "otp_expires_at", "is_admin", "profile_complete",
        }
        filtered = {k: v for k, v in mapped.items() if k in allowed}
        if not filtered:
            return self.get_user(user_id)
        assignments = ", ".join(f"{k} = ?" for k in filtered)
        values = list(filtered.values()) + [user_id]
        with self._connect() as conn:
            conn.execute(
                f"UPDATE users SET {assignments}, updated_at = CURRENT_TIMESTAMP WHERE id = ?",
                values,
            )
            row = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
            return self._row_to_user(row)

    def is_phone_taken(self, phone: str, exclude_user_id: int) -> bool:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT id FROM users WHERE phone = ? AND id != ?",
                (phone, exclude_user_id),
            ).fetchone()
            return row is not None

    # --- Flights ---
    def _row_to_flight(self, row: sqlite3.Row) -> Dict[str, Any]:
        d = dict(row)
        metrics = json.loads(d.pop("metrics_json"))
        metrics["id"] = d["id"]
        metrics["user_id"] = d["user_id"]
        metrics["display_id"] = d["flight_number"] or d["id"]
        metrics["original_filename"] = d["original_filename"]
        metrics["stored_filename"] = d["stored_filename"]
        metrics["is_upload"] = not bool(d["is_base_flight"])
        return metrics

    def list_flights_for_user(self, user_id: int) -> List[Dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM flights WHERE user_id = ? AND is_base_flight = 0 ORDER BY id ASC",
                (user_id,),
            ).fetchall()
            flights = []
            for idx, row in enumerate(rows, start=1):
                f = self._row_to_flight(row)
                f["display_id"] = idx
                flights.append(f)
            return flights

    def list_all_flights(self) -> List[Dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute("SELECT * FROM flights ORDER BY id ASC").fetchall()
            return [self._row_to_flight(r) for r in rows]

    def get_flight(self, flight_id: int) -> Optional[Dict[str, Any]]:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM flights WHERE id = ?", (flight_id,)).fetchone()
            return self._row_to_flight(row) if row else None

    def get_next_flight_number(self, user_id: int) -> int:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT COUNT(*) AS cnt FROM flights WHERE user_id = ? AND is_base_flight = 0",
                (user_id,),
            ).fetchone()
            return (row["cnt"] if row else 0) + 1

    def create_flight(self, flight_data: Dict[str, Any]) -> Dict[str, Any]:
        metrics_payload = json.dumps(flight_data["metrics"])
        m = flight_data["metrics"]
        with self._connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO flights (
                    user_id, flight_number, name, original_filename, stored_filename,
                    is_base_flight, start_time, end_time, point_count, duration_s,
                    duration_hms, total_distance_km, avg_speed_kmh, max_speed_kmh,
                    min_speed_kmh, min_alt_m, max_alt_m, avg_alt_m, alt_variation_m,
                    avg_climb_rate_ms, avg_descent_rate_ms, max_climb_rate_ms,
                    max_descent_rate_ms, speed_consistency_score,
                    altitude_stability_score, flight_stability_score, overall_index,
                    metrics_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    flight_data.get("user_id"),
                    flight_data.get("flight_number"),
                    m["name"],
                    flight_data.get("original_filename"),
                    flight_data["stored_filename"],
                    1 if flight_data.get("is_base_flight") else 0,
                    m.get("start_time"),
                    m.get("end_time"),
                    m.get("point_count", 0),
                    m.get("duration_s", 0),
                    m.get("duration_hms"),
                    m.get("total_distance_km", 0),
                    m.get("avg_speed_kmh", 0),
                    m.get("max_speed_kmh", 0),
                    m.get("min_speed_kmh", 0),
                    m.get("min_alt_m", 0),
                    m.get("max_alt_m", 0),
                    m.get("avg_alt_m", 0),
                    m.get("alt_variation_m", 0),
                    m.get("avg_climb_rate_ms", 0),
                    m.get("avg_descent_rate_ms", 0),
                    m.get("max_climb_rate_ms", 0),
                    m.get("max_descent_rate_ms", 0),
                    m.get("speed_consistency_score", 0),
                    m.get("altitude_stability_score", 0),
                    m.get("flight_stability_score", 0),
                    m.get("overall_index", 0),
                    metrics_payload,
                ),
            )
            fid = cur.lastrowid
            row = conn.execute("SELECT * FROM flights WHERE id = ?", (fid,)).fetchone()
            return self._row_to_flight(row)

    def delete_flight(self, flight_id: int) -> bool:
        with self._connect() as conn:
            conn.execute("DELETE FROM instructor_remarks WHERE flight_id = ?", (flight_id,))
            cur = conn.execute("DELETE FROM flights WHERE id = ?", (flight_id,))
            return cur.rowcount > 0

    # --- Instructor Remarks ---
    def get_remark(self, flight_id: int) -> Optional[Dict[str, Any]]:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM instructor_remarks WHERE flight_id = ?", (flight_id,)
            ).fetchone()
            return dict(row) if row else None

    def create_remark_if_missing(
        self, flight_id: int, instructor_name: str, instructor_title: str, remark: str
    ) -> Dict[str, Any]:
        with self._connect() as conn:
            conn.execute(
                """
                INSERT OR IGNORE INTO instructor_remarks (
                    flight_id, instructor_name, instructor_title, remark
                ) VALUES (?, ?, ?, ?)
                """,
                (flight_id, instructor_name, instructor_title, remark),
            )
            row = conn.execute(
                "SELECT * FROM instructor_remarks WHERE flight_id = ?", (flight_id,)
            ).fetchone()
            return dict(row)

    # --- OTP Verifications (Hashed OTPs) ---
    def save_auth_token(
        self,
        target: str,
        token_type: str,
        delivery_method: str,
        code_hash: str,
        expires_at: float,
    ) -> None:
        with self._connect() as conn:
            conn.execute(
                "DELETE FROM otp_verifications WHERE target = ? AND purpose = ?",
                (target, token_type),
            )
            conn.execute(
                """
                INSERT INTO otp_verifications (target, purpose, delivery_method, otp_hash, expires_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (target, token_type, delivery_method, code_hash, expires_at),
            )
            conn.execute(
                "UPDATE users SET otp_hash = ?, otp_expires_at = ?, updated_at = CURRENT_TIMESTAMP WHERE email = ? OR phone = ?",
                (code_hash, expires_at, target, target),
            )

    def get_auth_token(self, target: str, token_type: str) -> Optional[Dict[str, Any]]:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT *, otp_hash AS code_hash FROM otp_verifications WHERE target = ? AND purpose = ? ORDER BY id DESC LIMIT 1",
                (target, token_type),
            ).fetchone()
            return dict(row) if row else None

    def increment_auth_token_attempts(self, token_id: int) -> int:
        with self._connect() as conn:
            conn.execute(
                "UPDATE otp_verifications SET attempts = attempts + 1 WHERE id = ?",
                (token_id,),
            )
            row = conn.execute(
                "SELECT attempts FROM otp_verifications WHERE id = ?", (token_id,)
            ).fetchone()
            return row["attempts"] if row else 0

    def delete_auth_token(self, target: str, token_type: str) -> None:
        with self._connect() as conn:
            conn.execute(
                "DELETE FROM otp_verifications WHERE target = ? AND purpose = ?",
                (target, token_type),
            )

    # --- Rate Limits ---
    def prune_and_count_rate_limit(
        self, scope: str, scope_key: str, window_start: float
    ) -> int:
        with self._connect() as conn:
            conn.execute(
                "DELETE FROM reset_rate_limits WHERE requested_at < ?",
                (window_start,),
            )
            row = conn.execute(
                "SELECT COUNT(*) AS cnt FROM reset_rate_limits WHERE scope = ? AND scope_key = ? AND requested_at >= ?",
                (scope, scope_key, window_start),
            ).fetchone()
            return row["cnt"] if row else 0

    def record_rate_limit(self, scope: str, scope_key: str, timestamp: float) -> None:
        with self._connect() as conn:
            conn.execute(
                "INSERT INTO reset_rate_limits (scope, scope_key, requested_at) VALUES (?, ?, ?)",
                (scope, scope_key, timestamp),
            )


class SupabaseRepository(DatabaseRepository):
    """
    Future-ready Supabase (PostgreSQL) repository.
    To enable:
      1. Run backend/supabase_schema.sql in your Supabase SQL Editor.
      2. Install `supabase` (`pip install supabase`).
      3. Set DB_BACKEND=supabase, SUPABASE_URL, and SUPABASE_SERVICE_ROLE_KEY in backend/.env.
    """

    def __init__(self, url: str, key: str):
        try:
            from supabase import create_client
        except ImportError as exc:
            raise RuntimeError(
                "supabase package is not installed. Run: pip install supabase"
            ) from exc
        self.client = create_client(url, key)

    def init_schema(self) -> None:
        # Schema is managed via backend/supabase_schema.sql in Supabase.
        pass

    def _row_to_user(self, row: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
        if not row:
            return None
        d = dict(row)
        d["identifier"] = d.get("email") or d.get("phone") or ""
        return d

    def get_user(self, user_id: int) -> Optional[Dict[str, Any]]:
        res = self.client.table("users").select("*").eq("id", user_id).limit(1).execute()
        return self._row_to_user(res.data[0]) if res.data else None

    def get_user_by_identifier(self, identifier: str) -> Optional[Dict[str, Any]]:
        res = (
            self.client.table("users")
            .select("*")
            .or_(f"email.eq.{identifier},phone.eq.{identifier}")
            .limit(1)
            .execute()
        )
        return self._row_to_user(res.data[0]) if res.data else None

    def get_user_by_phone(self, phone: str) -> Optional[Dict[str, Any]]:
        res = self.client.table("users").select("*").eq("phone", phone).limit(1).execute()
        return self._row_to_user(res.data[0]) if res.data else None

    def get_all_users(self) -> List[Dict[str, Any]]:
        res = self.client.table("users").select("*").order("created_at", desc=True).execute()
        return [self._row_to_user(r) for r in (res.data or [])]

    def create_user(self, login_method: str, identifier: str, **kwargs) -> Dict[str, Any]:
        email_val = None if login_method == "phone" else identifier
        phone_val = kwargs.pop("phone", None)
        if login_method == "phone" and not phone_val:
            phone_val = identifier
        payload = {"login_method": login_method, "email": email_val, "phone": phone_val, **kwargs}
        try:
            res = self.client.table("users").insert(payload).execute()
            return self._row_to_user(res.data[0])
        except Exception as exc:
            if "23505" in str(exc) and "users_pkey" in str(exc):
                latest = self.client.table("users").select("id").order("id", desc=True).limit(1).execute()
                next_id = (latest.data[0]["id"] if latest.data else 0) + 1
                payload["id"] = next_id
                res = self.client.table("users").insert(payload).execute()
                return self._row_to_user(res.data[0])
            raise

    def update_user(self, user_id: int, fields: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        mapped = dict(fields)
        if "identifier" in mapped:
            mapped["email"] = mapped.pop("identifier")
        res = self.client.table("users").update(mapped).eq("id", user_id).execute()
        return self._row_to_user(res.data[0]) if res.data else None

    def is_phone_taken(self, phone: str, exclude_user_id: int) -> bool:
        res = (
            self.client.table("users")
            .select("id")
            .eq("phone", phone)
            .neq("id", exclude_user_id)
            .limit(1)
            .execute()
        )
        return bool(res.data)

    def _row_to_flight(self, row: Dict[str, Any]) -> Dict[str, Any]:
        metrics = row.get("metrics_json")
        if isinstance(metrics, str):
            metrics = json.loads(metrics)
        metrics = dict(metrics)
        metrics["id"] = row["id"]
        metrics["user_id"] = row.get("user_id")
        metrics["display_id"] = row.get("flight_number") or row["id"]
        metrics["original_filename"] = row.get("original_filename")
        metrics["stored_filename"] = row.get("stored_filename")
        metrics["is_upload"] = not bool(row.get("is_base_flight"))
        return metrics

    def list_flights_for_user(self, user_id: int) -> List[Dict[str, Any]]:
        res = (
            self.client.table("flights")
            .select("*")
            .eq("user_id", user_id)
            .eq("is_base_flight", False)
            .order("id")
            .execute()
        )
        flights = []
        for idx, row in enumerate(res.data or [], start=1):
            f = self._row_to_flight(row)
            f["display_id"] = idx
            flights.append(f)
        return flights

    def list_all_flights(self) -> List[Dict[str, Any]]:
        res = self.client.table("flights").select("*").order("id").execute()
        return [self._row_to_flight(r) for r in (res.data or [])]

    def get_flight(self, flight_id: int) -> Optional[Dict[str, Any]]:
        res = self.client.table("flights").select("*").eq("id", flight_id).limit(1).execute()
        return self._row_to_flight(res.data[0]) if res.data else None

    def get_next_flight_number(self, user_id: int) -> int:
        res = (
            self.client.table("flights")
            .select("id", count="exact")
            .eq("user_id", user_id)
            .eq("is_base_flight", False)
            .execute()
        )
        return (res.count or 0) + 1

    def create_flight(self, flight_data: Dict[str, Any]) -> Dict[str, Any]:
        m = flight_data["metrics"]
        payload = {
            "user_id": flight_data.get("user_id"),
            "flight_number": flight_data.get("flight_number"),
            "name": m["name"],
            "original_filename": flight_data.get("original_filename"),
            "stored_filename": flight_data["stored_filename"],
            "is_base_flight": bool(flight_data.get("is_base_flight", False)),
            "start_time": m.get("start_time"),
            "end_time": m.get("end_time"),
            "point_count": m.get("point_count", 0),
            "duration_s": m.get("duration_s", 0),
            "duration_hms": m.get("duration_hms"),
            "total_distance_km": m.get("total_distance_km", 0),
            "avg_speed_kmh": m.get("avg_speed_kmh", 0),
            "max_speed_kmh": m.get("max_speed_kmh", 0),
            "min_speed_kmh": m.get("min_speed_kmh", 0),
            "min_alt_m": m.get("min_alt_m", 0),
            "max_alt_m": m.get("max_alt_m", 0),
            "avg_alt_m": m.get("avg_alt_m", 0),
            "alt_variation_m": m.get("alt_variation_m", 0),
            "avg_climb_rate_ms": m.get("avg_climb_rate_ms", 0),
            "avg_descent_rate_ms": m.get("avg_descent_rate_ms", 0),
            "max_climb_rate_ms": m.get("max_climb_rate_ms", 0),
            "max_descent_rate_ms": m.get("max_descent_rate_ms", 0),
            "speed_consistency_score": m.get("speed_consistency_score", 0),
            "altitude_stability_score": m.get("altitude_stability_score", 0),
            "flight_stability_score": m.get("flight_stability_score", 0),
            "overall_index": m.get("overall_index", 0),
            "metrics_json": m,
        }
        try:
            res = self.client.table("flights").insert(payload).execute()
            return self._row_to_flight(res.data[0])
        except Exception as exc:
            if "23505" in str(exc) and "flights_pkey" in str(exc):
                latest = self.client.table("flights").select("id").order("id", desc=True).limit(1).execute()
                payload["id"] = (latest.data[0]["id"] if latest.data else 0) + 1
                res = self.client.table("flights").insert(payload).execute()
                return self._row_to_flight(res.data[0])
            raise

    def delete_flight(self, flight_id: int) -> bool:
        self.client.table("instructor_remarks").delete().eq("flight_id", flight_id).execute()
        res = self.client.table("flights").delete().eq("id", flight_id).execute()
        return bool(res.data)

    def get_remark(self, flight_id: int) -> Optional[Dict[str, Any]]:
        res = (
            self.client.table("instructor_remarks")
            .select("*")
            .eq("flight_id", flight_id)
            .limit(1)
            .execute()
        )
        return res.data[0] if res.data else None

    def create_remark_if_missing(
        self, flight_id: int, instructor_name: str, instructor_title: str, remark: str
    ) -> Dict[str, Any]:
        existing = self.get_remark(flight_id)
        if existing:
            return existing
        res = (
            self.client.table("instructor_remarks")
            .insert(
                {
                    "flight_id": flight_id,
                    "instructor_name": instructor_name,
                    "instructor_title": instructor_title,
                    "remark": remark,
                }
            )
            .execute()
        )
        return res.data[0]

    def save_auth_token(
        self, target: str, token_type: str, delivery_method: str, code_hash: str, expires_at: float
    ) -> None:
        self.delete_auth_token(target, token_type)
        self.client.table("otp_verifications").insert(
            {
                "target": target,
                "purpose": token_type,
                "delivery_method": delivery_method,
                "otp_hash": code_hash,
                "expires_at": expires_at,
            }
        ).execute()

    def get_auth_token(self, target: str, token_type: str) -> Optional[Dict[str, Any]]:
        res = (
            self.client.table("otp_verifications")
            .select("*")
            .eq("target", target)
            .eq("purpose", token_type)
            .order("id", desc=True)
            .limit(1)
            .execute()
        )
        if not res.data:
            return None
        row = dict(res.data[0])
        row["code_hash"] = row.get("otp_hash")
        return row

    def increment_auth_token_attempts(self, token_id: int) -> int:
        res = self.client.table("otp_verifications").select("attempts").eq("id", token_id).limit(1).execute()
        current = res.data[0]["attempts"] if res.data else 0
        new_attempts = current + 1
        self.client.table("otp_verifications").update({"attempts": new_attempts}).eq("id", token_id).execute()
        return new_attempts

    def delete_auth_token(self, target: str, token_type: str) -> None:
        self.client.table("otp_verifications").delete().eq("target", target).eq("purpose", token_type).execute()

    def prune_and_count_rate_limit(self, scope: str, scope_key: str, window_start: float) -> int:
        self.client.table("reset_rate_limits").delete().lt("requested_at", window_start).execute()
        res = (
            self.client.table("reset_rate_limits")
            .select("id", count="exact")
            .eq("scope", scope)
            .eq("scope_key", scope_key)
            .gte("requested_at", window_start)
            .execute()
        )
        return res.count or 0

    def record_rate_limit(self, scope: str, scope_key: str, timestamp: float) -> None:
        self.client.table("reset_rate_limits").insert(
            {"scope": scope, "scope_key": scope_key, "requested_at": timestamp}
        ).execute()


def get_db(base_dir: Optional[str] = None) -> DatabaseRepository:
    backend = os.environ.get("DB_BACKEND", "sqlite").strip().lower()
    if backend == "supabase":
        url = os.environ.get("SUPABASE_URL", "").strip()
        key = os.environ.get("SUPABASE_SERVICE_ROLE_KEY", "").strip()
        if not url or not key:
            raise RuntimeError("SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY must be set when DB_BACKEND=supabase.")
        return SupabaseRepository(url, key)

    if base_dir is None:
        base_dir = os.path.dirname(os.path.abspath(__file__))
    if os.environ.get("VERCEL"):
        return SQLiteRepository("/tmp/flightdash.db")
    raw_path = os.environ.get("SQLITE_DB_PATH", os.path.join("data", "flightdash.db"))
    db_path = raw_path if os.path.isabs(raw_path) else os.path.join(base_dir, raw_path)
    return SQLiteRepository(db_path)
