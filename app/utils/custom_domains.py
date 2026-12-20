"""Normalize and validate merchant custom hostnames."""

from __future__ import annotations

import ipaddress
import re
from urllib.parse import urlparse

PLATFORM_SUFFIX = "binfrix.io"
RESERVED_HOSTS = frozenset(
    {
        "localhost",
        "binfrix.io",
        "www.binfrix.io",
        "admin.binfrix.io",
        "api.binfrix.io",
        "tienda.binfrix.io",
        "ecommerce.binfrix.io",
        "stores.binfrix.io",
    }
)
HOSTNAME_RE = re.compile(
    r"^(?=.{1,253}$)(?!-)[a-z0-9-]{1,63}(?<!-)(\.(?!-)[a-z0-9-]{1,63}(?<!-))+$"
)


def normalize_hostname(raw: str) -> str:
    """Return a lowercase hostname without scheme, path, port, or trailing dot."""
    value = (raw or "").strip().lower()
    if not value:
        return ""
    if "://" not in value:
        value = f"https://{value}"
    parsed = urlparse(value)
    host = (parsed.hostname or "").strip(".").lower()
    if not host:
        return ""
    try:
        host = host.encode("idna").decode("ascii")
    except UnicodeError:
        return ""
    return host


def is_ip_hostname(hostname: str) -> bool:
    try:
        ipaddress.ip_address(hostname)
        return True
    except ValueError:
        return False


def is_platform_hostname(hostname: str) -> bool:
    host = (hostname or "").strip(".").lower()
    return host == PLATFORM_SUFFIX or host.endswith(f".{PLATFORM_SUFFIX}")


def is_reserved_hostname(hostname: str) -> bool:
    host = (hostname or "").strip(".").lower()
    return host in RESERVED_HOSTS or is_platform_hostname(host) or host.endswith(".localhost")


def is_valid_custom_hostname(hostname: str) -> bool:
    host = (hostname or "").strip(".").lower()
    if not host or is_ip_hostname(host) or is_reserved_hostname(host):
        return False
    return bool(HOSTNAME_RE.match(host))


def is_apex_hostname(hostname: str) -> bool:
    """True when the host has no extra subdomain besides a registrable-looking name."""
    labels = [part for part in hostname.split(".") if part]
    return len(labels) == 2


def hostname_aliases(hostname: str) -> list[str]:
    """Return the hostname plus its apex/www counterpart when that pair shares a store."""
    host = normalize_hostname(hostname)
    if not host:
        return []
    aliases = [host]
    if host.startswith("www."):
        base = host[4:]
        if is_apex_hostname(base):
            aliases.append(base)
    elif is_apex_hostname(host):
        aliases.append(f"www.{host}")
    return aliases


def relative_dns_name(hostname: str) -> str:
    if is_apex_hostname(hostname):
        return "@"
    return hostname.split(".", 1)[0]


def dns_points_to_target(
    *,
    hostname: str,
    cname_target: str,
    cname_chain: list[str],
    host_ips: set[str],
    target_ips: set[str],
) -> bool:
    """Accept a CNAME chain to the storefront target or matching A records."""
    target = cname_target.strip(".").lower()
    for item in cname_chain:
        current = item.strip(".").lower()
        if current == target or current.endswith(f".{target}"):
            return True
    return bool(host_ips and target_ips and host_ips.intersection(target_ips))
