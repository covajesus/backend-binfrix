"""In-memory cache of registered custom storefront hostnames for CORS."""

from __future__ import annotations

import time

from app.db.session import SessionLocal
from app.repositories.store_custom_domain_repository import StoreCustomDomainRepository

_CACHE_TTL_SECONDS = 20.0
_cached_hosts: set[str] = set()
_cached_at = 0.0


def invalidate_custom_domain_cache() -> None:
    global _cached_at
    _cached_at = 0.0


def active_custom_hostnames() -> set[str]:
    """Return registered custom hostnames, refreshing from MySQL periodically."""
    global _cached_hosts, _cached_at
    now = time.monotonic()
    if _cached_at and now - _cached_at < _CACHE_TTL_SECONDS:
        return _cached_hosts

    db = SessionLocal()
    try:
        from app.utils.custom_domains import hostname_aliases

        hosts = StoreCustomDomainRepository(db).list_registered_hostnames()
        expanded: set[str] = set()
        for host in hosts:
            expanded.update(hostname_aliases(host))
        _cached_hosts = expanded
        _cached_at = now
        return _cached_hosts
    except Exception:
        return _cached_hosts
    finally:
        db.close()


def is_active_custom_origin(origin: str) -> bool:
    from urllib.parse import urlparse

    parsed = urlparse(origin)
    if parsed.scheme not in {"http", "https"}:
        return False
    host = (parsed.hostname or "").lower()
    return bool(host) and host in active_custom_hostnames()
