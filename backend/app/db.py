from __future__ import annotations

import json
import logging
import time
from collections import OrderedDict
from datetime import datetime, timedelta, timezone
from typing import Any, Optional

import pymysql
from pymysql.cursors import DictCursor

from app.config import Settings, get_settings

logger = logging.getLogger(__name__)


class MemoryLRUCache:
    """Thread-safe-enough in-process LRU cache with TTL for local dev & DB fallback."""

    def __init__(self, max_size: int = 1024) -> None:
        self._max_size = max_size
        self._store: OrderedDict[str, tuple[float, Any]] = OrderedDict()

    def get(self, key: str) -> Optional[Any]:
        item = self._store.get(key)
        if item is None:
            return None
        expires_ts, value = item
        if time.time() > expires_ts:
            self._store.pop(key, None)
            return None
        self._store.move_to_end(key)
        return value

    def set(self, key: str, value: Any, ttl_seconds: int) -> None:
        expires_ts = time.time() + max(1, ttl_seconds)
        self._store[key] = (expires_ts, value)
        self._store.move_to_end(key)
        while len(self._store) > self._max_size:
            self._store.popitem(last=False)

    def clear(self) -> None:
        self._store.clear()


class DatabaseRepository:
    """
    MySQL/TDSQL persistence layer for:
      - amap_api_cache
      - analysis_runs
      - tool_call_logs
    Automatically falls back to in-memory LRU cache & run store when DB is not configured or unreachable.
    """

    def __init__(self, settings: Optional[Settings] = None) -> None:
        self.settings = settings or get_settings()
        self._memory_cache = MemoryLRUCache(max_size=2048)
        self._memory_runs: OrderedDict[str, dict[str, Any]] = OrderedDict()
        self._memory_tool_logs: list[dict[str, Any]] = []
        self._db_available: Optional[bool] = None
        self._last_db_check_ts: float = 0.0

    def _connect(self) -> Optional[pymysql.connections.Connection]:
        if not self.settings.has_db_config:
            self._db_available = False
            return None
        try:
            conn = pymysql.connect(
                host=self.settings.db_host,
                port=int(self.settings.db_port),
                user=self.settings.db_user,
                password=self.settings.db_password,
                database=self.settings.db_name,
                charset="utf8mb4",
                cursorclass=DictCursor,
                connect_timeout=4,
                read_timeout=6,
                write_timeout=6,
                autocommit=True,
            )
            self._db_available = True
            self._last_db_check_ts = time.time()
            return conn
        except Exception as exc:
            logger.warning("MySQL connection failed, falling back to memory store: %s", exc)
            self._db_available = False
            self._last_db_check_ts = time.time()
            return None

    def check_connection(self) -> bool:
        if not self.settings.has_db_config:
            return False
        if self._db_available is not None and (time.time() - self._last_db_check_ts) < 30:
            return self._db_available
        conn = self._connect()
        if conn is not None:
            try:
                with conn.cursor() as cur:
                    cur.execute("SELECT 1")
                return True
            except Exception:
                self._db_available = False
                return False
            finally:
                conn.close()
        return False

    @property
    def cache_backend(self) -> str:
        return "mysql" if self.check_connection() else "memory"

    # ---------------- Amap API Cache ----------------

    def get_cache(self, cache_key: str) -> Optional[Any]:
        # Fast-path L1 memory cache
        mem_val = self._memory_cache.get(cache_key)
        if mem_val is not None:
            return mem_val

        conn = self._connect()
        if conn is None:
            return None
        try:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT response_json, expires_at
                    FROM amap_api_cache
                    WHERE cache_key = %s
                    LIMIT 1
                    """,
                    (cache_key,),
                )
                row = cur.fetchone()
                if not row:
                    return None
                expires_at = row.get("expires_at")
                now_utc = datetime.now(timezone.utc).replace(tzinfo=None)
                if isinstance(expires_at, datetime) and expires_at < now_utc:
                    return None
                raw = row.get("response_json")
                parsed = json.loads(raw) if isinstance(raw, str) else raw
                self._memory_cache.set(cache_key, parsed, min(600, self.settings.amap_cache_ttl_seconds))
                return parsed
        except Exception as exc:
            logger.warning("get_cache DB error: %s", exc)
            return None
        finally:
            conn.close()

    def set_cache(
        self,
        cache_key: str,
        api_name: str,
        params: dict[str, Any],
        response_data: Any,
        ttl_seconds: Optional[int] = None,
    ) -> None:
        ttl = ttl_seconds or self.settings.amap_cache_ttl_seconds
        self._memory_cache.set(cache_key, response_data, ttl)

        conn = self._connect()
        if conn is None:
            return
        try:
            expires_at = (datetime.now(timezone.utc) + timedelta(seconds=ttl)).strftime("%Y-%m-%d %H:%M:%S")
            params_str = json.dumps(params, ensure_ascii=False)
            resp_str = json.dumps(response_data, ensure_ascii=False)
            with conn.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO amap_api_cache (cache_key, api_name, params_json, response_json, expires_at)
                    VALUES (%s, %s, %s, %s, %s)
                    ON DUPLICATE KEY UPDATE
                        api_name = VALUES(api_name),
                        params_json = VALUES(params_json),
                        response_json = VALUES(response_json),
                        expires_at = VALUES(expires_at)
                    """,
                    (cache_key[:128], api_name[:100], params_str, resp_str, expires_at),
                )
        except Exception as exc:
            logger.warning("set_cache DB error: %s", exc)
        finally:
            conn.close()

    # ---------------- Analysis Runs ----------------

    def save_run(
        self,
        run_id: str,
        city: str,
        brand: str,
        category: str,
        request_payload: dict[str, Any],
        result_payload: dict[str, Any],
    ) -> None:
        self._memory_runs[run_id] = result_payload
        self._memory_runs.move_to_end(run_id)
        while len(self._memory_runs) > 100:
            self._memory_runs.popitem(last=False)

        conn = self._connect()
        if conn is None:
            return
        try:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO analysis_runs (id, city, brand, category, request_json, result_json)
                    VALUES (%s, %s, %s, %s, %s, %s)
                    ON DUPLICATE KEY UPDATE
                        result_json = VALUES(result_json)
                    """,
                    (
                        run_id[:64],
                        city[:64],
                        brand[:100],
                        category[:64],
                        json.dumps(request_payload, ensure_ascii=False),
                        json.dumps(result_payload, ensure_ascii=False),
                    ),
                )
        except Exception as exc:
            logger.warning("save_run DB error: %s", exc)
        finally:
            conn.close()

    def get_run(self, run_id: str) -> Optional[dict[str, Any]]:
        if run_id in self._memory_runs:
            return self._memory_runs[run_id]

        conn = self._connect()
        if conn is None:
            return None
        try:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT result_json FROM analysis_runs WHERE id = %s LIMIT 1",
                    (run_id,),
                )
                row = cur.fetchone()
                if not row:
                    return None
                raw = row.get("result_json")
                parsed = json.loads(raw) if isinstance(raw, str) else raw
                self._memory_runs[run_id] = parsed
                return parsed
        except Exception as exc:
            logger.warning("get_run DB error: %s", exc)
            return None
        finally:
            conn.close()

    def list_runs(self, limit: int = 20, offset: int = 0) -> tuple[list[dict[str, Any]], int]:
        conn = self._connect()
        if conn is not None:
            try:
                with conn.cursor() as cur:
                    cur.execute("SELECT COUNT(*) AS cnt FROM analysis_runs")
                    total = int((cur.fetchone() or {}).get("cnt", 0))
                    cur.execute(
                        """
                        SELECT id, city, brand, category, result_json, created_at
                        FROM analysis_runs
                        ORDER BY created_at DESC
                        LIMIT %s OFFSET %s
                        """,
                        (int(limit), int(offset)),
                    )
                    rows = cur.fetchall()
                items: list[dict[str, Any]] = []
                for row in rows:
                    raw = row.get("result_json")
                    res = json.loads(raw) if isinstance(raw, str) else (raw or {})
                    cands = res.get("candidates") or []
                    top = cands[0] if cands else {}
                    created = row.get("created_at")
                    created_iso = (
                        created.isoformat() + "Z"
                        if isinstance(created, datetime)
                        else str(res.get("created_at") or "")
                    )
                    items.append(
                        {
                            "run_id": row["id"],
                            "city": row["city"],
                            "brand": row["brand"],
                            "category": row["category"],
                            "data_mode": res.get("data_mode", "demo"),
                            "candidate_count": len(cands),
                            "top_candidate_name": top.get("name", "-"),
                            "top_composite_score": float(top.get("composite_score", 0.0)),
                            "created_at": created_iso,
                        }
                    )
                return items, total
            except Exception as exc:
                logger.warning("list_runs DB error: %s", exc)
            finally:
                conn.close()

        # Memory fallback
        all_runs = list(reversed(self._memory_runs.values()))
        total = len(all_runs)
        sliced = all_runs[offset : offset + limit]
        items = []
        for res in sliced:
            cands = res.get("candidates") or []
            top = cands[0] if cands else {}
            items.append(
                {
                    "run_id": res["run_id"],
                    "city": res["city"],
                    "brand": res["brand"],
                    "category": res["category"],
                    "data_mode": res.get("data_mode", "demo"),
                    "candidate_count": len(cands),
                    "top_candidate_name": top.get("name", "-"),
                    "top_composite_score": float(top.get("composite_score", 0.0)),
                    "created_at": res.get("created_at", ""),
                }
            )
        return items, total

    # ---------------- Tool Call Logs ----------------

    def log_tool_calls(self, run_id: str, records: list[dict[str, Any]]) -> None:
        if not records:
            return
        self._memory_tool_logs.extend(records)
        if len(self._memory_tool_logs) > 2000:
            self._memory_tool_logs = self._memory_tool_logs[-1000:]

        conn = self._connect()
        if conn is None:
            return
        try:
            with conn.cursor() as cur:
                rows = [
                    (
                        run_id[:64],
                        str(r.get("tool_name", ""))[:100],
                        str(r.get("provider", "amap_mcp"))[:32],
                        json.dumps(r.get("params", {}), ensure_ascii=False),
                        str(r.get("status", "ok"))[:32],
                        int(r.get("latency_ms", 0)),
                        1 if r.get("cached") else 0,
                    )
                    for r in records
                ]
                cur.executemany(
                    """
                    INSERT INTO tool_call_logs
                        (run_id, tool_name, provider, params_json, status, latency_ms, cached)
                    VALUES (%s, %s, %s, %s, %s, %s, %s)
                    """,
                    rows,
                )
        except Exception as exc:
            logger.warning("log_tool_calls DB error: %s", exc)
        finally:
            conn.close()
