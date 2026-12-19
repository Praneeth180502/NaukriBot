"""
Centralized Cache Manager & Performance Monitoring.

Provides persistent SQLite-backed caching (with TTL, SHA-256 content hashing,
stampede/single-flight protection, and hit/miss/savings telemetry) for:
  - job_description
  - embedding
  - llm_response
  - scraping
"""
from __future__ import annotations

import hashlib
import json
import sqlite3
import threading
import time
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, Optional
from urllib.parse import urlparse, urlunparse

from app.core.config import settings
from app.core.logging import logger


@dataclass
class NamespaceStats:
    hits: int = 0
    misses: int = 0

    @property
    def total(self) -> int:
        return self.hits + self.misses

    @property
    def hit_rate(self) -> float:
        return round((self.hits / self.total) * 100, 2) if self.total else 0.0

    @property
    def miss_rate(self) -> float:
        return round((self.misses / self.total) * 100, 2) if self.total else 0.0


@dataclass
class CacheMetrics:
    namespaces: Dict[str, NamespaceStats] = field(default_factory=dict)
    time_saved_ms: float = 0.0
    llm_calls_avoided: int = 0
    tokens_saved: int = 0
    embeddings_reused: int = 0
    duplicate_jobs_avoided: int = 0
    latency_totals_ms: Dict[str, float] = field(default_factory=dict)
    latency_counts: Dict[str, int] = field(default_factory=dict)

    def _ns(self, namespace: str) -> NamespaceStats:
        if namespace not in self.namespaces:
            self.namespaces[namespace] = NamespaceStats()
        return self.namespaces[namespace]

    def record_hit(self, namespace: str) -> None:
        self._ns(namespace).hits += 1

    def record_miss(self, namespace: str) -> None:
        self._ns(namespace).misses += 1

    def record_observed_latency(self, namespace: str, ms: float) -> None:
        if ms < 0:
            return
        self.latency_totals_ms[namespace] = self.latency_totals_ms.get(namespace, 0.0) + ms
        self.latency_counts[namespace] = self.latency_counts.get(namespace, 0) + 1

    def get_average_latency(self, namespace: str) -> float:
        cnt = self.latency_counts.get(namespace, 0)
        if cnt <= 0:
            return 0.0
        return self.latency_totals_ms.get(namespace, 0.0) / cnt

    @property
    def total_hits(self) -> int:
        return sum(ns.hits for ns in self.namespaces.values())

    @property
    def total_misses(self) -> int:
        return sum(ns.misses for ns in self.namespaces.values())

    @property
    def hit_rate(self) -> float:
        total = self.total_hits + self.total_misses
        return round((self.total_hits / total) * 100, 2) if total else 0.0

    @property
    def miss_rate(self) -> float:
        total = self.total_hits + self.total_misses
        return round((self.total_misses / total) * 100, 2) if total else 0.0

    def to_dict(self) -> Dict[str, Any]:
        return {
            "total_hits": self.total_hits,
            "total_misses": self.total_misses,
            "hit_rate_pct": self.hit_rate,
            "miss_rate_pct": self.miss_rate,
            "time_saved_ms": round(self.time_saved_ms, 2),
            "llm_calls_avoided": self.llm_calls_avoided,
            "tokens_saved": self.tokens_saved,
            "embeddings_reused": self.embeddings_reused,
            "duplicate_jobs_avoided": self.duplicate_jobs_avoided,
            "namespaces": {
                k: {
                    "hits": v.hits,
                    "misses": v.misses,
                    "hit_rate_pct": v.hit_rate,
                    "miss_rate_pct": v.miss_rate,
                }
                for k, v in self.namespaces.items()
            },
        }


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8", errors="ignore")).hexdigest()


def normalize_job_url(url: str) -> str:
    """Normalize a Naukri job URL by stripping query/fragment and trailing slash."""
    if not url:
        return ""
    parsed = urlparse(url.strip())
    clean = parsed._replace(query="", fragment="")
    return urlunparse(clean).rstrip("/").lower()


class CacheManager:
    """Thread-safe, SQLite-backed centralized cache with TTL and stampede protection."""

    _instance: Optional["CacheManager"] = None

    def __new__(cls, *args, **kwargs):
        if cls._instance is None:
            cls._instance = super().__new__(cls)
            cls._instance._initialized = False
        return cls._instance

    def __init__(self, db_path: Optional[str] = None):
        if getattr(self, "_initialized", False) and db_path is None:
            return
        self._db_path = Path(db_path or settings.cache.db_path)
        self._db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._key_locks: Dict[str, threading.Lock] = {}
        self._metrics = CacheMetrics()
        self._init_db()
        self._initialized = True

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self._db_path), timeout=30.0, check_same_thread=False)
        conn.execute("PRAGMA journal_mode=WAL;")
        return conn

    def _init_db(self) -> None:
        with self._lock:
            with self._connect() as conn:
                conn.execute(
                    """
                    CREATE TABLE IF NOT EXISTS cache_entries (
                        namespace TEXT NOT NULL,
                        cache_key TEXT NOT NULL,
                        value_blob BLOB NOT NULL,
                        content_hash TEXT,
                        metadata_json TEXT,
                        created_at REAL NOT NULL,
                        expires_at REAL NOT NULL,
                        PRIMARY KEY (namespace, cache_key)
                    )
                    """
                )
                conn.execute(
                    "CREATE INDEX IF NOT EXISTS idx_cache_expires ON cache_entries(expires_at)"
                )
                conn.commit()

    @contextmanager
    def single_flight(self, namespace: str, cache_key: str):
        """Prevent concurrent duplicate cache generation for the same key."""
        composite = f"{namespace}:{cache_key}"
        with self._lock:
            key_lock = self._key_locks.setdefault(composite, threading.Lock())
        with key_lock:
            yield

    @property
    def enabled(self) -> bool:
        return bool(getattr(settings.cache, "enabled", True))

    def get(self, namespace: str, cache_key: str) -> Optional[Dict[str, Any]]:
        """Fetch cached entry if present and not expired. Returns None on miss."""
        if not self.enabled:
            return None
        now = time.time()
        with self._lock:
            with self._connect() as conn:
                row = conn.execute(
                    """
                    SELECT value_blob, content_hash, metadata_json, created_at, expires_at
                    FROM cache_entries
                    WHERE namespace = ? AND cache_key = ?
                    """,
                    (namespace, cache_key),
                ).fetchone()
                if row is None:
                    self._metrics.record_miss(namespace)
                    return None
                value_blob, content_hash, metadata_json, created_at, expires_at = row
                if expires_at > 0 and now > expires_at:
                    conn.execute(
                        "DELETE FROM cache_entries WHERE namespace = ? AND cache_key = ?",
                        (namespace, cache_key),
                    )
                    conn.commit()
                    self._metrics.record_miss(namespace)
                    return None
                self._metrics.record_hit(namespace)
                return {
                    "value": value_blob,
                    "content_hash": content_hash,
                    "metadata": json.loads(metadata_json) if metadata_json else {},
                    "created_at": created_at,
                    "expires_at": expires_at,
                }

    def set(
        self,
        namespace: str,
        cache_key: str,
        value_blob: bytes,
        ttl_seconds: int,
        content_hash: Optional[str] = None,
        metadata: Optional[Dict[str, Any]] = None,
    ) -> None:
        if not self.enabled:
            return
        now = time.time()
        expires_at = now + ttl_seconds if ttl_seconds > 0 else 0.0
        meta_str = json.dumps(metadata or {}, ensure_ascii=False)
        with self._lock:
            with self._connect() as conn:
                conn.execute(
                    """
                    INSERT INTO cache_entries
                        (namespace, cache_key, value_blob, content_hash, metadata_json, created_at, expires_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(namespace, cache_key) DO UPDATE SET
                        value_blob = excluded.value_blob,
                        content_hash = excluded.content_hash,
                        metadata_json = excluded.metadata_json,
                        created_at = excluded.created_at,
                        expires_at = excluded.expires_at
                    """,
                    (namespace, cache_key, value_blob, content_hash, meta_str, now, expires_at),
                )
                conn.commit()

    def invalidate(self, namespace: Optional[str] = None, cache_key: Optional[str] = None) -> int:
        """Invalidate a specific key, a whole namespace, or all entries."""
        with self._lock:
            with self._connect() as conn:
                if namespace and cache_key:
                    cur = conn.execute(
                        "DELETE FROM cache_entries WHERE namespace = ? AND cache_key = ?",
                        (namespace, cache_key),
                    )
                elif namespace:
                    cur = conn.execute(
                        "DELETE FROM cache_entries WHERE namespace = ?",
                        (namespace,),
                    )
                else:
                    cur = conn.execute("DELETE FROM cache_entries")
                conn.commit()
                return cur.rowcount

    def cleanup_expired(self) -> int:
        now = time.time()
        with self._lock:
            with self._connect() as conn:
                cur = conn.execute(
                    "DELETE FROM cache_entries WHERE expires_at > 0 AND expires_at < ?",
                    (now,),
                )
                conn.commit()
                return cur.rowcount

    def record_time_saved(self, ms: float) -> None:
        with self._lock:
            self._metrics.time_saved_ms += max(0.0, ms)

    def record_observed_latency(self, namespace: str, ms: float) -> None:
        with self._lock:
            self._metrics.record_observed_latency(namespace, ms)

    def get_average_latency(self, namespace: str) -> float:
        with self._lock:
            return self._metrics.get_average_latency(namespace)

    def snapshot_counters(self) -> Dict[str, int]:
        with self._lock:
            return {
                "hits": self._metrics.total_hits,
                "misses": self._metrics.total_misses,
            }

    def record_llm_saved(self, tokens: int = 0, latency_ms: Optional[float] = None) -> None:
        with self._lock:
            self._metrics.llm_calls_avoided += 1
            self._metrics.tokens_saved += max(0, tokens)
            saved = latency_ms if latency_ms is not None else self._metrics.get_average_latency("llm_response")
            self._metrics.time_saved_ms += max(0.0, saved)

    def record_embedding_reused(self, count: int = 1, latency_ms: Optional[float] = None) -> None:
        with self._lock:
            self._metrics.embeddings_reused += max(0, count)
            saved = (
                latency_ms
                if latency_ms is not None
                else self._metrics.get_average_latency("embedding") * max(0, count)
            )
            self._metrics.time_saved_ms += max(0.0, saved)

    def record_duplicate_job_avoided(self, count: int = 1, latency_ms: Optional[float] = None) -> None:
        with self._lock:
            self._metrics.duplicate_jobs_avoided += max(0, count)
            saved = latency_ms if latency_ms is not None else self._metrics.get_average_latency("scraping")
            self._metrics.time_saved_ms += max(0.0, saved)

    def get_stats(self) -> Dict[str, Any]:
        with self._lock:
            stats = self._metrics.to_dict()
            with self._connect() as conn:
                rows = conn.execute(
                    "SELECT namespace, COUNT(*) FROM cache_entries GROUP BY namespace"
                ).fetchall()
                stats["stored_entries"] = {ns: cnt for ns, cnt in rows}
            return stats

    def reset_stats(self) -> None:
        with self._lock:
            self._metrics = CacheMetrics()


cache_manager = CacheManager()
